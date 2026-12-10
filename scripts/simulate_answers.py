"""Simulate the first months of use, to seed learning from answers.

Runs fresh synthetic jobs (a seed of their own, never the held-back jobs or the
1,500 evaluation jobs) through the pipeline with learning switched off, answers
every question truthfully, and writes each answer to
data/generated/answer_log.json. app/matching.py reads that log at start-up.

In a pilot this file is replaced by the real answers engineers give.

Run:  python -m scripts.simulate_answers [n_jobs]
"""
from __future__ import annotations

import json
import random
import sys

from app import config, pipeline
from app.matching import _group
from app.store import GEN, PLANTS
from data import generate as G
from app.models import Technician

SEED = 4242            # not the generator's, not eval_audit's 777


def main(n: int = 600) -> list[dict]:
    sites = G.build_sites(random.Random(G.SEED))
    assert [p.plant_id for s in sites for p in s.plants] == list(PLANTS), "regenerate the data first"
    techs = [Technician(technician_id=f"T-{i:02d}", name=x) for i, x in enumerate(G.TECH_NAMES, 1)]
    rng, log = random.Random(SEED), []
    config.LEARN_FROM_ANSWERS = False
    for i in range(n):
        j = G.one_job(rng, sites, techs)
        truth = {_group(l.code) for l in j["true_lines"]}
        job = pipeline.create_job(technician_id=j["tech"].technician_id, site_id=j["site"].site_id,
                                  plant_id=j["plant"].plant_id, transcript=j["note"], audio_seconds=90,
                                  use_llm=False, job_id=f"W-{i:04d}")
        while job.status == "questions":
            q = next(q for q in job.questions if q.answer is None)
            pipeline.answer(job, q.question_id, _group(q.code) in truth, "tap")
        log += [{"job_type": job.job_type, "code": q.code, "yes": bool(q.answer)} for q in job.questions]
    return log


if __name__ == "__main__":
    log = main(int(sys.argv[1]) if len(sys.argv) > 1 else 600)
    (GEN / "answer_log.json").write_text(json.dumps(log, indent=0), encoding="utf-8")
    print(f"{len(log)} answers, {sum(a['yes'] for a in log)} yes")
