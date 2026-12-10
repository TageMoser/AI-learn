"""Loads the synthetic data and keeps new jobs.

Jobs live in memory and are mirrored to one JSON file. That is enough for a
demo with a handful of users; a pilot would swap this file for Postgres.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from .models import DraftWorkOrder, HoldoutJob, PastJob, Plant, Site, Technician

ROOT = Path(__file__).resolve().parent.parent
GEN = ROOT / "data" / "generated"
# Serverless hosts (Vercel) have a read-only code folder; only /tmp is writable.
_default_runtime = "/tmp/rostarbetsorder" if os.getenv("VERCEL") else ROOT / "data" / "runtime"
RUNTIME = Path(os.getenv("RUNTIME_DIR", _default_runtime))


def _load(name: str):
    return json.loads((GEN / name).read_text(encoding="utf-8"))


SITES: dict[str, Site] = {s["site_id"]: Site(**s) for s in _load("sites.json")}
PLANTS: dict[str, Plant] = {p.plant_id: p for s in SITES.values() for p in s.plants}
TECHS: dict[str, Technician] = {t["technician_id"]: Technician(**t) for t in _load("technicians.json")}
HISTORY: list[PastJob] = [PastJob(**j) for j in _load("history.json")]
HOLDOUT: list[HoldoutJob] = [HoldoutJob(**j) for j in _load("holdout.json")]
DEMO_NOTES: list[dict] = _load("demo_notes.json")

_lock = threading.Lock()
JOBS: dict[str, DraftWorkOrder] = {}
_file = RUNTIME / "jobs.json"


def load_jobs() -> None:
    if _file.exists():
        for j in json.loads(_file.read_text(encoding="utf-8")):
            JOBS[j["job_id"]] = DraftWorkOrder(**j)


def save(job: DraftWorkOrder) -> DraftWorkOrder:
    with _lock:
        JOBS[job.job_id] = job
        try:
            RUNTIME.mkdir(parents=True, exist_ok=True)
            _file.write_text(json.dumps([j.model_dump() for j in JOBS.values()], ensure_ascii=False), encoding="utf-8")
        except OSError as e:                      # read-only disk: keep going with memory only
            print(f"[store] could not write {_file}: {e!r}")
    return job


def reset() -> None:
    with _lock:
        JOBS.clear()
        if _file.exists():
            _file.unlink()


def next_job_id() -> str:
    with _lock:
        n = 1 + max([int(k.split("-")[1]) for k in JOBS] or [1000])
    return f"N-{n}"
