"""static/engine.js (the one-file demo's job engine) must give the same result as
the Python backend: same fields from the note, same questions, same lines after
each answer, same additions. Runs both on every held-out note, the demo notes
and some free-typed ones. Needs node; skipped without it."""
import json
import shutil
import subprocess

import pytest

from app import matching, pipeline, rules, store
from scripts.build_static import engine_data

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node is not installed")

TYPED = [
    "Swapped the TX valve, three hours",
    "Leak search on the cold room. Found a leak on a Schrader valve and fixed it. Pressure-tested with nitrogen. Three and a half hours on site.",
    "fan motor dead on the evaporator replaced it took two hours",
    "Annual service, checked pressures and temperatures, from quarter past eight to half eleven",
    "Topped up 3 kilos of gas and brazed a joint, 2 hours, then half an hour at the depot with the scrap",
    "hello",
    "Why the hell would I use leak detection spray?",
    "Changed the door gasket on the freezer and cleaned the whole condenser coil properly",
    "Did you want me to top up 2 kg of gas",
    "Today I went to the store and changed their vent system thing and it took me around two hours",
    "Cleaned the whole thing and swapped a valve on the other line, 3 hours",
]
MORE = ["Also replaced the filter drier", "used leak spray and 2 kg of R449A", "nothing else", "it took two hours"]

RUN = r"""
const fs = require("fs"); const [data, cases] = process.argv.slice(1, 3).map(f => JSON.parse(fs.readFileSync(f, "utf8")));
globalThis.ENGINE = data;
const { Engine } = require(process.argv[3]);
const out = cases.map(c => {
  const f = Engine.extract(c.note);
  const j = Engine.create_job({ technician_id: c.technician_id, site_id: c.site_id, plant_id: c.plant_id, transcript: c.note,
    audio_seconds: 10, job_id: "N-X", created_at: "2026-01-01T00:00:00" });
  const steps = [snap(j)];
  for (const yes of c.answers) { const q = j.questions.find(q => q.answer === null); if (!q) break; Engine.answer(j, q.question_id, yes, "tap"); steps.push(snap(j)); }
  const added = Engine.add_more(j, c.more, 3).map(l => [l.code, l.qty]);
  return { fields: f, steps, added, after: snap(j), is_note: Engine.is_note(c.note) };
});
function snap(j) {
  return { type: j.job_type, status: j.status, total: j.total_sek, location: j.location_said, work_done: j.work_done,
    lines: j.lines.map(l => [l.code, l.qty, l.source]), questions: j.questions.map(q => [q.question_id, q.code, q.text, q.evidence.typical_qty, q.evidence.with_item_count, q.evidence.example_text]) };
}
process.stdout.write(JSON.stringify(out));
"""


def snap(j):
    return {"type": j.job_type, "status": j.status, "total": j.total_sek, "location": j.location_said, "work_done": j.work_done,
            "lines": [[l.code, l.qty, l.source] for l in j.lines],
            "questions": [[q.question_id, q.code, q.text, q.evidence.typical_qty, q.evidence.with_item_count, q.evidence.example_text]
                          for q in j.questions]}


def python_side(c):
    f = rules.extract(c["note"]).model_dump()
    j = pipeline.create_job(technician_id=c["technician_id"], site_id=c["site_id"], plant_id=c["plant_id"], transcript=c["note"],
                            audio_seconds=10, use_llm=False, job_id="N-X")
    steps = [snap(j)]
    for yes in c["answers"]:
        q = next((q for q in j.questions if q.answer is None), None)
        if not q:
            break
        pipeline.answer(j, q.question_id, yes, "tap")
        steps.append(snap(j))
    added = [[l.code, l.qty] for l in pipeline.add_more(j, c["more"], 3, use_llm=False)]
    from app.service import ServiceError, _check_is_a_note
    try:
        _check_is_a_note(c["note"])
        ok = True
    except ServiceError:
        ok = False
    return {"fields": f, "steps": steps, "added": added, "after": snap(j), "is_note": ok}


def cases():
    out = []
    holdout = json.loads((store.GEN / "holdout.json").read_text(encoding="utf-8"))
    for i, h in enumerate(holdout + store.DEMO_NOTES):
        out.append({**{k: h[k] for k in ("technician_id", "site_id", "plant_id", "note")},
                    "answers": [bool((i >> b) & 1) for b in range(3)], "more": MORE[i % len(MORE)]})
    first = holdout[0]
    for i, t in enumerate(TYPED):
        out.append({**{k: first[k] for k in ("technician_id", "site_id", "plant_id")}, "note": t, "answers": [True, False, True],
                    "more": MORE[i % len(MORE)]})
    return out


def test_engine_matches_python(tmp_path):
    matching.load_answer_log()                     # other tests learn from answers: start from the same counts
    store.JOBS.clear()                             # and with no engineer's own answers (the one-file demo has none)
    cs = cases()
    py = [python_side(c) for c in cs]
    (tmp_path / "data.json").write_text(json.dumps(engine_data()), encoding="utf-8")
    (tmp_path / "cases.json").write_text(json.dumps(cs), encoding="utf-8")
    run = subprocess.run([NODE, "-e", RUN, str(tmp_path / "data.json"), str(tmp_path / "cases.json"),
                          str(store.ROOT / "static" / "engine.js")], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr
    norm = lambda x: json.loads(json.dumps(x), parse_int=float)     # 5 and 5.0 are the same number
    js, py = norm(json.loads(run.stdout)), norm(py)
    bad = []
    for c, p, j in zip(cs, py, js):
        p["fields"].pop("location", None), j["fields"].pop("location", None)
        for k in ("unpriced", "likely", "clarify", "place_said"):  # only the language model fills these in
            p["fields"].pop(k, None)
        if json.dumps(p, sort_keys=True) != json.dumps(j, sort_keys=True):
            diff = {k: (p[k], j[k]) for k in p if json.dumps(p[k], sort_keys=True) != json.dumps(j[k], sort_keys=True)}
            bad.append((c["note"][:80], diff))
    assert not bad, f"{len(bad)} of {len(cs)} notes differ. First: {json.dumps(bad[0], ensure_ascii=False)[:3000]}"
