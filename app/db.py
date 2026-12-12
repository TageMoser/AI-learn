"""Postgres storage for the pilot (Supabase, EU region).

Used when DATABASE_URL (or POSTGRES_URL, which the Supabase integration on
Vercel sets) is present. Each call opens a short connection: on Vercel use
Supabase's *transaction pooler* (port 6543), which is made for many short
connections from serverless functions. The pooler does not support prepared
statements, so they are switched off.

The schema is in db/migrations; apply it with `python -m scripts.migrate`.
"""
from __future__ import annotations

import json
import os
from contextlib import contextmanager

URL = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or ""
ENABLED = bool(URL)


@contextmanager
def _conn():
    import psycopg                                 # only needed when Postgres is configured
    with psycopg.connect(URL, prepare_threshold=None, connect_timeout=5, autocommit=True) as c:
        yield c


def _rows(sql: str, *args) -> list[tuple]:
    with _conn() as c, c.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall() if cur.description else []


def _one(sql: str, *args):
    rows = _rows(sql, *args)
    return rows[0] if rows else None


# ------------------------------------------------------------------ jobs
def all_jobs() -> list[dict]:
    return [r[0] for r in _rows("select data from jobs order by created_at")]


def get_job(job_id: str) -> dict | None:
    r = _one("select data from jobs where job_id = %s", job_id)
    return r[0] if r else None


def save_job(job: dict) -> None:
    _rows("""insert into jobs (job_id, site_id, plant_id, technician_id, status, created_at, data)
             values (%s, %s, %s, %s, %s, %s, %s::jsonb)
             on conflict (job_id) do update set
               site_id = excluded.site_id, plant_id = excluded.plant_id,
               technician_id = excluded.technician_id, status = excluded.status,
               data = excluded.data, updated_at = now()""",
          job["job_id"], job["site_id"], job["plant_id"], job["technician_id"], job["status"],
          job["created_at"], json.dumps(job, ensure_ascii=False))


def next_job_number() -> int:
    return int(_one("select nextval('job_number_seq')")[0])


# --------------------------------------------------------- site settings
def get_site_settings(site_id: str) -> dict | None:
    r = _one("select data from site_settings where site_id = %s", site_id)
    return r[0] if r else None


def save_site_settings(site_id: str, data: dict) -> None:
    _rows("""insert into site_settings (site_id, data) values (%s, %s::jsonb)
             on conflict (site_id) do update set data = excluded.data, updated_at = now()""",
          site_id, json.dumps(data, ensure_ascii=False))


# ---------------------------------------------------------------- photos
def save_photo(photo_id: str, job_id: str, content_type: str, size: int, path: str) -> None:
    _rows("""insert into photos (photo_id, job_id, content_type, bytes, object_path) values (%s, %s, %s, %s, %s)
             on conflict (photo_id) do update set content_type = excluded.content_type,
               bytes = excluded.bytes, object_path = excluded.object_path""",
          photo_id, job_id, content_type, size, path)


def get_photo(photo_id: str) -> tuple[str, str] | None:
    """(object path, content type)"""
    r = _one("select object_path, content_type from photos where photo_id = %s", photo_id)
    return (r[0], r[1]) if r else None


def delete_photo(photo_id: str) -> str | None:
    r = _one("delete from photos where photo_id = %s returning object_path", photo_id)
    return r[0] if r else None


def all_photo_paths() -> list[str]:
    return [r[0] for r in _rows("select object_path from photos")]


# -------------------------------------------------------------- AI spend
def spent(day: str) -> float:
    r = _one("select sek from ai_spend where day = %s", day)
    return float(r[0]) if r else 0.0


def charge(day: str, sek: float) -> None:
    _rows("""insert into ai_spend (day, sek) values (%s, %s)
             on conflict (day) do update set sek = ai_spend.sek + excluded.sek""", day, sek)


def reset() -> None:
    """Demo reset: empties jobs, settings and photo records (not the spend meter)."""
    _rows("truncate jobs, site_settings, photos")
