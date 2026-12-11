"""Front door for the static build: the page calls handle() instead of HTTP.

scripts/build_static.py copies this package into a static site. In the browser
Pyodide runs it, and static/common.js routes every api() call here. Only demo
mode works this way: there is no server to hold an API key.
"""
from __future__ import annotations

import json
import re

from . import service

ROUTES = [
    ("GET", r"/api/meta", lambda m, b: service.meta()),
    ("POST", r"/api/jobs", lambda m, b: service.create_job(b["technician_id"], b["site_id"], b["plant_id"],
                                                             b.get("text", ""), b.get("duration_seconds", 0))),
    ("GET", r"/api/jobs/([\w-]+)", lambda m, b: service.get_job(m[1])),
    ("POST", r"/api/jobs/([\w-]+)/questions/([\w-]+)/answer", lambda m, b: service.answer_tap(m[1], m[2], b["yes"])),
    ("POST", r"/api/jobs/([\w-]+)/more", lambda m, b: service.add_more(m[1], b.get("text", ""))),
    ("GET", r"/api/manager/jobs", lambda m, b: service.manager_jobs()),
    ("PUT", r"/api/jobs/([\w-]+)/lines", lambda m, b: service.edit_lines(m[1], b["lines"])),
    ("POST", r"/api/jobs/([\w-]+)/approve", lambda m, b: service.approve(m[1])),
    ("GET", r"/api/plants/([\w-]+)/record", lambda m, b: service.plant_record(m[1])),
    ("GET", r"/api/sites/([\w-]+)/memory", lambda m, b: service.site_memory(m[1])),
    ("PUT", r"/api/sites/([\w-]+)/photo-policy", lambda m, b: service.set_photo_policy(m[1], b["allowed"], b.get("note", ""))),
    ("GET", r"/api/catchrate", lambda m, b: service.catchrate()),
    ("POST", r"/api/demo/reset", lambda m, b: service.demo_reset()),
]


def handle(method: str, path: str, body_json: str = "") -> str:
    """Returns JSON: {"status": int, "data": ...}."""
    body = json.loads(body_json) if body_json else {}
    for verb, pattern, fn in ROUTES:
        m = re.fullmatch(pattern, path)
        if verb == method and m:
            try:
                return json.dumps({"status": 200, "data": fn(m, body)}, ensure_ascii=False)
            except service.ServiceError as e:
                return json.dumps({"status": e.status, "data": {"detail": e.message}}, ensure_ascii=False)
            except (KeyError, ValueError, TypeError) as e:
                return json.dumps({"status": 400, "data": {"detail": f"Bad request: {e}"}}, ensure_ascii=False)
    return json.dumps({"status": 404, "data": {"detail": "Not found"}})
