"""Catch-rate evaluation on the held-back synthetic jobs.

For each held-back job we know what was really done and which items the
engineer left out of the note. We run the note through the same pipeline the
app uses, answer each check question truthfully, and count:

- planted misses caught (and their SEK)
- false questions (asked, answer was no): the cost in engineer patience
- AI cost per job

Run:  python -m scripts.catch_rate          rules for structuring (free)
      python -m scripts.catch_rate --llm    the configured LLM (needs AI_API_KEY)
"""
from __future__ import annotations

import json
import random
import sys
from collections import defaultdict

from app import config, pipeline
from app.catalog import PRICE
from app.matching import _group
from app.store import GEN, HOLDOUT

JOBS_PER_ENGINEER_MONTH = 60     # assumption for the monthly figure, shown on screen
NOTE_SECONDS = 90                # the brief says 1-2 minute notes; the synthetic notes are shorter when read out
# The generator assumes the service manager already patches about 70% of misses
# today (data/generate.py). Only the rest is money that would otherwise be lost.
MANAGER_CATCH_TODAY = 0.70


def run(use_llm: bool = False) -> dict:
    rows, by_code = [], defaultdict(lambda: dict(planted=0, caught=0, asked=0, false=0, sek=0.0))
    for h in HOLDOUT:
        truth = {_group(l.code): l for l in h.true_lines}
        omitted = {_group(c) for c in h.omitted_codes}
        job = pipeline.create_job(technician_id=h.technician_id, site_id=h.site_id, plant_id=h.plant_id,
                                  transcript=h.note, audio_seconds=NOTE_SECONDS,
                                  use_llm=use_llm, job_id=h.job_id)
        guard = 0
        while job.status == "questions" and guard < 10:
            q = next(q for q in job.questions if q.answer is None)
            pipeline.answer(job, q.question_id, _group(q.code) in truth, "tap")
            guard += 1

        planted_sek = sum(truth[g].amount_sek for g in omitted) + (PRICE["MILJ"].unit_price_sek if "DEPA" in omitted else 0)
        caught, false, caught_sek = [], [], 0.0
        for q in job.questions:
            g = _group(q.code)
            by_code[g]["asked"] += 1
            if q.answer and g in omitted:
                caught.append(g)
                # Count what the invoice really gets (the typical quantity from
                # similar jobs), not the true amount, which the system never sees.
                caught_sek += sum(l.amount_sek for l in job.lines if l.question_id == q.question_id)
            elif not q.answer:
                false.append(g)
                by_code[g]["false"] += 1
        for g in omitted:
            by_code[g]["planted"] += 1
            if g in caught:
                by_code[g]["caught"] += 1
                q = next(q for q in job.questions if _group(q.code) == g)
                by_code[g]["sek"] += sum(l.amount_sek for l in job.lines if l.question_id == q.question_id)
        true_total = sum(l.amount_sek for l in h.true_lines)
        rows.append(dict(job_id=h.job_id, job_type=h.job_type, note=h.note, omitted=sorted(omitted),
                         asked=[_group(q.code) for q in job.questions], caught=caught, false=false,
                         planted_sek=round(planted_sek), caught_sek=round(caught_sek),
                         draft_total=round(job.total_sek), true_total=round(true_total),
                         cost_sek=job.cost.total_sek, structured_by=job.structured_by))

    n = len(rows)
    planted = sum(len(r["omitted"]) for r in rows)
    caught = sum(len(r["caught"]) for r in rows)
    asked = sum(len(r["asked"]) for r in rows)
    false = sum(len(r["false"]) for r in rows)
    planted_sek = sum(r["planted_sek"] for r in rows)
    caught_sek = sum(r["caught_sek"] for r in rows)
    cost = sum(r["cost_sek"] for r in rows)
    # 95% bootstrap interval on the catch rate: 100 jobs and ~46 misses is a small sample.
    rng, rates = random.Random(1), []
    for _ in range(2000):
        sample = [rng.choice(rows) for _ in rows]
        p = sum(len(r["omitted"]) for r in sample)
        rates.append(sum(len(r["caught"]) for r in sample) / p if p else 0)
    rates.sort()
    new_money = caught_sek * (1 - MANAGER_CATCH_TODAY)
    summary = dict(
        jobs=n, structured_by="llm" if use_llm else "rules", stt_model=config.STT_MODEL, llm_model=config.LLM_MODEL,
        planted_misses=planted, caught=caught, catch_rate=round(caught / planted, 3) if planted else 0,
        planted_sek=planted_sek, caught_sek=caught_sek, sek_rate=round(caught_sek / planted_sek, 3) if planted_sek else 0,
        questions=asked, questions_per_job=round(asked / n, 2), false_questions=false,
        false_rate=round(false / asked, 3) if asked else 0,
        cost_per_job_sek=round(cost / n, 3), recovered_per_job_sek=round(caught_sek / n, 1),
        jobs_per_engineer_month=JOBS_PER_ENGINEER_MONTH,
        recovered_per_engineer_month_sek=round(caught_sek / n * JOBS_PER_ENGINEER_MONTH),
        cost_per_engineer_month_sek=round(cost / n * JOBS_PER_ENGINEER_MONTH, 2),
        catch_rate_ci95=[round(rates[50], 3), round(rates[1949], 3)],
        manager_catch_today=MANAGER_CATCH_TODAY,
        new_money_per_engineer_month_sek=round(new_money / n * JOBS_PER_ENGINEER_MONTH),
        note_seconds=NOTE_SECONDS,
        threshold=config.ASK_THRESHOLD, k=config.SIMILAR_K)
    codes = [dict(code=g, name=("Expansion valve" if g == "VALVE" else "Refrigerant" if g == "REF" else PRICE[g].name),
                  **{k: (round(v) if k == "sek" else v) for k, v in d.items()})
             for g, d in sorted(by_code.items(), key=lambda t: -t[1]["planted"])]
    return dict(summary=summary, by_code=codes, jobs=rows)


if __name__ == "__main__":
    result = run(use_llm="--llm" in sys.argv)
    if "--no-write" not in sys.argv:
        (GEN / "catch_rate.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in result["summary"].items():
        print(f"{k:34} {v}")
    print()
    for c in result["by_code"]:
        print(f"{c['code']:6} planted={c['planted']:3} caught={c['caught']:3} asked={c['asked']:3} false={c['false']:3} sek={c['sek']}")
