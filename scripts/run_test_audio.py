"""Send the Swedish test clips (scripts/make_test_audio.py) through the real
speech-to-text and language model, and score what comes back.

For each clip: word error rate of the transcript against the text that was
spoken, and whether the draft has the same labour hours and materials as the
same note parsed from text. Needs AI_API_KEY (costs about 0.1 SEK in all).

Run:  AI_API_KEY=... STT_LANGUAGE=sv python -m scripts.run_test_audio
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile

os.environ.setdefault("RUNTIME_DIR", tempfile.mkdtemp())

from app import config, rules, service  # noqa: E402
from app.store import ROOT  # noqa: E402

DIR = ROOT / "data" / "test_audio"


def wer(ref: str, hyp: str) -> float:
    r, h = re.findall(r"\w+", ref.lower()), re.findall(r"\w+", hyp.lower())
    d = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        prev, d[0] = d[0], i
        for j, hw in enumerate(h, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (rw != hw))
    return d[len(h)] / max(1, len(r))


def main() -> None:
    if config.MOCK:
        sys.exit("Set AI_API_KEY first: this script tests the paid path.")
    clips = json.loads((DIR / "manifest.json").read_text(encoding="utf-8"))
    rows = []
    for c in clips:
        audio = (DIR / c["file"]).read_bytes()
        job = service.create_job(c["technician_id"], c["site_id"], c["plant_id"], audio=audio, filename=c["file"])
        want = rules.extract(c["text_sv"])
        got = {l["code"]: l["qty"] for l in job["lines"] if l["source"] == "note"}
        want_lines = {m["code"]: m["qty"] for m in want.materials}
        ok = got.get("ARB") == want.labour_hours and all(got.get(k) == v for k, v in want_lines.items())
        rows.append(dict(file=c["file"], wer=round(wer(c["text_sv"], job["transcript"]), 3), fields_ok=ok,
                         structured_by=job["structured_by"], cost_sek=job["cost"]["total_sek"],
                         heard=job["transcript"]))
        print(f"{c['file']:14} WER {rows[-1]['wer']:.2f}  fields {'ok ' if ok else 'BAD'}  {job['structured_by']}")
    n = len(rows)
    print(f"\nmean WER {sum(r['wer'] for r in rows) / n:.3f}, fields right {sum(r['fields_ok'] for r in rows)}/{n}, "
          f"cost {sum(r['cost_sek'] for r in rows):.3f} SEK")
    (DIR / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
