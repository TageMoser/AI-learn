"""How the chain does on the realistic held-back notes, broken down by cause.

The catch-rate script answers "how many planted misses did the questions
recover?". This report asks the questions around it that decide whether the
invoice is right:

- Did the parser get the job type and the hours right?
- Of the items the engineer DID say, how many reached the draft? (Said in
  slang or garbled by speech-to-text is the realistic hard case.)
- Did the draft bill things that were not billable (spurious lines)?
- How many questions were about decoys: items that similar jobs bill but this
  job could not (not used, said not used, service agreement, ammonia plant)?
- All of the above per speaking style, since that is where it breaks.

Run:  python -m data.realism_report        (after python -m data.generate)
Writes data/generated/realism_report.json. Uses the rule parser, free.
"""
from __future__ import annotations

import json
from collections import defaultdict

from app import rules
from app.matching import _group
from app.store import GEN, HOLDOUT
from scripts.catch_rate import run

BILLABLE_CATS = ("material", "refrigerant", "part", "fee")   # fee: the out-of-hours surcharge


def main() -> dict:
    from app.catalog import PRICE
    rows = {r["job_id"]: r for r in run()["jobs"]}
    agg = defaultdict(lambda: defaultdict(float))
    decoy_reasons = defaultdict(lambda: [0, 0])          # reason -> [decoys, asked about]
    examples = []
    for h in HOLDOUT:
        ex = rules.extract(h.note)
        got = {_group(m["code"]): m for m in ex.materials}
        truth = {_group(l.code) for l in h.true_lines if PRICE[l.code].category in BILLABLE_CATS}
        said = {_group(c) for c in h.said_codes if PRICE[c].category in BILLABLE_CATS}
        jargon = {_group(c) for c in h.jargon_codes if PRICE[c].category in BILLABLE_CATS}
        r = rows[h.job_id]
        for key in ("all", h.style):
            a = agg[key]
            a["jobs"] += 1
            a["type_ok"] += ex.job_type == h.job_type
            a["hours_ok"] += abs(ex.labour_hours - h.true_labour_hours) < 0.01
            a["said"] += len(said)
            a["said_parsed"] += len(said & set(got))
            a["jargon"] += len(jargon)
            a["jargon_parsed"] += len(jargon & set(got))
            a["spurious"] += len(set(got) - truth)
            a["planted"] += len(r["omitted"])
            a["caught"] += len(r["caught"])
            a["questions"] += len(r["asked"])
            a["false"] += len(r["false"])
            a["decoy_questions"] += len({d["code"] for d in h.decoys} & set(r["asked"]))
            a["invoice_exact"] += r["draft_total"] == r["true_total"]
            a["sek_true"] += r["true_total"]
            a["sek_gap"] += abs(r["true_total"] - r["draft_total"])
        for d in h.decoys:
            decoy_reasons[d["reason"]][0] += 1
            decoy_reasons[d["reason"]][1] += d["code"] in r["asked"]
        if (ex.job_type != h.job_type or (said - set(got))) and len(examples) < 12:
            examples.append(dict(job_id=h.job_id, style=h.style, note=h.note, true_type=h.job_type, parsed_type=ex.job_type,
                                 said_not_parsed=sorted(said - set(got)), spurious=sorted(set(got) - truth),
                                 true_hours=h.true_labour_hours, parsed_hours=ex.labour_hours))

    def pct(a, b):
        return round(a / b, 3) if b else None

    out = {}
    for k, a in agg.items():
        out[k] = dict(jobs=int(a["jobs"]), job_type_right=pct(a["type_ok"], a["jobs"]),
                      hours_right=pct(a["hours_ok"], a["jobs"]),
                      said_items_parsed=pct(a["said_parsed"], a["said"]),
                      jargon_items_parsed=pct(a["jargon_parsed"], a["jargon"]),
                      spurious_lines_per_job=pct(a["spurious"], a["jobs"]),
                      planted=int(a["planted"]), caught=int(a["caught"]), catch_rate=pct(a["caught"], a["planted"]),
                      questions=int(a["questions"]), false_questions=int(a["false"]),
                      questions_on_decoys=int(a["decoy_questions"]),
                      invoice_total_exact=pct(a["invoice_exact"], a["jobs"]),
                      invoice_sek_off=pct(a["sek_gap"], a["sek_true"]))
    result = dict(by_style=out, decoys={k: dict(count=v[0], asked=v[1]) for k, v in decoy_reasons.items()},
                  parser_failures=examples)
    (GEN / "realism_report.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


if __name__ == "__main__":
    res = main()
    cols = ["jobs", "job_type_right", "hours_right", "said_items_parsed", "jargon_items_parsed", "spurious_lines_per_job",
            "catch_rate", "questions", "false_questions", "questions_on_decoys", "invoice_total_exact", "invoice_sek_off"]
    print("style      " + " ".join(f"{c[:11]:>11}" for c in cols))
    for k in ["all"] + sorted(k for k in res["by_style"] if k != "all"):
        print(f"{k:10} " + " ".join(f"{str(res['by_style'][k][c]):>11}" for c in cols))
    print("\ndecoys (reason: count, asked about):")
    for k, v in res["decoys"].items():
        print(f"  {k:22} {v['count']:4} {v['asked']:4}")
