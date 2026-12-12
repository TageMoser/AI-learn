"""Loads the synthetic data and keeps new jobs.

Two ways to keep jobs:

- Local file (default): jobs live in memory and are mirrored to one JSON file.
  Right for a laptop or for Render, where one process serves everybody.
- Shared Redis over HTTPS (Upstash, also sold as Vercel KV): used when
  KV_REST_API_URL/KV_REST_API_TOKEN or UPSTASH_REDIS_REST_URL/TOKEN are set.
  Needed on Vercel, where each request can land on a different instance with
  its own memory: without it, a job recorded on the phone can be missing on
  the manager's laptop. Free tier is plenty for a demo. No extra package: the
  REST API is plain HTTPS.

- Postgres (Supabase, EU region) for the pilot: used when DATABASE_URL or
  POSTGRES_URL is set, and wins over the other two. Photos then go to a private
  Supabase Storage bucket in the same project (app/filestore.py). See
  docs/eu-hosting.md.
"""
from __future__ import annotations

import base64
import json
import os
import threading
import urllib.request
from pathlib import Path

from . import db, filestore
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

_KV_URL = (os.getenv("KV_REST_API_URL") or os.getenv("UPSTASH_REDIS_REST_URL") or "").rstrip("/")
_KV_TOKEN = os.getenv("KV_REST_API_TOKEN") or os.getenv("UPSTASH_REDIS_REST_TOKEN") or ""
SHARED = bool(_KV_URL and _KV_TOKEN)
_HASH = os.getenv("KV_JOBS_KEY", "wo-demo:jobs")
ON_VERCEL = bool(os.getenv("VERCEL"))
PG = db.ENABLED


def _kv(*cmd):
    """One Redis command over Upstash's REST API."""
    req = urllib.request.Request(_KV_URL, data=json.dumps([str(c) for c in cmd]).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {_KV_TOKEN}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        out = json.loads(r.read())
    if "error" in out:
        raise RuntimeError(out["error"])
    return out.get("result")


def storage() -> str:
    if PG:
        return "postgres"
    return "shared" if SHARED else ("memory-per-instance" if ON_VERCEL else "file")


def refresh() -> None:
    """Pull every job from shared storage, so this instance sees what others saved.
    A no-op for the local file, where this process is the only writer."""
    if PG:
        fresh = {j["job_id"]: DraftWorkOrder(**j) for j in db.all_jobs()}
        with _lock:
            JOBS.clear()
            JOBS.update(fresh)
        return
    if not SHARED:
        return
    flat = _kv("HGETALL", _HASH) or []
    fresh = {flat[i]: DraftWorkOrder(**json.loads(flat[i + 1])) for i in range(0, len(flat), 2)}
    with _lock:
        JOBS.clear()
        JOBS.update(fresh)


def get(job_id: str) -> DraftWorkOrder | None:
    """The latest copy of one job (another instance may have changed it)."""
    if PG:
        raw = db.get_job(job_id)
        if raw is None:
            return None
        with _lock:
            JOBS[job_id] = DraftWorkOrder(**raw)
    elif SHARED:
        raw = _kv("HGET", _HASH, job_id)
        if raw is None:
            return None
        with _lock:
            JOBS[job_id] = DraftWorkOrder(**json.loads(raw))
    return JOBS.get(job_id)


def load_jobs() -> None:
    if PG or SHARED:
        refresh()
    elif _file.exists():
        for j in json.loads(_file.read_text(encoding="utf-8")):
            JOBS[j["job_id"]] = DraftWorkOrder(**j)


def save(job: DraftWorkOrder) -> DraftWorkOrder:
    with _lock:
        JOBS[job.job_id] = job
        if PG:
            db.save_job(job.model_dump())
            return job
        if SHARED:
            _kv("HSET", _HASH, job.job_id, json.dumps(job.model_dump(), ensure_ascii=False))
            return job
        try:
            RUNTIME.mkdir(parents=True, exist_ok=True)
            _file.write_text(json.dumps([j.model_dump() for j in JOBS.values()], ensure_ascii=False), encoding="utf-8")
        except OSError as e:                      # read-only disk: keep going with memory only
            print(f"[store] could not write {_file}: {e!r}")
    return job


def reset() -> None:
    with _lock:
        JOBS.clear()
        SITE_SETTINGS.clear()
        if PG:
            paths = db.all_photo_paths()
            db.reset()
            if filestore.ENABLED:
                filestore.delete(paths)
        elif SHARED:
            _kv("DEL", _HASH)
            _kv("DEL", _PHOTOS)
            _kv("DEL", _SETTINGS)
        else:
            for f in (_file, _settings_file()):
                if f.exists():
                    f.unlink()
            for f in (RUNTIME / "photos").glob("*") if (RUNTIME / "photos").exists() else ():
                f.unlink()


# ------------------------------------------------------------ site settings
# Per-site switches the manager can change, for now only whether photos are
# allowed. Kept apart from sites.json, which is generated data.
SITE_SETTINGS: dict[str, dict] = {}
_SETTINGS = _HASH + ":sites"


def _settings_file() -> Path:
    return RUNTIME / "site_settings.json"


def site_settings(site_id: str) -> dict:
    if PG:
        raw = db.get_site_settings(site_id)
        if raw is not None:
            SITE_SETTINGS[site_id] = raw
    elif SHARED:
        raw = _kv("HGET", _SETTINGS, site_id)
        if raw is not None:
            SITE_SETTINGS[site_id] = json.loads(raw)
    elif not SITE_SETTINGS and _settings_file().exists():
        SITE_SETTINGS.update(json.loads(_settings_file().read_text(encoding="utf-8")))
    return SITE_SETTINGS.get(site_id, {})


def save_site_settings(site_id: str, settings: dict) -> dict:
    with _lock:
        SITE_SETTINGS[site_id] = settings
        if PG:
            db.save_site_settings(site_id, settings)
            return settings
        if SHARED:
            _kv("HSET", _SETTINGS, site_id, json.dumps(settings, ensure_ascii=False))
            return settings
        try:
            RUNTIME.mkdir(parents=True, exist_ok=True)
            _settings_file().write_text(json.dumps(SITE_SETTINGS, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            print(f"[store] could not write {_settings_file()}: {e!r}")
    return settings


# ------------------------------------------------------------------ photos
# The image itself, apart from the job so a job stays small to load. On
# shared storage a big image is not kept (Upstash's free tier caps a request
# at 1 MB); what was read off it is still kept on the job.
_PHOTOS = _HASH + ":photos"
MAX_SHARED_PHOTO_BYTES = 700_000


def save_photo(photo_id: str, data: bytes, content_type: str, job_id: str = "") -> bool:
    if PG:
        if not filestore.ENABLED:                # never fall back to a database blob or /tmp
            print("[store] Postgres is on but Supabase Storage is not configured: photo not kept")
            return False
        job_id = job_id or photo_id.split("-P")[0]
        path = f"{job_id}/{photo_id}"            # one folder per job
        filestore.put(path, data, content_type)
        db.save_photo(photo_id, job_id, content_type, len(data), path)
        return True
    if SHARED:
        if len(data) > MAX_SHARED_PHOTO_BYTES:
            return False
        _kv("HSET", _PHOTOS, photo_id, json.dumps({"type": content_type, "b64": base64.b64encode(data).decode()}))
        return True
    try:
        folder = RUNTIME / "photos"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / photo_id).write_bytes(data)
        (folder / f"{photo_id}.type").write_text(content_type, encoding="utf-8")
        return True
    except OSError as e:
        print(f"[store] could not keep photo {photo_id}: {e!r}")
        return False


def load_photo(photo_id: str) -> tuple[bytes, str] | None:
    if PG:
        rec = db.get_photo(photo_id)
        if rec is None or not filestore.ENABLED:
            return None
        data = filestore.get(rec[0])
        return (data, rec[1]) if data is not None else None
    if SHARED:
        raw = _kv("HGET", _PHOTOS, photo_id)
        if raw is None:
            return None
        d = json.loads(raw)
        return base64.b64decode(d["b64"]), d["type"]
    f = RUNTIME / "photos" / photo_id
    if not f.exists():
        return None
    return f.read_bytes(), (RUNTIME / "photos" / f"{photo_id}.type").read_text(encoding="utf-8")


def delete_photo(photo_id: str) -> None:
    if PG:
        path = db.delete_photo(photo_id)
        if path and filestore.ENABLED:
            filestore.delete([path])
        return
    if SHARED:
        _kv("HDEL", _PHOTOS, photo_id)
        return
    for f in (RUNTIME / "photos" / photo_id, RUNTIME / "photos" / f"{photo_id}.type"):
        if f.exists():
            f.unlink()


def next_job_id() -> str:
    if PG:
        return f"N-{db.next_job_number()}"
    if SHARED:                                    # two instances must never hand out the same number
        return f"N-{2000 + int(_kv('INCR', _HASH + ':seq'))}"
    with _lock:
        n = 1 + max([int(k.split("-")[1]) for k in JOBS] or [1000])
    return f"N-{n}"
