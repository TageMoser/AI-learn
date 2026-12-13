"""Builds docs/index.html: the whole demo as one static page, no server.

Why: a static page can be hosted anywhere for free (GitHub Pages, a Claude
artifact). A static page cannot run Python, so it carries static/engine.js, a
port of the backend's free path (rules, matching, pipeline), plus the data that
path reads: price list, job history, units, learned answers. Any typed or
dictated note works. tests/test_engine_parity.py keeps the port equal to the
Python.

Limits of the static build: no AI calls (voice uses the browser's own speech
recognition where it has one), and jobs live in one browser, so phone and
manager view must be the same device. The real app (uvicorn app.main:app) has
none of these limits.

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

from app import catalog, config, matching, models, photos, providers, service, store  # noqa: E402

STATIC = store.ROOT / "static"
OUT = store.ROOT / "docs" / "index.html"


def engine_data() -> dict:
    """What static/engine.js reads: the same inputs the Python pipeline reads."""
    return {
        "items": [{**p.model_dump(), "spoken": p.spoken} for p in catalog.PRICE_ITEMS],
        "question": catalog.QUESTION, "refrigerants": catalog.REFRIGERANTS,
        "history": [{"job_id": j.job_id, "date": j.date, "site_id": j.site_id, "plant_id": j.plant_id, "job_type": j.job_type,
                     "lines": [[l.code, l.qty, l.source] for l in j.lines]} for j in store.HISTORY],
        "plants": {pid: {"refrigerant": p.refrigerant} for pid, p in store.PLANTS.items()},
        "sites": {sid: {"segment": s.segment, "name": s.name} for sid, s in store.SITES.items()},
        "answers": {f"{jt}|{g}": v for (jt, g), v in matching.ANSWERS.items()},
        "has_corrections": matching.HAS_CORRECTIONS, "qtys": matching.QTYS,
        "labels": models.JOB_TYPE_LABEL, "system_len": len(providers.SYSTEM), "place_words": photos._PLACE_WORDS,
        "cfg": {k: getattr(config, k) for k in ("PARSE_CLOCK", "PARSE_SLANG", "PARSE_ASIDES", "LEARN_FROM_ANSWERS", "ANSWER_PRIOR",
                                                "SIMILAR_K", "ASK_THRESHOLD", "MAX_QUESTIONS", "STT_EUR_PER_MIN", "SEK_PER_EUR",
                                                "LLM_EUR_PER_M_IN", "LLM_EUR_PER_M_OUT", "STT_MODEL", "LLM_MODEL")},
    }


def part(page: str, tag: str) -> str:
    html = (STATIC / page).read_text(encoding="utf-8")
    return re.findall(rf"<{tag}[^>]*>(.*?)</{tag}>", html, re.S)[-1]


def main_class(page: str) -> str:
    """The page's own <main class>, so each screen keeps its layout."""
    m = re.search(r'<main class="([^"]*)"', (STATIC / page).read_text(encoding="utf-8"))
    return m.group(1) if m else ""


def price_demo() -> dict:
    """The price import in Settings, for the one-file demo: the two sample files
    and the report the server's import (PRICES.md) makes from them. The page has
    no server to read other files."""
    fix = json.loads((STATIC / "demo_price_import.json").read_text(encoding="utf-8"))
    rows = [r.split(";") for r in fix["prices_csv"].splitlines()[2:] if r.strip()]
    arts = [{"article_no": r[0], "name": r[1], "unit": {"st": "pcs", "tim": "h"}.get(r[2], r[2]),
             "unit_price_sek": float(r[3].replace(" ", "").replace(",", ".")) if r[3].strip() else None, "category": r[4]} for r in rows]
    return {"prices_csv": fix["prices_csv"], "invoices_csv": fix["invoices_csv"], "report": fix["report"], "articles": arts}


SCREENS = [("signin", "signin.html"), ("tech", "index.html"), ("my", "my.html"), ("manager", "manager.html"),
           ("sites", "sites.html"), ("billing", "billing.html"), ("catchrate", "catchrate.html"), ("people", "people.html"), ("settings", "settings.html")]


def main(out=OUT) -> None:
    service.startup()
    meta = {**service.meta(), "static": True}
    data = {"meta": meta, "seed": service.manager_jobs(), "catchrate": service.catchrate(),
            "records": {pid: service.plant_record(pid) for pid in store.PLANTS},
            # what a photo of each unit reads as without an AI key (app/photos.py, demo_analysis)
            "plants": {pid: photos.demo_analysis(p, "", "").model_dump() for pid, p in store.PLANTS.items()},
            # each engineer's recent units, from the job history (the page adds jobs made in the browser)
            "recent": {tid: service.recent_units(tid, limit=20) for tid in store.TECHS},
            "allowed": {sid: photos.photos_allowed(sid) for sid in store.SITES},
            "export_columns": service.EXPORT_COLUMNS,
            "price_demo": price_demo()}

    common = (STATIC / "common.js").read_text(encoding="utf-8")
    # a single file has no /static folder, so the font travels inside the stylesheet
    font = base64.b64encode((STATIC / "geist-latin.woff2").read_bytes()).decode()
    css = (STATIC / "app.css").read_text(encoding="utf-8").replace("/static/geist-latin.woff2", f"data:font/woff2;base64,{font}")
    common = re.sub(r"async function api\(.*?\n}\n", "", common, flags=re.S)       # the shim provides api()
    sections, scripts = [], []
    for sid, page in SCREENS:
        sections.append(f'<main class="screen {main_class(page)} hide" id="screen-{sid}"><span id="mode" class="hide"></span>{part(page, "main")}</main>')
        # each screen's script runs with $ scoped to its own section, so ids may repeat;
        # back() runs each time the screen is shown
        scripts.append(f'(function(ROOT){{ const $ = (s, el = ROOT) => el.querySelector(s);\n{part(page, "script")}\n'
                       f'if (typeof back === "function") ROOT.addEventListener("show", () => Promise.resolve(back()).catch(e => console.error(e))); }})(document.getElementById("screen-{sid}"));')
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#ffffff">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%23212121'/%3E%3Cpath d='M8 13v6M12 9v14M16 12v8M20 8v16M24 13v6' stroke='%23fc5e0d' stroke-width='2.4' stroke-linecap='round'/%3E%3C/svg%3E">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<title>Work orders by voice: click-through demo</title>
<meta name="claude:search" content="Click-through demo of a voice work-order assistant for refrigeration service engineers, on synthetic data. Engineers type or say what they did, answer yes or no check questions, and the draft invoice goes to the manager to edit, approve and export. Sites, billing and results screens. White, neutral design with a sidebar on desktop and bottom tabs on a phone.">
<style>{css}</style>
</head>
<body>
<header class="top"><h1>Work orders</h1><span class="badge">Demo</span><nav></nav><div class="me"></div></header>
{chr(10).join(sections)}
<script>const DATA = {json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")};</script>
<script>const ENGINE = {json.dumps(engine_data(), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")};</script>
<script>{(STATIC / "engine.js").read_text(encoding="utf-8")}</script>
<script>{(STATIC / "static_shim.js").read_text(encoding="utf-8")}</script>
<script>{common}</script>
<script>{chr(10).join(scripts)}</script>
<script>
const SCREENS = {json.dumps([sid for sid, _ in SCREENS])};
function show() {{
  // the screen in the address, unless it isn't this person's: then their home, or sign in
  let s = location.hash.slice(1), w = signedIn();
  if (!SCREENS.includes(s)) s = w ? HOME[w.role] : "signin";
  if (s !== "signin" && (!w || !navOf(w).some(([p]) => p === s))) s = w ? HOME[w.role] : "signin";
  if (location.hash.slice(1) !== s) history.replaceState(null, "", "#" + s);
  document.querySelectorAll(".screen").forEach(el => el.classList.toggle("hide", el.id !== "screen-" + s));
  shell(s);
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
    print(f"wrote {out} ({len(html) / 1024:.0f} KB)")


if __name__ == "__main__":
    import sys
    from pathlib import Path
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)
