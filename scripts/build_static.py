"""Builds docs/index.html: the whole demo as one static page, no server.

Why: a static page can be hosted anywhere for free (GitHub Pages, a Claude
artifact). A static page cannot run Python, so this script runs the real
pipeline now, for every demo note and every possible yes/no answer path, and
embeds the results. The page then only looks things up.

Limits of the static build: demo notes only (no free text, no microphone, no
AI calls), and jobs live in one browser, so phone and manager view must be the
same device. The real app (uvicorn app.main:app) has none of these limits.

Run:  python -m scripts.build_static
"""
from __future__ import annotations

import base64
import json
import os
import re
import tempfile

os.environ["RUNTIME_DIR"] = tempfile.mkdtemp()
os.environ.pop("AI_API_KEY", None)

from app import photos, pipeline, service, store  # noqa: E402

STATIC = store.ROOT / "static"
OUT = store.ROOT / "docs" / "index.html"


def tree(job) -> dict:
    """The job now, plus what it becomes after a yes or a no to the open question."""
    node = {"job": service._view(job)}
    q = next((q for q in job.questions if q.answer is None), None)
    if q:
        for key, yes in (("yes", True), ("no", False)):
            node[key] = tree(pipeline.answer(job.model_copy(deep=True), q.question_id, yes, "tap"))
    return node


def part(page: str, tag: str) -> str:
    html = (STATIC / page).read_text(encoding="utf-8")
    return re.findall(rf"<{tag}[^>]*>(.*?)</{tag}>", html, re.S)[-1]


def main(out=OUT) -> None:
    service.startup()
    meta = {**service.meta(), "static": True}
    trees = []
    for n in store.DEMO_NOTES:
        job = pipeline.create_job(technician_id=n["technician_id"], site_id=n["site_id"], plant_id=n["plant_id"],
                                  transcript=n["note"], audio_seconds=round(len(n["note"].split()) / 2.3 + 2, 1),
                                  use_llm=False, job_id="N-X")
        trees.append(tree(job))
    data = {"meta": meta, "trees": trees, "seed": service.manager_jobs(), "catchrate": service.catchrate(),
            "records": {pid: service.plant_record(pid) for pid in store.PLANTS},
            # what a photo of each unit reads as without an AI key (app/photos.py, demo_analysis)
            "plants": {pid: photos.demo_analysis(p, "", "").model_dump() for pid, p in store.PLANTS.items()}}

    common = (STATIC / "common.js").read_text(encoding="utf-8")
    # a single file has no /static folder, so the font travels inside the stylesheet
    font = base64.b64encode((STATIC / "geist-latin.woff2").read_bytes()).decode()
    css = (STATIC / "app.css").read_text(encoding="utf-8").replace("/static/geist-latin.woff2", f"data:font/woff2;base64,{font}")
    common = re.sub(r"async function api\(.*?\n}\n", "", common, flags=re.S)       # the shim provides api()
    screens = [("tech", "index.html", "Engineer"), ("manager", "manager.html", "Manager"), ("catchrate", "catchrate.html", "Results")]
    sections, scripts = [], []
    for sid, page, _ in screens:
        wide = " chat" if sid == "tech" else " wide"
        sections.append(f'<main class="screen{wide} hide" id="screen-{sid}"><span id="mode" class="hide"></span>{part(page, "main")}</main>')
        extra = 'ROOT.addEventListener("show", back);' if sid == "manager" else ""
        # each screen's script runs with $ scoped to its own section, so ids may repeat
        scripts.append(f'(function(ROOT){{ const $ = (s, el = ROOT) => el.querySelector(s);\n{part(page, "script")}\n{extra} }})(document.getElementById("screen-{sid}"));')
    nav = "".join(f'<a href="#{sid}" data-s="{sid}">{label}</a>' for sid, _, label in screens)
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#212121">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%23212121'/%3E%3Cpath d='M8 13v6M12 9v14M16 12v8M20 8v16M24 13v6' stroke='%23fc5e0d' stroke-width='2.4' stroke-linecap='round'/%3E%3C/svg%3E">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black">
<title>Work orders by voice: click-through demo</title>
<meta name="claude:search" content="Click-through demo of a voice work-order assistant for refrigeration service engineers, on synthetic data. The engineer screen is a chat: tap a sample job, answer yes or no check questions, and the draft invoice goes to the manager screen to edit and approve. A results tab shows catch-rate numbers. Warm off-white page, dark top bar, orange accent, bottom tabs on a phone.">
<style>{css}</style>
</head>
<body>
<header class="top"><h1>Work orders</h1><span class="badge">Demo</span><nav>{nav}</nav></header>
{chr(10).join(sections)}
<script>const DATA = {json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")};</script>
<script>{(STATIC / "static_shim.js").read_text(encoding="utf-8")}</script>
<script>{common}</script>
<script>{chr(10).join(scripts)}</script>
<script>
function show() {{
  const s = ["tech", "manager", "catchrate"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "tech";
  document.querySelectorAll(".screen").forEach(el => el.classList.toggle("hide", el.id !== "screen-" + s));
  document.querySelectorAll("header nav a").forEach(a => a.classList.toggle("on", a.dataset.s === s));
  document.getElementById("screen-" + s).dispatchEvent(new Event("show"));
  window.scrollTo(0, 0);
}}
let first = true;
function route() {{ if (first) {{ first = false; return show(); }} morph(null, show); }}
window.addEventListener("hashchange", route); route();
</script>
</body>
</html>
"""
    out.parent.mkdir(exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"wrote {out} ({len(html) / 1024:.0f} KB, {len(trees)} demo notes)")


if __name__ == "__main__":
    import sys
    from pathlib import Path
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)
