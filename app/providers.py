"""The two paid steps: speech-to-text and the LLM that structures the note.

Both go through the OpenAI-compatible API that Scaleway (and most open-weight
hosts) expose, so switching provider or model is a change of environment
variables, not code.
"""
from __future__ import annotations

import io
import json
import re

from . import config
from .catalog import PRICE_ITEMS, STT_VOCAB
from .models import JOB_TYPE_LABEL, WorkOrderExtraction

_clients: dict = {}


def _client(base_url: str, key: str):
    from openai import OpenAI
    if (base_url, key) not in _clients:
        _clients[(base_url, key)] = OpenAI(base_url=base_url, api_key=key, timeout=60, max_retries=1)
    return _clients[(base_url, key)]


def transcribe(audio: bytes, filename: str) -> str:
    """Speech to text. `prompt` biases Whisper towards our vocabulary."""
    f = io.BytesIO(audio)
    f.name = filename
    r = _client(config.STT_BASE_URL, config.STT_API_KEY).audio.transcriptions.create(
        model=config.STT_MODEL, file=f, prompt=STT_VOCAB, temperature=0,
        **({"language": config.STT_LANGUAGE} if config.STT_LANGUAGE else {}))
    return r.text.strip()


_CODES = "\n".join(f"- {p.code}: {p.name} ({p.unit})" for p in PRICE_ITEMS
                   if p.category in ("material", "refrigerant", "part"))
_TYPES = "\n".join(f"- {k}: {v}" for k, v in JOB_TYPE_LABEL.items())


def _usual() -> str:
    """What the invoice history says each kind of job normally includes, as one line per job type.
    This is how the model "knows" the company's past jobs: nothing is trained, the counts are put in
    the prompt. For the demo they come from the synthetic history; with a customer, from their invoices."""
    from .store import HISTORY
    skip, by = {"ARB", "RESA", "MILJ"}, {}
    for j in HISTORY:
        n, c = by.setdefault(j.job_type, [0, {}])
        by[j.job_type][0] = n + 1
        for code in {l.code for l in j.lines} - skip:
            c[code] = c.get(code, 0) + 1
    rows = []
    for t, (n, c) in sorted(by.items(), key=lambda kv: -kv[1][0]):
        top = sorted(c.items(), key=lambda kv: -kv[1])[:7]
        rows.append(f"- {t} ({n} past jobs): " + ", ".join(f"{code} {round(100 * k / n)}%" for code, k in top if k / n >= 0.08))
    return "\n".join(rows)


_USUAL = _usual()

SYSTEM = f"""You turn a refrigeration engineer's spoken note about a finished service job into a work order.
The note is transcribed speech, in English or Swedish, and may contain mishearings.
Reply with ONLY a JSON object with exactly these fields:
{{"job_type": str, "work_done": str, "labour_hours": number, "depot_hours": number,
  "materials": [{{"code": str, "qty": number}}], "next_step": str, "location": str, "unpriced": [str],
  "likely": [{{"code": str, "question": str, "why": str}}], "clarify": str, "place_said": str}}

Rules:
- Include only what the engineer says they did or used. Never guess materials.
- Leave out anything that is only asked about, denied, planned or not done ("why would I use leak spray?",
  "no need for nitrogen", "filter should be changed next visit"). Naming an item is not the same as using it.
- If the note is only a question or a complaint and describes no work, return 0 hours and no materials.
- If no time is said, labour_hours is 0. Never estimate it.
- Use job_type "other" when the note does not clearly fit one of the others. Do not guess "alarm": that is only
  for a fault or alarm someone called in.
- likely: up to 4 items from the materials list that this work normally needs and the engineer did NOT mention,
  most likely first, each as {{"code": str, "question": str, "why": str}}. Think like an experienced colleague
  reading the note: what would you expect on the invoice that is missing? A fan or ventilation job: fan motor,
  contactor, sensor. Opening the refrigerant circuit: nitrogen, brazing material, filter drier, refrigerant.
  A leak: leak-detection spray, nitrogen, refrigerant. Dirty coils: cleaning agent. Use the table "What past
  invoices include" below as your main evidence: an item billed on a large share of past jobs of this type and
  missing from the note is a strong candidate. "question" is a short,
  specific yes/no question in the note's language that refers to what they said ("You changed the vent system:
  did you fit a new fan motor?"). "why" is a few words ("usual for a fan replacement"). Empty list if nothing fits.
- clarify: if the note is vague about what was replaced or done ("vent system thing", "fixed a couple of things"),
  one short, specific question that asks exactly that, in the note's language. Otherwise an empty string.
- place_said: the customer, site or building the engineer names ("ICA", "Hotell Strandvik"), as said. Not a spot
  inside a site ("the roof"). Empty string if none.
- unpriced: parts or work the engineer names and used that are not in the materials list (for example "cooling
  vent system", "Danfoss flow switch"), as said, with make and model if given. Never invent a code or a price:
  they are matched against the company's own price book, and the service manager prices what does not match.
- job_type is one of:
{_TYPES}
- materials.code is one of:
{_CODES}
- Parts not in that list go in "unpriced", not in materials.
- labour_hours is time on site in hours. depot_hours is time at the depot handling waste oil or scrap, otherwise 0.
- Refrigerant is in kg, oil in litres, everything else in pieces.
- work_done: one or two short, factual sentences in English.
- next_step: the follow-up the engineer suggests, in English, or an empty string.
- location: where the unit is, in English, only if the engineer says it (for example "roof of building B",
  "basement plant room"), otherwise an empty string. Say it was moved if the engineer says so.
- Read trade terms generously (for example "leak sprej" is leak-detection spray, "four four nine" is R449A).

What past invoices include (share of this company's past jobs of each type that billed the item):
{_USUAL}"""


def structure(transcript: str) -> tuple[WorkOrderExtraction, int, int]:
    """Transcript to work-order fields. Returns (fields, input tokens, output tokens)."""
    # 20 s, no retry: past that the free rules give a draft faster than waiting
    # (the brief promises a draft in under a minute, and Whisper came first).
    r = _client(config.AI_BASE_URL, config.AI_API_KEY).with_options(timeout=20, max_retries=0).chat.completions.create(
        model=config.LLM_MODEL, temperature=0, max_tokens=700,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": transcript}])
    data = parse_reply(r.choices[0].message.content or "", transcript)
    usage = r.usage
    return WorkOrderExtraction(**data), (usage.prompt_tokens if usage else 0), (usage.completion_tokens if usage else 0)


ANSWER_SYSTEM = """A refrigeration engineer was asked a yes/no question about a finished service job, to decide
whether an item goes on the invoice. Read their reply (transcribed speech or typed, English or Swedish).
Reply with ONLY a JSON object: {"answer": "yes" | "no" | "unclear"}

- "yes" only if they clearly say they did it or used it.
- "no" if they say they did not, and also when the reply is sarcastic, rhetorical or annoyed in a way that
  means no, such as "Why the hell would I use that?", "yeah right", "what for?", "varför skulle jag det?".
- "unclear" for a real question back ("which spray do you mean?"), a reply about something else, or anything
  you are not sure about. When in doubt, answer "unclear": a wrong yes bills the customer for nothing."""


def read_answer(question: str, reply: str) -> tuple[bool | None, int, int]:
    """One reply to one check question. Returns (True/False/None, input tokens, output tokens)."""
    r = _client(config.AI_BASE_URL, config.AI_API_KEY).with_options(timeout=8, max_retries=0).chat.completions.create(
        model=config.LLM_MODEL, temperature=0, max_tokens=200,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": ANSWER_SYSTEM},
                  {"role": "user", "content": f"Question: {question}\nReply: {reply}"}])
    text = _THINK.sub("", r.choices[0].message.content or "")
    start, end = text.find("{"), text.rfind("}")
    word = str(json.loads(text[start:end + 1]).get("answer", "")).strip().lower() if 0 <= start < end else ""
    usage = r.usage
    return ({"yes": True, "no": False}.get(word), (usage.prompt_tokens if usage else 0),
            (usage.completion_tokens if usage else 0))


CHAT_SYSTEM = f"""You are the assistant in a phone app for refrigeration service engineers. The engineer has just
recorded a note about a finished job and you turned it into a draft work order. Now you are chatting with them
to get the invoice right before it goes to their service manager. Talk like a helpful colleague: short, natural,
specific to what they just said. One or two sentences. Reply in the engineer's language (English or Swedish).
Write in a neutral voice: never refer to yourself (no "I", "me", "my", "I'll", "I've"). Say what happened or
what is true ("Added.", "Left for your manager to price.", "It was on 14 of 25 similar jobs.") and address the
engineer as "you".

Each turn you get the job so far, the question that is open (if any), the recent conversation and the engineer's
new message. You also get "similar_jobs" (how many similar past jobs there are and on how many of them each item
was billed) and "this_unit_before" (the last jobs on this unit). Reason from that data like an experienced
colleague who has read every past invoice: use it to judge what was probably used here, say what you think and
why in plain words ("on 14 of 25 similar leak searches it was billed, and this unit needed it in October"),
and use it to decide what to put in "ask". You may recommend, but you never bill on a guess: an item goes on
the invoice only when the engineer says they used it. Reply with ONLY a JSON object:
{{"reply": str, "answer": "yes" | "no" | "unclear" | "none", "add": [{{"code": str, "qty": number}}],
  "remove": [str], "labour_hours": number | null, "ask_less": [str], "done": boolean,
  "ask": [{{"code": str, "question": str, "why": str}}], "job_type": str}}

- reply: what you say back. Answer what they actually asked. If they ask why you ask about something, explain
  with the numbers in "why" (how many similar jobs had it on the invoice) and that it is easy to forget small
  items, then take their point. Never state prices or totals, the app shows those. Never say something was
  added or removed unless it is in "add", "remove", or the answer is "yes". Do not repeat the open question
  word for word; the Yes and No buttons stay on screen.
- answer: their answer to the open question. "yes" only if they clearly say they did or used it. "no" if they
  say they did not, including sarcastic or rhetorical replies ("why the hell would I use that?"). "unclear" if
  they are answering but you cannot tell. "none" if the message is about something else or there is no open question.
  If they ask for YOUR view instead of answering ("what do you think, would I typically use it or not?", "is that
  usual?"), the answer is "none": give your view in "reply" from the numbers in "why" and your trade knowledge
  ("On a leak search, usually yes: it was on 14 of 25 similar jobs"), then ask if they used it this time.
- add: items they now say they used that are not on the job yet. code must be one of the list below. Only what
  they clearly say they used. Asking about an item, or naming it while saying they do not use it, adds nothing.
- remove: codes on the job that they now say they did not use.
- labour_hours: set only if they state or correct the time on site, otherwise null.
- ask_less: codes they say they rarely or never use, or ask not to be asked about. Tell them they will be asked
  about it less often, only when it is very likely on a job like this.
- ask: be proactive. Whenever they tell you more about the work, or ask you for follow-ups or suggestions, think
  like an experienced colleague: which items from the list does this work normally need that are not on the job
  and have not been asked yet? Give up to 3, most likely first, each with a short specific yes/no "question" that
  refers to what they said, and a few words of "why". The app asks them one at a time with Yes and No buttons,
  so do not also ask them inside "reply". Empty if nothing fits. Never ask about something in "earlier_questions".
- If it is still unclear what they actually replaced or did, "reply" should ask exactly that, one specific question.
  Never answer with an empty promise like "I'll keep an eye out".
- job_type: if the job type is "Service visit" and what they say now makes the real type clear, one of
  {", ".join(JOB_TYPE_LABEL)}. Otherwise an empty string.
- done: true if they say that is everything.
- If they mention a part or work that is not in the list, say it is not on the price list and that their manager
  will price it. Do not pick a different item instead.

Items:
{_CODES}

What past invoices include, across all of this company's past jobs (share of jobs of each type that billed the
item). Use it when "similar_jobs" is empty, which happens for a job type with no history:
{_USUAL}"""


def converse(context: dict, message: str) -> tuple[dict, int, int]:
    """One turn of the conversation. Returns (the model's JSON as a dict, input tokens, output tokens).
    The reply is only a proposal: app/pipeline.py, chat() decides what actually changes on the invoice."""
    r = _client(config.AI_BASE_URL, config.AI_API_KEY).with_options(timeout=12, max_retries=0).chat.completions.create(
        model=config.LLM_MODEL, temperature=0.3, max_tokens=400,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": CHAT_SYSTEM},
                  {"role": "user", "content": json.dumps({**context, "engineer_says": message}, ensure_ascii=False)}])
    text = _THINK.sub("", r.choices[0].message.content or "")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"no JSON object in reply: {text[:120]!r}")
    data = json.loads(text[start:end + 1])
    usage = r.usage
    return data, (usage.prompt_tokens if usage else 0), (usage.completion_tokens if usage else 0)


_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def _number(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"\d+(?:[.,]\d+)?", str(v or ""))
    return float(m.group(0).replace(",", ".")) if m else 0.0


def _asks(v) -> list[dict]:
    """The model's follow-up suggestions, cleaned: [{"code", "question", "why"}]."""
    return [{"code": str(a.get("code", "")).upper().strip(), "question": str(a.get("question") or "").strip()[:160],
             "why": str(a.get("why") or "").strip()[:120]} for a in (v if isinstance(v, list) else []) if isinstance(a, dict)][:6]


def parse_reply(text: str, transcript: str) -> dict:
    """The model's reply as clean fields. Open-weight models do not always obey
    "ONLY a JSON object": reasoning models (Qwen 3) can prefix <think> blocks,
    others wrap the JSON in ``` fences or write "2,5" for hours. One unknown job
    type used to throw away an otherwise good reply, so each field is repaired
    on its own and the rules fill in only what is missing."""
    text = _THINK.sub("", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"no JSON object in reply: {text[:120]!r}")
    data = json.loads(text[start:end + 1])
    if data.get("job_type") not in JOB_TYPE_LABEL:
        from .rules import classify
        data["job_type"] = classify(transcript)
    data["labour_hours"] = max(0.0, _number(data.get("labour_hours")))
    data["depot_hours"] = max(0.0, _number(data.get("depot_hours")))
    if not data["labour_hours"]:
        # A model that misses "8 hours in total" would bill no labour without a word.
        # The rules only find time that is said outright, so they are safe to fill in.
        from .rules import extract
        said = extract(transcript)
        data["labour_hours"] = said.labour_hours
        data["depot_hours"] = data["depot_hours"] or said.depot_hours
    mats = data.get("materials") or []
    data["materials"] = [{"code": str(m.get("code", "") or "").upper().strip(), "name": str(m.get("name", "") or "")[:120],
                          "qty": _number(m.get("qty", 1)) or 1.0}
                         for m in mats if isinstance(m, dict) and (m.get("code") or m.get("name"))]
    data["work_done"] = str(data.get("work_done") or "")
    data["next_step"] = str(data.get("next_step") or "")
    data["location"] = str(data.get("location") or "")[:160]
    data["likely"] = _asks(data.get("likely"))
    data["clarify"] = str(data.get("clarify") or "").strip()[:200]
    data["place_said"] = str(data.get("place_said") or "").strip()[:80]
    un = data.get("unpriced")
    data["unpriced"] = [str(u)[:60] for u in un if isinstance(u, str) and u.strip()][:5] if isinstance(un, list) else []
    return data
