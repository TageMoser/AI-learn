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

SYSTEM = f"""You turn a refrigeration engineer's spoken note about a finished service job into a work order.
The note is transcribed speech, in English or Swedish, and may contain mishearings.
Reply with ONLY a JSON object with exactly these fields:
{{"job_type": str, "work_done": str, "labour_hours": number, "depot_hours": number,
  "materials": [{{"code": str, "qty": number}}], "next_step": str, "location": str, "unpriced": [str]}}

Rules:
- Include only what the engineer says they did or used. Never guess materials.
- Leave out anything that is only asked about, denied, planned or not done ("why would I use leak spray?",
  "no need for nitrogen", "filter should be changed next visit"). Naming an item is not the same as using it.
- If the note is only a question or a complaint and describes no work, return 0 hours and no materials.
- If no time is said, labour_hours is 0. Never estimate it.
- Use job_type "other" when the note does not clearly fit one of the others. Do not guess "alarm": that is only
  for a fault or alarm someone called in.
- unpriced: parts or work the engineer names that are not in the materials list (for example "cooling vent
  system"), as short English names. They are never billed from here; the service manager prices them.
- job_type is one of:
{_TYPES}
- materials.code is one of (skip materials that are not in the list):
{_CODES}
- labour_hours is time on site in hours. depot_hours is time at the depot handling waste oil or scrap, otherwise 0.
- Refrigerant is in kg, oil in litres, everything else in pieces.
- work_done: one or two short, factual sentences in English.
- next_step: the follow-up the engineer suggests, in English, or an empty string.
- location: where the unit is, in English, only if the engineer says it (for example "roof of building B",
  "basement plant room"), otherwise an empty string. Say it was moved if the engineer says so.
- Read trade terms generously (for example "leak sprej" is leak-detection spray, "four four nine" is R449A)."""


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

Each turn you get the job so far, the question that is open (if any), the recent conversation and the engineer's
new message. Reply with ONLY a JSON object:
{{"reply": str, "answer": "yes" | "no" | "unclear" | "none", "add": [{{"code": str, "qty": number}}],
  "remove": [str], "labour_hours": number | null, "ask_less": [str], "done": boolean}}

- reply: what you say back. Answer what they actually asked. If they ask why you ask about something, explain
  with the numbers in "why" (how many similar jobs had it on the invoice) and that it is easy to forget small
  items, then take their point. Never state prices or totals, the app shows those. Never say something was
  added or removed unless it is in "add", "remove", or the answer is "yes". Do not repeat the open question
  word for word; the Yes and No buttons stay on screen.
- answer: their answer to the open question. "yes" only if they clearly say they did or used it. "no" if they
  say they did not, including sarcastic or rhetorical replies ("why the hell would I use that?"). "unclear" if
  they are answering but you cannot tell. "none" if the message is about something else or there is no open question.
- add: items they now say they used that are not on the job yet. code must be one of the list below. Only what
  they clearly say they used. Asking about an item, or naming it while saying they do not use it, adds nothing.
- remove: codes on the job that they now say they did not use.
- labour_hours: set only if they state or correct the time on site, otherwise null.
- ask_less: codes they say they rarely or never use, or ask not to be asked about. Tell them you will ask about it
  less often, only when it is very likely on a job like this.
- done: true if they say that is everything.
- If they mention a part or work that is not in the list, say it is not on the price list and that their manager
  will price it. Do not pick a different item instead.

Items:
{_CODES}"""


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
    mats = data.get("materials") or []
    data["materials"] = [{"code": str(m.get("code", "")).upper().strip(), "qty": _number(m.get("qty", 1)) or 1.0}
                         for m in mats if isinstance(m, dict)]
    data["work_done"] = str(data.get("work_done") or "")
    data["next_step"] = str(data.get("next_step") or "")
    data["location"] = str(data.get("location") or "")[:160]
    un = data.get("unpriced")
    data["unpriced"] = [str(u)[:60] for u in un if isinstance(u, str) and u.strip()][:5] if isinstance(un, list) else []
    return data
