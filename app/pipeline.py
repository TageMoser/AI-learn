"""The job pipeline: note -> draft work order -> check questions -> invoice.

    audio --(speech-to-text)--> transcript --(LLM or rules)--> fields
          --(price list)--> invoice lines --(matching)--> 1-3 questions
          --(answers)--> updated lines --> service manager
"""
from __future__ import annotations

import re
from datetime import datetime

from . import config, matching, photos, pricebook, providers, rules, store
from .catalog import PRICE, line_amount
from .models import (JOB_TYPE_LABEL, CheckQuestion, CostBreakdown, DraftWorkOrder, InvoiceLine, PastJob,
                     WorkOrderExtraction)


def customer_of(site_id: str) -> str:
    return store.SITES[site_id].customer if site_id in store.SITES else ""


def refrigerant_of(plant_id: str) -> str | None:
    return store.PLANTS[plant_id].refrigerant if plant_id in store.PLANTS else None


def _flag(line: InvoiceLine, flag: str, note: str) -> None:
    """Keep the most serious flag: a blocking one is never hidden by a warning."""
    if line.flag in pricebook.BLOCKING and flag not in pricebook.BLOCKING:
        line.flag_note = f"{line.flag_note} {note}".strip()
        return
    line.flag, line.flag_note = flag, note


def check_price(line: InvoiceLine, customer: str) -> InvoiceLine:
    """Flag a price that is off the usual one for this customer."""
    usual, src, _ = pricebook.book().usual_price(line.code, customer)
    if usual and line.unit_price_sek and abs(line.unit_price_sek - usual) > pricebook.PRICE_TOLERANCE * usual:
        who = f"{customer}'s usual price" if src == "customer" else "the list price"
        _flag(line, pricebook.OFF_PRICE, f"{line.unit_price_sek:,.0f} kr, {who} is {usual:,.0f} kr.")
    return line


def mk_line(code: str, qty: float, source: str, question_id: str | None = None, *, customer: str = "",
            refrigerant: str | None = None, said_as: str = "") -> InvoiceLine:
    """One invoice line, priced from the price book (never by a model)."""
    book = pricebook.book()
    a = book.get(code)
    if a is None:                      # a code we know but the company's price book lacks
        name = PRICE[code].name if code in PRICE else (said_as or code)
        unit = PRICE[code].unit if code in PRICE else "pcs"
        line = InvoiceLine(code=code, description=name, qty=qty, unit=unit, unit_price_sek=0, amount_sek=0,
                           source=source, question_id=question_id, price_source="none", said_as=said_as)
        _flag(line, pricebook.NO_PRICE, "Not in the price book: pick the article or set a price.")
        return line
    price, src, note = book.usual_price(a.code, customer)
    line = InvoiceLine(code=a.code, description=a.name, qty=qty, unit=a.unit, unit_price_sek=price or 0,
                       amount_sek=round((price or 0) * qty, 2), source=source, question_id=question_id,
                       price_source=src, price_note=note, article_no=a.article_no, said_as=said_as)
    if price is None:
        _flag(line, pricebook.NO_PRICE, note)
    if a.category == "refrigerant" and refrigerant and a.code != refrigerant:
        _flag(line, pricebook.WRONG_REFRIGERANT, f"This unit runs on {refrigerant}, not {a.code}.")
    return line


def line_for_said(said: str, qty: float, source: str, *, customer: str = "", refrigerant: str | None = None
                  ) -> InvoiceLine:
    """An item the structuring step could not put a code on: match it against
    the price book. Sure: priced. Unsure: priced, flagged with the guess. No
    match: added unpriced and flagged, so it is never billed by accident and
    never silently lost."""
    a, score, others = pricebook.book().match(said)
    sugg = [x for x in ([a] if a else []) + others]
    sugg = [{"code": x.code, "name": x.name, "unit_price_sek": pricebook.book().usual_price(x.code, customer)[0]}
            for x in sugg]
    if a is not None and score >= pricebook.MAYBE and a.category not in ("labour", "travel"):
        line = mk_line(a.code, qty, source, customer=customer, refrigerant=refrigerant, said_as=said)
        if score < pricebook.SURE:
            _flag(line, pricebook.UNSURE, f'"{said}" read as {a.name} ({score:.0%} sure).')
            line.suggestions = sugg
        return line
    line = InvoiceLine(code="", description=said, qty=qty, unit="pcs", unit_price_sek=0, amount_sek=0,
                       source=source, price_source="none", said_as=said, suggestions=sugg)
    _flag(line, pricebook.UNMATCHED, f'"{said}" is not in the price book: pick the article or remove the line.')
    return line


def lines_from(fields: WorkOrderExtraction, refrigerant: str | None = None, customer: str = "") -> list[InvoiceLine]:
    """refrigerant: the plant's own, used when the note says "gas" without naming it."""
    kw = dict(customer=customer, refrigerant=refrigerant)
    lines = [mk_line("ARB", fields.labour_hours, "note", **kw), mk_line("RESA", 1, "auto", **kw)]
    book = pricebook.book()
    for m in fields.materials:
        code, qty = str(m.get("code", "")), float(m.get("qty") or 1)
        name = str(m.get("name", "") or "").strip()
        if code == "REF" and refrigerant:
            code = refrigerant
        a = book.get(code) if code else None
        cat = a.category if a else (PRICE[code].category if code in PRICE else "")
        if code == "JOUR" and qty > 0:
            lines.append(mk_line(code, 1, "note", **kw))
        elif cat in ("material", "refrigerant", "part") and qty > 0:
            lines.append(mk_line(code, qty, "note", **kw))
        elif name and qty > 0:                       # said, but no code: match it, or flag it
            lines.append(line_for_said(name, qty, "note", **kw))
    # Named in the note but not in the app's item list ("unpriced"): the company's
    # own price book decides. A sure match is priced, anything else is flagged.
    for said in fields.unpriced:
        if not any(l.said_as == said for l in lines):
            lines.append(line_for_said(said, 1, "note", **kw))
    if fields.depot_hours > 0:
        lines += [mk_line("DEPA", fields.depot_hours, "note", **kw), mk_line("MILJ", 1, "auto", **kw)]
    return lines


def recalc(job: DraftWorkOrder) -> DraftWorkOrder:
    job.total_sek = round(sum(l.amount_sek for l in job.lines), 2)
    job.added_sek = round(sum(l.amount_sek for l in job.lines if l.source == "check_question"), 2)
    job.cost.stt_sek = round(job.cost.stt_seconds / 60 * config.STT_EUR_PER_MIN * config.SEK_PER_EUR, 4)
    job.cost.llm_sek = round((job.cost.llm_input_tokens * config.LLM_EUR_PER_M_IN +
                              job.cost.llm_output_tokens * config.LLM_EUR_PER_M_OUT) / 1e6 * config.SEK_PER_EUR, 4)
    job.cost.vision_sek = round(photos.vision_sek(job.cost.vision_input_tokens, job.cost.vision_output_tokens), 4)
    job.cost.total_sek = round(job.cost.stt_sek + job.cost.llm_sek + job.cost.vision_sek, 4)
    return job


def _next_qid(job: DraftWorkOrder) -> str:
    """One past the highest number in use (questions can be dropped when the unit changes)."""
    used = [int(q.question_id.rsplit("-Q", 1)[1]) for q in job.questions if "-Q" in q.question_id]
    return f"{job.job_id}-Q{max(used, default=0) + 1}"


def add_questions(job: DraftWorkOrder, history: list[PastJob] | None = None) -> None:
    """Top up to MAX_QUESTIONS. Called at creation and again after each 'yes',
    because an answer can make a new question relevant (a replaced valve makes
    brazing material and nitrogen likely)."""
    room = config.MAX_QUESTIONS - len(job.questions)
    for q in matching.candidate_questions(job, history)[: max(room, 0)]:
        q.question_id = _next_qid(job)
        job.questions.append(q)


def add_suggested(job: DraftWorkOrder, likely: list[dict], room: int | None = None) -> int:
    """Follow-up questions from the language model (or the rules of thumb), after
    the ones the invoice history gives. The model only picks the item and words
    the question; the item must be on the price list, and a yes adds it at the
    usual quantity and the price-list price like any other check question."""
    room = config.MAX_QUESTIONS - sum(q.answer is None for q in job.questions) if room is None else room
    have = matching._groups(l.code for l in job.lines)
    asked = {matching._group(q.code) for q in job.questions}
    _, less = matching.personal(job.technician_id, job.job_id)
    less |= {matching._group(c) for c in job.ask_less}
    plant, n = store.PLANTS.get(job.plant_id), 0
    for a in likely:
        code = str(a.get("code", "")).upper()
        if code in matching.REFRIGERANTS or code == "REF":
            code = plant.refrigerant if plant else code
        g = matching._group(code) if code in PRICE else ""
        if n >= room or len(job.questions) >= 2 * config.MAX_QUESTIONS:
            break
        if not g or PRICE[code].category not in _BILLABLE or g in have or g in asked or g in less:
            continue
        qty = float(matching.median(matching.QTYS.get(code) or [1.0]))
        text = str(a.get("question") or "").strip()
        if not text.endswith("?") or len(text) > 160 or _PRICE_TALK.search(text):
            text = matching.QUESTION.get("REF" if g == "REF" else code) or f"Did you use: {PRICE[code].name.lower()}?"
        ev = matching.Evidence(similar_count=0, with_item_count=0, example_job_ids=[], typical_qty=qty,
                               example_text=(str(a.get("why") or "").strip()[:120] or rules._HINT_WHY),
                               typical_amount_sek=line_amount(code, qty))
        job.questions.append(CheckQuestion(question_id=_next_qid(job), code=code, text=text, evidence=ev))
        asked.add(g)
        n += 1
    if n and job.status == "review":
        job.status = "questions"
    return n


def create_job(*, technician_id: str, site_id: str, plant_id: str, transcript: str, audio_seconds: float,
               use_llm: bool, job_id: str | None = None, history: list[PastJob] | None = None) -> DraftWorkOrder:
    cost = CostBreakdown(stt_seconds=audio_seconds, stt_model=config.STT_MODEL, llm_model=config.LLM_MODEL)
    fields, by = None, "rules"
    if use_llm:
        try:
            fields, cost.llm_input_tokens, cost.llm_output_tokens = providers.structure(transcript)
            by = "llm"
        except Exception as e:                       # bad JSON, timeout, wrong model name...
            print(f"[structure] LLM failed, using rules: {e!r}")
    if fields is None:
        fields = rules.extract(transcript)
        # Mock mode still shows a realistic price: estimate the tokens the LLM would have used.
        cost.llm_input_tokens = len(providers.SYSTEM) // 3 + len(transcript) // 3
        cost.llm_output_tokens = 60 + len(fields.work_done) // 3 + 15 * len(fields.materials)
    job = DraftWorkOrder(
        job_id=job_id or store.next_job_id(), created_at=datetime.now().isoformat(timespec="seconds"),
        status="questions", technician_id=technician_id, site_id=site_id, plant_id=plant_id,
        transcript=transcript, job_type=fields.job_type, work_done=fields.work_done or transcript,
        next_step=fields.next_step, lines=lines_from(fields, refrigerant_of(plant_id), customer_of(site_id)), questions=[], cost=cost, structured_by=by,
        location_said=fields.location or photos.location_in(transcript))
    job.unpriced = [l.said_as for l in job.lines if l.flag == pricebook.UNMATCHED]
    if job.unpriced:                                 # the manager reads work_done: say what still needs a price
        job.work_done = f"{job.work_done.rstrip()} Not on the price list: {', '.join(job.unpriced)}."
    add_questions(job, history)
    likely, clarify = (fields.likely, fields.clarify) if by == "llm" else rules.suggest(transcript, fields.job_type, fields.materials)
    add_suggested(job, likely)
    job.clarify = clarify
    job.place_said = fields.place_said
    if not job.questions:
        job.status = "review"
    return recalc(job)


def answer(job: DraftWorkOrder, question_id: str, yes: bool, via: str, history: list[PastJob] | None = None) -> DraftWorkOrder:
    q: CheckQuestion = next(q for q in job.questions if q.question_id == question_id)
    if q.answer is not None:                          # changing an answer: undo the old one first
        job.lines = [l for l in job.lines if l.question_id != question_id]
    q.answer, q.answered_via = yes, via
    if yes:
        kw = dict(customer=customer_of(job.site_id), refrigerant=refrigerant_of(job.plant_id))
        job.lines.append(mk_line(q.code, q.evidence.typical_qty, "check_question", question_id, **kw))
        if q.code == "DEPA":
            job.lines.append(mk_line("MILJ", 1, "check_question", question_id, **kw))
        add_questions(job, history)
    if all(q.answer is not None for q in job.questions):
        job.status = "review"
    return recalc(job)


def add_more(job: DraftWorkOrder, text: str, audio_seconds: float, use_llm: bool) -> list[InvoiceLine]:
    """The engineer's answer to "anything else?": structure the extra sentence
    and add what is new. Returns the lines that were added."""
    fields = None
    if use_llm:
        try:
            fields, tin, tout = providers.structure(text)
            job.cost.llm_input_tokens += tin
            job.cost.llm_output_tokens += tout
        except Exception as e:
            print(f"[structure] LLM failed, using rules: {e!r}")
    if fields is None:
        fields = rules.extract(text)
        job.cost.llm_input_tokens += len(providers.SYSTEM) // 3 + len(text) // 3
        job.cost.llm_output_tokens += 60 + 15 * len(fields.materials)
    have = {l.code for l in job.lines}
    new = [l for l in lines_from(fields, refrigerant_of(job.plant_id), customer_of(job.site_id))
           if (l.code not in have or not l.code) and l.code not in ("ARB", "RESA")]
    # The note gave no time and this one does ("it took two hours"): fill in the labour line.
    job.lines += new
    at = next((i for i, l in enumerate(job.lines) if l.code == "ARB"), None)
    if at is not None and job.lines[at].qty == 0 and fields.labour_hours > 0:
        job.lines[at] = mk_line("ARB", fields.labour_hours, "note")
        new = [job.lines[at]] + new
    job.transcript = f"{job.transcript} {text}".strip()
    job.location_said = fields.location or photos.location_in(text) or job.location_said
    job.cost.stt_seconds += audio_seconds
    recalc(job)
    return new


_YES = re.compile(r"\b(yes|yeah|yep|yup|sure|correct|i did(?! not)|we did(?! not)|of course|absolutely|definitely|ja|jo|japp|absolut|precis|stämmer|självklart)\b")
# "Not sure" must not count as "no", and "sure" in it must not count as "yes".
_UNSURE = re.compile(r"\b(not sure|don'?t know|do not know|maybe|can'?t remember|don'?t remember|"
                     r"vet inte|kanske|osäker|minns inte|kommer inte ihåg)\b")
_NO = re.compile(r"\b(no|nope|nah|not|never|didn't|negative|nej|nä|nää|nix|inte|aldrig)\b")
# A rhetorical or sarcastic reply is a no: "Why the hell would I use that?",
# "yeah right", "what for?". Nobody who used the item answers like this, and
# reading it as anything else puts a line on the invoice that was never used.
_SCOFF = re.compile(
    r"\bwhy\b.{0,25}\b(would|should|do|did)\b.{0,12}\b(i|we|anyone|you)\b|\bwhy (the|on|in)\b|\bwhat for\b|"
    r"\bof course not\b|\bobviously not\b|\bhell no\b|\bno way\b|\bas if\b|\byeah,? right\b|\bsure,? right\b|"
    r"\bare you (kidding|serious|joking)\b|\b(didn'?t|don'?t|no) need\b|\bwasn'?t needed\b|\bnot needed\b|"
    r"\bvarför\b.{0,25}\b(skulle|ska|gör|gjorde)\b|\bvarför i\b|\bvad skulle jag\b|\bsjälvklart inte\b|"
    r"\bklart (att )?(jag )?inte\b|\bskojar du\b|\bskämtar du\b|\bbehövdes inte\b|\bbehövde inte\b|\bknappast\b")


def read_answer(question: str, text: str, use_llm: bool) -> tuple[bool | None, int, int]:
    """A typed or spoken reply to a check question: True, False, or None for
    "ask again". Returns (answer, input tokens, output tokens).

    Short plain replies ("yes", "nej") are read by the rules alone. Anything
    longer also goes to the language model when there is one, because the rules
    only see words, not meaning. A yes costs the customer money, so the two
    must agree on it: if the model is not sure, or disagrees with the rules,
    the engineer is asked to tap instead."""
    by_rules = yes_no(text)
    if not use_llm or (len(text.split()) <= 4 and by_rules is not None):
        return by_rules, 0, 0
    try:
        by_llm, tin, tout = providers.read_answer(question, text)
    except Exception as e:
        print(f"[answer] LLM failed, using rules: {e!r}")
        return by_rules, 0, 0
    if by_rules is None:
        return by_llm, tin, tout
    return (by_rules if by_llm is by_rules else None), tin, tout


def yes_no(text: str) -> bool | None:
    """Reads a spoken answer. None means 'did not understand, ask to tap'."""
    t = text.lower()
    if _UNSURE.search(t):
        return None
    if _SCOFF.search(t):
        return False
    no, yes = _NO.search(t), _YES.search(t)
    if no and not yes:
        return False
    if yes and not no:
        return True
    # Both, as in "ja, det gjorde jag inte" or "yes, but not the spray". Guessing
    # here bills or drops a line on a coin toss, so ask for a tap instead.
    return None


# ---------------------------------------------------------------- the conversation after the draft
# The engineer can say anything: answer the open question in their own words,
# add something, correct the time, or ask why the app keeps asking about leak
# spray. With an AI key the language model reads the message and writes the
# reply. It only proposes what should change; the checks below decide. That
# split is the point: the model makes it feel like a conversation, the code
# keeps the invoice honest.
#   - a "yes" needs the model and the word rules not to contradict each other
#   - a question or an objection never adds anything
#   - items come from the price list only, at price-list prices
#   - if a proposal is refused, the model's reply is dropped too, so the app
#     never says "added" about something that was not
_QUESTIONING = re.compile(r"^(why|what|how come|who|which|are you|do you|did you|should i|varför|vad|vem|vilken|ska jag)\b|\?\s*$", re.I)
# The engineer asks the app for its view instead of answering: "what do you think, would I typically
# use it or not?". Never a yes or a no; the app says what similar jobs show and asks again.
_ASKS_APP = re.compile(r"\bwhat do you (think|reckon|suggest)\b|\bdo you think\b|\bwhat would you\b|"
                       r"\b(would|should|do) (i|we|you|people) (typically|normally|usually|need)\b|"
                       r"\bis (it|that) (usual|normal|common|typical)\b|\bor not\b|"
                       r"\bvad tycker du\b|\btror du\b|\bbrukar (jag|man)\b|\beller inte\b", re.I)
_WHY_ASK = re.compile(r"\bwhy\b.*\bask|\bstop asking\b|\bvarför\b.*\bfråga|\bsluta fråga\b", re.I)
_RARELY = re.compile(r"\b(never|rarely|hardly ever|seldom|don'?t (usually|normally|ever)|stop asking|aldrig|sällan|sluta fråga)\b", re.I)
_DONE = re.compile(r"^\W*(no|nope|nah|nej|nothing( else)?|that'?s (all|it)|that is all|all done|done|inget( mer)?|det var allt|klart)"
                   r"\W*(thanks|thank you|tack)?\W*$", re.I)
_PRICE_TALK = re.compile(r"\d\s*(kr|sek|kronor)\b", re.I)
_BILLABLE = ("material", "refrigerant", "part")


def _why(q: CheckQuestion) -> str:
    """Why the app asks, as the end of "Asked because ..."."""
    ev = q.evidence
    if ev.with_item_count:
        return f"it was on the invoice on {ev.with_item_count} of {ev.similar_count} similar jobs"
    return f"it usually goes with this kind of work ({ev.example_text[:1].lower() + ev.example_text[1:]})"


def _opinion(q: CheckQuestion) -> str:
    ev, name = q.evidence, PRICE[q.code].name
    if ev.with_item_count:
        often = "most" if ev.with_item_count * 2 >= ev.similar_count else "some"
        return (f"On {often} jobs like this, yes: {name.lower()} was on the invoice on {ev.with_item_count} of "
                f"{ev.similar_count} similar ones. Did you use it this time?")
    return f"{name} usually goes with this kind of work. Did you use it this time?"


def _context(job: DraftWorkOrder, q: CheckQuestion | None) -> dict:
    site, plant = store.SITES[job.site_id], store.PLANTS[job.plant_id]
    return {
        "job": {"type": store_label(job.job_type), "site": site.name, "unit": plant.name, "note": job.transcript[:1500],
                "lines": [{"code": l.code, "item": l.description, "qty": l.qty, "unit": l.unit} for l in job.lines],
                "not_on_price_list": job.unpriced},
        "open_question": {"text": q.text, "code": q.code, "item": PRICE[q.code].name, "why": _why(q)} if q else None,
        "earlier_questions": [{"text": x.text, "code": x.code, "answer": "yes" if x.answer else "no", "why": _why(x)}
                              for x in job.questions if x.answer is not None],
        "conversation": job.chat[-8:],
        **_past(job),
    }


def _past(job: DraftWorkOrder) -> dict:
    """What the invoice history says, for the model to reason from: how often each item was billed on
    similar jobs, and the last jobs on this unit. Counts only, so the judgment is grounded in data."""
    similar = matching.similar_jobs(job)
    counts: dict[str, int] = {}
    for p in similar:
        for g in {l.code for l in p.lines if l.code not in matching.SKIP}:
            counts[g] = counts.get(g, 0) + 1
    here = sorted((p for p in store.HISTORY if p.plant_id == job.plant_id), key=lambda p: p.date, reverse=True)[:4]
    return {
        "similar_jobs": {"count": len(similar),
                         "billed_on": [{"code": c, "item": PRICE[c].name, "jobs": n}
                                       for c, n in sorted(counts.items(), key=lambda kv: -kv[1])[:10] if c in PRICE]},
        "this_unit_before": [{"date": p.date, "type": store_label(p.job_type),
                              "items": [PRICE[l.code].name for l in p.lines if l.code in PRICE and l.code not in matching.SKIP][:6]}
                             for p in here],
    }


def store_label(job_type: str) -> str:
    return JOB_TYPE_LABEL[job_type]


def _named(job: DraftWorkOrder, q: CheckQuestion | None, text: str) -> tuple[CheckQuestion | None, str]:
    """What the engineer is talking about: (a question on this job, the item's code). A question whose
    item they name wins, then any item they name, then the open or the latest question."""
    low, qs = text.lower(), ([q] if q else []) + [x for x in reversed(job.questions) if x is not q]
    for x in qs:
        words = [w for w in re.findall(r"[a-zåäö]{4,}", PRICE[x.code].name.lower()) if w not in ("with", "and")]
        if any(w in low for w in words):
            return x, x.code
    flat = re.sub(r"[-\s]+", " ", low)
    hit = next((p.code for p in PRICE.values() if p.category in _BILLABLE and
                any(re.sub(r"[-\s]+", " ", f.lower()) in flat for f in [p.name, *p.spoken] if len(f) > 3)), "")
    if hit:
        return None, hit
    return (qs[0], qs[0].code) if qs else (None, "")


def _chat_by_rules(job: DraftWorkOrder, q: CheckQuestion | None, text: str, said: WorkOrderExtraction,
                   questioning: bool, by_rules: bool | None, asks: bool = False) -> dict:
    """The same turn with no language model (demo mode, budget used up, model down)."""
    out: dict = {"reply": "", "answer": "none", "add": [], "remove": [], "labour_hours": None, "ask_less": [], "done": False}
    about, code = _named(job, q, text)
    if q and asks:
        out["answer"], out["reply"] = "unclear", _opinion(q)
        return out
    if _WHY_ASK.search(text):
        what = PRICE[code].name.lower() if code else "an item"
        out["reply"] = (f"Fair question. The app asks about {what} because {_why(about)}, and small items are easy to forget." if about else
                        f"Fair question. The app asks about {what} when similar past jobs usually had it on the invoice, because small items are easy to forget.")
        if code and _RARELY.search(text):
            out["ask_less"] = [code]
            out["reply"] += " You'll be asked about it less often, only when it is very likely on a job like this."
        if q and about is q:
            out["answer"] = "no" if by_rules is False else "none"
        return out
    if q and by_rules is not None:
        out["answer"] = "yes" if by_rules else "no"
        out["reply"] = "" if by_rules else "OK, left off."
        return out
    if q and not said.materials and not said.labour_hours:
        out["answer"] = "unclear"
        out["reply"] = f"Asked because {_why(q)}. Tap Yes or No."
        return out
    if not q and _DONE.search(text):
        out["done"] = True
        return out
    if not questioning:
        out["add"] = said.materials
        out["labour_hours"] = said.labour_hours or None
        if not out["add"] and job.clarify and code:              # "which part?" "the evaporator fan motor"
            out["add"] = [{"code": code, "qty": 1}]
    out["reply"] = "" if out["add"] or out["labour_hours"] else "Got it. Nothing new to bill in that."
    return out


def chat(job: DraftWorkOrder, text: str, use_llm: bool, via: str = "text", question_id: str = "") -> dict:
    """One message from the engineer. Changes the job and returns
    {"reply", "added": [lines], "removed": [codes], "answered": {"question_id", "yes"} | None, "done"}."""
    # the question on the engineer's screen, if any: a reply to "which part did you change?" answers no yes/no question
    q = next((x for x in job.questions if x.answer is None and x.question_id == question_id), None)
    low = text.lower()
    asks = bool(_ASKS_APP.search(low)) and not _SCOFF.search(low)
    questioning = bool(asks or _QUESTIONING.search(text.strip()) or _SCOFF.search(low))
    by_rules = yes_no(text) if q and not asks else None
    said = rules.extract(text)
    out, by_model = None, False
    if use_llm:
        try:
            out, tin, tout = providers.converse(_context(job, q), text)
            job.cost.llm_input_tokens += tin
            job.cost.llm_output_tokens += tout
            by_model = isinstance(out, dict)
        except Exception as e:
            print(f"[chat] LLM failed, using rules: {e!r}")
    if not by_model:
        out = _chat_by_rules(job, q, text, said, questioning, by_rules, asks)
    reply, refused = str(out.get("reply") or "").strip()[:400], ""

    # 1. the open question
    answered = None
    word = str(out.get("answer") or "").lower()
    ans = {"yes": True, "no": False}.get(word)
    if q and asks:
        if ans is not None or not reply:              # asked for our view: whatever the model made of it, it is not an answer
            reply = _opinion(q)
    elif q and ans is not None:
        if (ans and (by_rules is False or questioning)) or (not ans and by_rules is True):
            refused = "Not clear if that is a yes or a no. Tap Yes or No."          # model and words disagree: never guess
        else:
            answer(job, q.question_id, ans, via)
            answered = {"question_id": q.question_id, "yes": ans}

    # 2. things to add: price-list items only, never from a question or an objection
    have = {l.code for l in job.lines}
    wanted = [m for m in (out.get("add") or []) if isinstance(m, dict)][:6]
    mats = []
    for m in wanted:
        code, qty = str(m.get("code", "")).upper().strip(), providers._number(m.get("qty", 1)) or 1.0
        ok = (code in PRICE and PRICE[code].category in _BILLABLE) or code == "REF"
        if ok and not questioning and 0 < qty <= 200 and not (q and matching._group(code) == matching._group(q.code)):
            mats.append({"code": code, "qty": qty})
    plant = store.PLANTS.get(job.plant_id)
    fields = WorkOrderExtraction(job_type=job.job_type, work_done="", labour_hours=0, materials=mats)
    added = [l for l in lines_from(fields, plant.refrigerant if plant else None) if l.code not in have and l.code not in ("ARB", "RESA")]
    for l in list(added):                             # said no to the question earlier, says yes now: flip the answer
        old = next((x for x in job.questions if x.answer is False and matching._group(x.code) == matching._group(l.code)), None)
        if old:
            added.remove(l)
            answer(job, old.question_id, True, via)
            added += [x for x in job.lines if x.question_id == old.question_id]
    job.lines += [l for l in added if l not in job.lines]
    if wanted and not added and not refused and answered is None:
        refused = "That is not on the price list, so it is left for your manager to price."

    # 3. things to take off again
    removed = []
    for code in [str(c).upper().strip() for c in (out.get("remove") or []) if isinstance(c, str)][:6]:
        for l in [l for l in job.lines if l.code == code and l.code not in ("ARB", "RESA") and l not in added]:
            if l.source == "check_question" and l.question_id:
                answer(job, l.question_id, False, via)
            elif l.source == "note":
                job.lines.remove(l)
            else:
                continue
            removed.append(code)

    # 4. time on site, only when the message itself has a number in it
    hours = providers._number(out.get("labour_hours")) if out.get("labour_hours") is not None else 0.0
    if 0 < hours <= 24 and not questioning and (said.labour_hours or re.search(r"\d", text)):
        at = next((i for i, l in enumerate(job.lines) if l.code == "ARB"), None)
        if at is not None and job.lines[at].qty != hours:
            job.lines[at] = mk_line("ARB", hours, "note")
            added = [job.lines[at]] + added

    # 5. "I almost never use that": ask this engineer less (matching.py, personal)
    for code in [str(c).upper().strip() for c in (out.get("ask_less") or []) if isinstance(c, str)][:4]:
        if code in PRICE and code not in job.ask_less:
            job.ask_less.append(code)

    # an item that is now on the job needs no question any more
    have = matching._groups(l.code for l in job.lines)
    job.questions = [x for x in job.questions if x.answer is not None or matching._group(x.code) not in have]

    # 6. the job turns out to be a known kind, or the model has follow-ups: more questions
    job.clarify = ""
    kind = str(out.get("job_type") or "").strip()
    if job.job_type == "other" and kind in JOB_TYPE_LABEL and kind != "other" and not questioning:
        job.job_type = kind
        add_questions(job)
    if not refused:
        add_suggested(job, providers._asks(out.get("ask")))

    if refused or _PRICE_TALK.search(reply):
        reply = refused or ""
    if added or removed:
        job.transcript = f"{job.transcript} {text}".strip()       # the manager sees what the lines are based on
        job.location_said = said.location or photos.location_in(text) or job.location_said
    done = bool(out.get("done")) and not added and not any(x.answer is None for x in job.questions)
    if any(x.answer is None for x in job.questions):
        job.status = "questions"
    job.chat = (job.chat + [{"who": "engineer", "text": text[:400]}] + ([{"who": "app", "text": reply}] if reply else []))[-12:]
    recalc(job)
    return {"reply": reply, "added": added, "removed": removed, "answered": answered, "done": done, "by": "llm" if by_model else "rules"}
