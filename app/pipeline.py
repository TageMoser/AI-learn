"""The job pipeline: note -> draft work order -> check questions -> invoice.

    audio --(speech-to-text)--> transcript --(LLM or rules)--> fields
          --(price list)--> invoice lines --(matching)--> 1-3 questions
          --(answers)--> updated lines --> service manager
"""
from __future__ import annotations

import re
from datetime import datetime

from . import config, matching, photos, providers, rules, store
from .catalog import PRICE, line_amount
from .models import (CheckQuestion, CostBreakdown, DraftWorkOrder, InvoiceLine, PastJob,
                     WorkOrderExtraction)


def mk_line(code: str, qty: float, source: str, question_id: str | None = None) -> InvoiceLine:
    it = PRICE[code]
    return InvoiceLine(code=code, description=it.name, qty=qty, unit=it.unit, unit_price_sek=it.unit_price_sek,
                       amount_sek=line_amount(code, qty), source=source, question_id=question_id)


def lines_from(fields: WorkOrderExtraction, refrigerant: str | None = None) -> list[InvoiceLine]:
    """refrigerant: the plant's own, used when the note says "gas" without naming it."""
    lines = [mk_line("ARB", fields.labour_hours, "note"), mk_line("RESA", 1, "auto")]
    for m in fields.materials:
        code, qty = str(m.get("code", "")), float(m.get("qty") or 1)
        if code == "REF" and refrigerant:
            code = refrigerant
        if code == "JOUR" and qty > 0:
            lines.append(mk_line(code, 1, "note"))
        elif code in PRICE and PRICE[code].category in ("material", "refrigerant", "part") and qty > 0:
            lines.append(mk_line(code, qty, "note"))
    if fields.depot_hours > 0:
        lines += [mk_line("DEPA", fields.depot_hours, "note"), mk_line("MILJ", 1, "auto")]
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


def add_questions(job: DraftWorkOrder, history: list[PastJob] | None = None) -> None:
    """Top up to MAX_QUESTIONS. Called at creation and again after each 'yes',
    because an answer can make a new question relevant (a replaced valve makes
    brazing material and nitrogen likely)."""
    room = config.MAX_QUESTIONS - len(job.questions)
    for q in matching.candidate_questions(job, history)[: max(room, 0)]:
        q.question_id = f"{job.job_id}-Q{len(job.questions) + 1}"
        job.questions.append(q)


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
        next_step=fields.next_step, lines=lines_from(fields, store.PLANTS[plant_id].refrigerant if plant_id in store.PLANTS else None), questions=[], cost=cost, structured_by=by,
        location_said=fields.location or photos.location_in(transcript))
    add_questions(job, history)
    if not job.questions:
        job.status = "review"
    return recalc(job)


def answer(job: DraftWorkOrder, question_id: str, yes: bool, via: str, history: list[PastJob] | None = None) -> DraftWorkOrder:
    q: CheckQuestion = next(q for q in job.questions if q.question_id == question_id)
    if q.answer is not None:                          # changing an answer: undo the old one first
        job.lines = [l for l in job.lines if l.question_id != question_id]
    q.answer, q.answered_via = yes, via
    if yes:
        job.lines.append(mk_line(q.code, q.evidence.typical_qty, "check_question", question_id))
        if q.code == "DEPA":
            job.lines.append(mk_line("MILJ", 1, "check_question", question_id))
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
    new = [l for l in lines_from(fields, store.PLANTS[job.plant_id].refrigerant if job.plant_id in store.PLANTS else None) if l.code not in have and l.code not in ("ARB", "RESA")]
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


_YES = re.compile(r"\b(yes|yeah|yep|yup|sure|correct|i did|we did|of course|absolutely|definitely|ja|jo|japp|absolut|precis|stämmer|självklart)\b")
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
