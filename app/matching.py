"""The completeness check: find similar past jobs, then ask about what is missing.

No LLM here on purpose. "What do similar jobs usually bill that this one does
not?" is a counting question, so plain code answers it for free, instantly,
and in a way a service manager can audit: every question shows the count and
an example job behind it.

Steps
1. Score every past job of the same type against the draft (same plant, same
   site, same customer segment, same refrigerant, and overlap in materials).
2. Take the K most similar.
3. For each item those jobs billed that the draft lacks, compute how often it
   appears. Ask about the ones above a threshold, most valuable first.
"""
from __future__ import annotations

from statistics import median

from . import config
from .catalog import PRICE, QUESTION, REFRIGERANTS, line_amount
from .models import CheckQuestion, DraftWorkOrder, Evidence, PastJob
from .store import HISTORY, PLANTS, SITES, PerCompany

SKIP = {"ARB", "RESA", "MILJ"}          # always present, or follows another line
VALVES = {"TXV", "EXV"}
# Does the history tell us which lines the service manager added afterwards?
HAS_CORRECTIONS = any(l.source == "manager" for j in HISTORY for l in j.lines)

# ---------------------------------------------------------------- learning from answers
# Every yes/no an engineer gives is the cleanest label there is: "was this item
# used, given that the note left it out?". We keep a running count per job type
# and item, (asked, yes), and blend it with the estimate from similar jobs:
#
#     p = (yes + PRIOR * p_similar) / (asked + PRIOR)
#
# With no answers yet, p = p_similar (nothing changes). After a few dozen,
# the answers dominate: a question that keeps getting "no" stops being asked,
# and one that is under-estimated gets asked more.
#
# Seeded from data/generated/answer_log.json (scripts/simulate_answers.py, a
# simulated first months of use) and updated live when a manager approves a job.
# Per company: one company's answers never change which questions another
# company's engineers are asked.
def _seed(into: dict) -> None:
    import json
    from .store import GEN
    f = GEN / "answer_log.json"
    if f.exists():
        for a in json.loads(f.read_text(encoding="utf-8")):
            s = into.setdefault((a["job_type"], _group(a["code"])), [0, 0])
            s[0] += 1
            s[1] += int(bool(a["yes"]))


ANSWERS: PerCompany = PerCompany(_seed)


def record_answer(job_type: str, code: str, yes: bool) -> None:
    s = ANSWERS.setdefault((job_type, _group(code)), [0, 0])
    s[0] += 1
    s[1] += int(bool(yes))


def load_answer_log() -> int:
    """Back to the seed answers, for the current company."""
    ANSWERS.clear()
    _seed(ANSWERS)
    return sum(v[0] for v in ANSWERS.values())


def learned(job_type: str, group: str, p_similar: float) -> float:
    if not config.LEARN_FROM_ANSWERS:
        return p_similar
    asked, yes = ANSWERS.get((job_type, group), (0, 0))
    k = config.ANSWER_PRIOR
    return (yes + k * p_similar) / (asked + k)


# ---------------------------------------------------------------- this engineer's own answers
# "Why do you always ask about leak spray, I almost never use it." Two things
# make a question rarer for one engineer, both read from their own saved jobs
# (so it survives restarts and needs no extra table):
#   - their own yes/no answers to it, blended in with PERSONAL_PRIOR;
#   - having said they rarely use it (job.ask_less): then it is asked only when
#     similar jobs make it more likely than not (ASK_LESS_THRESHOLD).
# Nothing here is shown to a manager or used to rate anyone: it only changes
# which questions that engineer's own phone asks.
PERSONAL_PRIOR = 3.0
ASK_LESS_THRESHOLD = 0.5


def personal(technician_id: str, but_not: str = "") -> tuple[dict[str, list[int]], set[str]]:
    """({item group: [asked, yes]}, {groups this engineer asked to hear less}), from their saved jobs."""
    from .store import JOBS
    counts: dict[str, list[int]] = {}
    less: set[str] = set()
    for j in JOBS.values():
        if j.technician_id != technician_id:
            continue
        less |= {_group(c) for c in j.ask_less}
        if j.job_id == but_not:
            continue
        for q in j.questions:
            if q.answer is not None:
                s = counts.setdefault(_group(q.code), [0, 0])
                s[0] += 1
                s[1] += int(q.answer)
    return counts, less


def _group(code: str) -> str:
    """Codes that are 'the same thing' for the purpose of asking."""
    if code in VALVES:
        return "VALVE"
    if code in REFRIGERANTS:
        return "REF"
    return code


def _groups(codes) -> set[str]:
    return {_group(c) for c in codes if c not in SKIP}


def similar_jobs(job: DraftWorkOrder, history: list[PastJob] | None = None, k: int | None = None) -> list[PastJob]:
    plant, site = PLANTS[job.plant_id], SITES[job.site_id]
    mine = _groups(l.code for l in job.lines)
    scored = []
    for past in history if history is not None else HISTORY:
        if past.job_type != job.job_type:
            continue
        theirs = _groups(l.code for l in past.lines)
        # Containment, not Jaccard: a past job that has everything the draft
        # has plus more is exactly the kind we want. Jaccard would punish the
        # extras and steer us to past jobs that are missing the same things.
        score = 3.0 * (len(mine & theirs) / len(mine) if mine else 1.0)
        score += 1.0 * (past.plant_id == job.plant_id)
        score += 0.5 * (past.site_id == job.site_id)
        score += 1.0 * (SITES[past.site_id].segment == site.segment)
        score += 0.3 * (PLANTS[past.plant_id].refrigerant == plant.refrigerant)
        scored.append((score, past.date, past))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [p for _, _, p in scored[: k or config.SIMILAR_K]]


# ---------------------------------------------------------------- signals beyond the manager's edits
# Learning only from what the manager added inherits the manager's blind spots
# (small items, the summer rush, systems that do not keep the work order). Two
# more signals use the whole invoice history, and one rule comes from the buyer.
#
#   forget rate  f(g): of the times item g was billed at a site whose history
#                shows manager edits at all, how often had the manager added it.
#   base rate    P(g billed | similar jobs) x f(g), as a probability it was used
#                but not said:  p = P*f / (P*f + 1 - P).
#   together     the same, with P = P(g | an item the draft does have), across
#                all past invoices of any job type ("a new valve usually comes
#                with brazing and nitrogen").
#   depot rule   a part swapped or oil changed leaves scrap or waste oil, so ask
#                about depot time (from the interview with the buyer).
def _history_stats(history: list[PastJob]):
    diff_sites = {j.site_id for j in history for l in j.lines if l.source == "manager"}
    billed: dict[str, int] = {}
    added: dict[str, int] = {}
    jobs_with: dict[str, set[str]] = {}
    qtys: dict[str, list[float]] = {}
    for j in history:
        gs = set()
        for l in j.lines:
            if l.code in SKIP:
                continue
            g = _group(l.code)
            gs.add(g)
            qtys.setdefault(l.code, []).append(l.qty)
            if j.site_id in diff_sites:
                billed[g] = billed.get(g, 0) + 1
                added[g] = added.get(g, 0) + (l.source == "manager")
        for g in gs:
            jobs_with.setdefault(g, set()).add(j.job_id)
    forget = {g: (added.get(g, 0) + 1) / (billed[g] + 4) for g in billed}
    return forget, jobs_with, qtys


FORGET, JOBS_WITH, QTYS = _history_stats(HISTORY)
PART_SWAPS = {"KOMP", "VALVE", "HPV", "FMOT", "VXV", "CIRK", "POE"}
DEPOT_RULE_P = 0.5


def _as_unsaid(p_billed: float, f: float) -> float:
    """P(used and not said | not said), from how often it is billed and how often it is forgotten."""
    return p_billed * f / (p_billed * f + (1 - p_billed)) if p_billed < 1 else 1.0


def candidate_questions(job: DraftWorkOrder, history: list[PastJob] | None = None) -> list[CheckQuestion]:
    """All questions worth asking right now, best first. The caller caps the count."""
    similar = similar_jobs(job, history)
    if len(similar) < 5:                 # too little evidence to bother the engineer
        return []
    have = _groups(l.code for l in job.lines)
    asked = {_group(q.code) for q in job.questions}
    plant = PLANTS[job.plant_id]

    stats: dict[str, list[tuple[PastJob, str, float, bool]]] = {}
    for past in similar:
        seen = set()
        for l in past.lines:
            g = _group(l.code)
            if l.code in SKIP or g in seen:
                continue
            seen.add(g)
            stats.setdefault(g, []).append((past, l.code, l.qty, l.source == "manager"))

    extra: dict[str, float] = {}                 # other signals, by group
    if config.MATCH_BASE_RATE:
        for g, hits in stats.items():
            extra[g] = max(extra.get(g, 0), _as_unsaid(len(hits) / len(similar), FORGET.get(g, 0.1)))
    if config.MATCH_TOGETHER:
        for x in have:
            jx = JOBS_WITH.get(x, set())
            if len(jx) < 8:
                continue
            for g, jg in JOBS_WITH.items():
                if g in have or g == x:
                    continue
                extra[g] = max(extra.get(g, 0), _as_unsaid(len(jx & jg) / len(jx), FORGET.get(g, 0.1)))
    if config.MATCH_DEPOT and have & PART_SWAPS:
        extra["DEPA"] = max(extra.get("DEPA", 0), DEPOT_RULE_P)
    for g in extra:
        stats.setdefault(g, [])

    mine, less = personal(job.technician_id, job.job_id)
    less |= {_group(c) for c in job.ask_less}
    out = []
    for g, hits in stats.items():
        if g in have or g in asked:
            continue
        n_with, n_mgr = len(hits), sum(h[3] for h in hits)
        if not hits:
            p_yes = 0.0                             # not billed on any similar job: only the other signals
        elif HAS_CORRECTIONS:
            # The draft does not mention the item. Of similar past jobs whose
            # engineer did not mention it either, how often had it in fact
            # been used (the manager added it)? +1/+3 keeps tiny samples calm.
            not_mentioned = (len(similar) - n_with) + n_mgr
            p_yes = (n_mgr + 1) / (not_mentioned + 3)
        else:
            p_yes = n_with / len(similar)       # no correction data: fall back to plain frequency
        p_yes = max(p_yes, extra.get(g, 0.0))
        p_yes = learned(job.job_type, g, p_yes)
        if g in mine:
            n, y = mine[g]
            p_yes = (y + PERSONAL_PRIOR * p_yes) / (n + PERSONAL_PRIOR)
        if p_yes < (ASK_LESS_THRESHOLD if g in less else config.ASK_THRESHOLD):
            continue
        if g == "REF":
            code = plant.refrigerant
            qtys = [h[2] for h in hits if h[1] == code] or [h[2] for h in hits] or QTYS.get(code) or [1.0]
        elif g == "VALVE":
            code = max(sorted(VALVES), key=lambda v: sum(h[1] == v for h in hits))
            qtys = [1.0]
        else:
            code, qtys = g, [h[2] for h in hits] or QTYS.get(g) or [1.0]
        if code not in PRICE:
            continue
        qty = float(median(qtys))
        amount = _amount(code, qty, SITES[job.site_id].customer if job.site_id in SITES else "")
        # prefer an example from the same site, otherwise the most recent
        ex = sorted(hits, key=lambda h: (h[0].site_id == job.site_id, h[0].date), reverse=True)[0][0] if hits else None
        ev = Evidence(similar_count=len(similar), with_item_count=n_with, manager_added_count=n_mgr,
                      example_job_ids=[h[0].job_id for h in hits[:5]],
                      example_text=f"{ex.job_id}, {SITES[ex.site_id].name}, {ex.date}" if ex else
                      ("A part swap or oil change usually means a depot run" if g == "DEPA" else "Usually billed together with an item on this job"),
                      typical_qty=qty, typical_amount_sek=amount)
        # Every priced item needs a question; a missing one used to crash the request.
        text = QUESTION.get(g if g == "REF" else code) or f"Did you use: {PRICE[code].name.lower()}?"
        out.append((p_yes * amount, CheckQuestion(question_id="", code=code, text=text, evidence=ev)))
    out.sort(key=lambda t: t[0], reverse=True)
    return [q for _, q in out]


def _amount(code: str, qty: float, customer: str) -> float:
    """What a 'yes' adds, at the price this customer pays (app/pricebook.py)."""
    from . import pricebook
    book = pricebook.book()
    unit = book.usual_price(code, customer)[0]
    amount = (unit if unit is not None else 0) * qty
    if code == "DEPA":
        amount += book.usual_price("MILJ", customer)[0] or 0
    return round(amount, 2)


def _amount(code: str, qty: float, customer: str) -> float:
    """What a 'yes' adds, at the price this customer pays (app/pricebook.py)."""
    from . import pricebook
    book = pricebook.book()
    unit = book.usual_price(code, customer)[0]
    amount = (unit if unit is not None else 0) * qty
    if code == "DEPA":
        amount += book.usual_price("MILJ", customer)[0] or 0
    return round(amount, 2)


load_answer_log()
