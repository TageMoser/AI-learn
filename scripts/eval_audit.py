"""Stress tests for the catch-rate number: how much of it survives scrutiny?

scripts/catch_rate.py answers "does the chain work end to end?". This script
asks the questions a skeptical buyer would ask of that number:

  1. Sample size: how wide is the uncertainty on 100 held-back jobs?
  2. Counterfactual: the generator assumes the service manager already catches
     70% of misses today. How much is new money, not money billed anyway?
  3. Quantity: a "yes" adds the typical quantity, not the true one. How much is
     under- or over-billed because of that?
  4. Messier speech: what happens to notes with no punctuation (common in
     speech-to-text output), or in Swedish?
  5. Tuning: is 0.25 a lucky threshold, or is the result flat around it?
  6. A dishonest or hurried "yes to everything": how much is billed that was
     never done?

Run:  python -m scripts.eval_audit            prints a report
      python -m scripts.eval_audit --json     writes data/generated/eval_audit.json
"""
from __future__ import annotations

import json
import random
import re
import sys
from collections import Counter

from app import config, pipeline
from app.catalog import PRICE
from app.matching import _group
from app.store import GEN, HOLDOUT

MANAGER_CATCH_TODAY = 0.70     # the generator's assumption (data/generate.py), not a measurement
JOBS_PER_ENGINEER_MONTH = 60


def _amount(lines, g):
    """SEK billed for one item group, including the waste fee that goes with depot time."""
    a = sum(l.amount_sek for l in lines if _group(l.code) == g)
    if g == "DEPA":
        a += sum(l.amount_sek for l in lines if l.code == "MILJ")
    return a


def run_one(h, note: str, *, answer="truth"):
    """One held-back job through the real pipeline. Returns per-job facts."""
    truth_lines = h.true_lines
    truth = {_group(l.code) for l in truth_lines if l.code not in ("ARB", "RESA", "MILJ")}
    omitted = {_group(c) for c in h.omitted_codes}
    job = pipeline.create_job(technician_id=h.technician_id, site_id=h.site_id, plant_id=h.plant_id,
                              transcript=note, audio_seconds=90, use_llm=False, job_id=h.job_id)
    said = truth - omitted
    drafted = {_group(l.code) for l in job.lines if l.code not in ("ARB", "RESA", "MILJ")}
    guard = 0
    while job.status == "questions" and guard < 10:
        q = next(q for q in job.questions if q.answer is None)
        yes = True if answer == "yes_to_all" else _group(q.code) in truth
        pipeline.answer(job, q.question_id, yes, "tap")
        guard += 1
    caught = [g for g in omitted if any(_group(q.code) == g and q.answer for q in job.questions)]
    added = {g: _amount([l for l in job.lines if l.source == "check_question"], g) for g in
             {_group(q.code) for q in job.questions if q.answer}}
    planted_sek = sum(_amount(truth_lines, g) for g in omitted)
    labour_true = next(l.qty for l in truth_lines if l.code == "ARB")
    labour_draft = next((l.qty for l in job.lines if l.code == "ARB"), 0)
    return dict(
        job_type=h.job_type, omitted=omitted, caught=caught,
        planted_sek=planted_sek,
        credited_sek=sum(_amount(truth_lines, g) for g in caught),           # what catch_rate.py counts
        billed_for_caught=sum(added.get(g, 0) for g in caught),             # what the invoice actually gets
        phantom_sek=sum(v for g, v in added.items() if g not in truth),     # billed, never done
        asked=len(job.questions), false=sum(1 for q in job.questions if q.answer is False or
                                            (answer == "yes_to_all" and _group(q.code) not in truth)),
        said_not_drafted=sorted(said - drafted), drafted_not_said=sorted(drafted - said),
        labour_ok=abs(labour_true - labour_draft) < 1e-9, labour_true=labour_true, labour_draft=labour_draft,
        final_total=job.total_sek, true_total=sum(l.amount_sek for l in truth_lines))


def summarise(rows):
    planted = sum(len(r["omitted"]) for r in rows)
    caught = sum(len(r["caught"]) for r in rows)
    asked = sum(r["asked"] for r in rows)
    return dict(
        jobs=len(rows), planted=planted, caught=caught, catch_rate=round(caught / planted, 3) if planted else 0,
        planted_sek=round(sum(r["planted_sek"] for r in rows)),
        credited_sek=round(sum(r["credited_sek"] for r in rows)),
        billed_for_caught=round(sum(r["billed_for_caught"] for r in rows)),
        phantom_sek=round(sum(r["phantom_sek"] for r in rows)),
        questions_per_job=round(asked / len(rows), 2),
        false_rate=round(sum(r["false"] for r in rows) / asked, 3) if asked else 0,
        parse_missed_items=sum(len(r["said_not_drafted"]) for r in rows),
        parse_invented_items=sum(len(r["drafted_not_said"]) for r in rows),
        labour_wrong_jobs=sum(not r["labour_ok"] for r in rows),
        abs_invoice_error_sek=round(sum(abs(r["final_total"] - r["true_total"]) for r in rows)),
    )


def bootstrap_ci(rows, key_num, key_den, n=2000, seed=1):
    rng = random.Random(seed)
    vals = []
    for _ in range(n):
        s = [rng.choice(rows) for _ in rows]
        den = sum(key_den(r) for r in s)
        vals.append(sum(key_num(r) for r in s) / den if den else 0)
    vals.sort()
    return round(vals[int(0.025 * n)], 3), round(vals[int(0.975 * n)], 3)


def no_punctuation(note: str) -> str:
    """Speech-to-text often returns one long run-on sentence."""
    return re.sub(r"[.!?](?=\s|$)", "", note).lower()


def run(notes="en", answer="truth", threshold=None):
    old = config.ASK_THRESHOLD
    if threshold is not None:
        config.ASK_THRESHOLD = threshold
    try:
        rows = []
        for h in HOLDOUT:
            note = {"en": h.note, "sv": h.note_sv, "en_nopunct": no_punctuation(h.note),
                    "sv_nopunct": no_punctuation(h.note_sv)}[notes]
            rows.append(run_one(h, note, answer=answer))
        return rows
    finally:
        config.ASK_THRESHOLD = old


def tune_on_history(n_val=60, thresholds=(0.15, 0.20, 0.25, 0.30, 0.35, 0.45)):
    """Pick the threshold without touching the held-back jobs: replay the last
    n_val past jobs against the earlier ones. Truth is what was billed, and the
    lines the manager added are the misses. (Misses nobody billed are invisible
    here, as they would be in a real export.) Score: SEK caught minus a price
    of 50 SEK of engineer patience per 'no'."""
    from app.store import HISTORY
    pool, val = HISTORY[:-n_val], HISTORY[-n_val:]
    old, res = config.ASK_THRESHOLD, {}
    try:
        for t in thresholds:
            config.ASK_THRESHOLD = t
            sek = nos = 0.0
            for p in val:
                truth = {_group(l.code) for l in p.lines}
                job = pipeline.create_job(technician_id=p.technician_id, site_id=p.site_id, plant_id=p.plant_id,
                                          transcript=p.note, audio_seconds=90, use_llm=False, job_id=p.job_id,
                                          history=pool)
                while job.status == "questions":
                    q = next(q for q in job.questions if q.answer is None)
                    pipeline.answer(job, q.question_id, _group(q.code) in truth, "tap", history=pool)
                missed = {_group(l.code) for l in p.lines if l.source == "manager"}
                for q in job.questions:
                    if q.answer and _group(q.code) in missed:
                        sek += sum(l.amount_sek for l in job.lines if l.question_id == q.question_id)
                    nos += q.answer is False
            res[t] = dict(caught_sek=round(sek), no_answers=int(nos), score=round(sek - 50 * nos))
    finally:
        config.ASK_THRESHOLD = old
    return res


def fresh_jobs(n=1500, seed=777):
    """More held-back jobs from the same generator, made in memory with a new
    seed (same sites and plants). 100 jobs is too few to tell a real change in
    the false-question rate from noise; 1,500 is enough."""
    from data import generate as G
    from app.models import HoldoutJob, Technician
    from app.store import PLANTS
    sites = G.build_sites(random.Random(G.SEED))
    if [p.plant_id for s in sites for p in s.plants] != list(PLANTS):
        return []                                       # data was regenerated differently; skip
    techs = [Technician(technician_id=f"T-{i:02d}", name=x) for i, x in enumerate(G.TECH_NAMES, 1)]
    rng, out = random.Random(seed), []
    for i in range(n):
        j = G.one_job(rng, sites, techs)
        out.append(HoldoutJob(job_id=f"F-{i:04d}", date="2026-12-05", technician_id=j["tech"].technician_id,
                              site_id=j["site"].site_id, plant_id=j["plant"].plant_id, job_type=j["job_type"],
                              note=j["note"], note_sv=j["note_sv"], true_lines=j["true_lines"],
                              omitted_codes=j["omitted"]))
    return out


def yes_rate_by_question(jobs):
    """How often each (job type, item) question really gets a yes."""
    from collections import defaultdict
    st = defaultdict(lambda: [0, 0])
    for h in jobs:
        truth = {_group(l.code) for l in h.true_lines}
        job = pipeline.create_job(technician_id=h.technician_id, site_id=h.site_id, plant_id=h.plant_id,
                                  transcript=h.note, audio_seconds=90, use_llm=False, job_id=h.job_id)
        while job.status == "questions":
            q = next(q for q in job.questions if q.answer is None)
            pipeline.answer(job, q.question_id, _group(q.code) in truth, "tap")
        for q in job.questions:
            s = st[f"{h.job_type}/{_group(q.code)}"]
            s[0] += 1
            s[1] += bool(q.answer)
    return {k: dict(asked=n, yes_rate=round(y / n, 2)) for k, (n, y) in sorted(st.items(), key=lambda t: -t[1][0]) if n >= 15}


def main():
    out = {}
    base = run()
    s = summarise(base)
    out["baseline"] = s
    out["catch_rate_95ci"] = bootstrap_ci(base, lambda r: len(r["caught"]), lambda r: len(r["omitted"]))
    new_money = s["billed_for_caught"] * (1 - MANAGER_CATCH_TODAY)
    out["counterfactual"] = dict(
        assumption=f"manager already catches {MANAGER_CATCH_TODAY:.0%} of misses today (generator setting)",
        billed_for_caught=s["billed_for_caught"], new_money_sek=round(new_money),
        new_money_per_engineer_month=round(new_money / s["jobs"] * JOBS_PER_ENGINEER_MONTH),
        claimed_per_engineer_month=round(s["credited_sek"] / s["jobs"] * JOBS_PER_ENGINEER_MONTH))
    for v in ("sv", "en_nopunct", "sv_nopunct"):
        out[v] = summarise(run(notes=v))
    out["yes_to_all"] = summarise(run(answer="yes_to_all"))
    out["threshold_sweep"] = {t: {k: v for k, v in summarise(run(threshold=t)).items()
                                  if k in ("catch_rate", "credited_sek", "questions_per_job", "false_rate")}
                              for t in (0.15, 0.20, 0.25, 0.30, 0.35, 0.45)}
    fresh = fresh_jobs()
    if fresh:
        rows = [run_one(h, h.note) for h in fresh]
        out["fresh_1500"] = summarise(rows)
        old = config.LEARN_FROM_ANSWERS
        config.LEARN_FROM_ANSWERS = False
        out["fresh_1500_without_learning"] = summarise([run_one(h, h.note) for h in fresh])
        config.LEARN_FROM_ANSWERS = old
        out["fresh_1500_yes_rate_by_question"] = yes_rate_by_question(fresh)
    tuned = tune_on_history()
    out["threshold_tuned_on_history"] = dict(scores=tuned, best=max(tuned, key=lambda t: tuned[t]["score"]),
                                             in_use=config.ASK_THRESHOLD)
    out["parse_errors_by_item"] = dict(Counter(g for r in base for g in r["said_not_drafted"]))
    return out


if __name__ == "__main__":
    res = main()
    if "--json" in sys.argv:
        (GEN / "eval_audit.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))
