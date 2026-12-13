"""Postgres storage for the pilot (Supabase, EU region).

Used when DATABASE_URL (or POSTGRES_URL, which the Supabase integration on
Vercel sets) is present. Each call opens a short connection: on Vercel use
Supabase's *transaction pooler* (port 6543), which is made for many short
connections from serverless functions. The pooler does not support prepared
statements, so they are switched off.

The schema is in db/migrations; apply it with `python -m scripts.migrate`.

Every company's rows are kept apart (db/migrations/002_companies.sql): each
query runs as the role wo_app with app.company_id set to the request's company
(app/tenant.py), and Postgres row level security only lets it see and write
that company's rows. The queries below filter on company_id as well; the
policies are there so a missed filter can never leak. Only the key lookup and
the company admin functions run as the owner.
"""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager

from . import tenant

URL = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or ""
ENABLED = bool(URL)


@contextmanager
def _conn():
    import psycopg                                 # only needed when Postgres is configured
    with psycopg.connect(URL, prepare_threshold=None, connect_timeout=5, autocommit=True) as c:
        yield c


def _rows(sql: str, *args) -> list[tuple]:
    """One query as the current company: inside a transaction, as wo_app, with
    app.company_id set. SET LOCAL ends with the transaction, which is what the
    transaction pooler needs."""
    with _conn() as c, c.transaction(), c.cursor() as cur:
        cur.execute("set local role wo_app")
        cur.execute("select set_config('app.company_id', %s, true)", (tenant.current(),))
        cur.execute(sql, args)
        return cur.fetchall() if cur.description else []


def _owner_rows(sql: str, *args) -> list[tuple]:
    """As the owner, outside row level security: only for companies and keys."""
    with _conn() as c, c.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall() if cur.description else []


def _one(sql: str, *args):
    rows = _rows(sql, *args)
    return rows[0] if rows else None


# ------------------------------------------------------------------ jobs
def all_jobs() -> list[dict]:
    return [r[0] for r in _rows("select data from jobs where company_id = %s order by created_at", tenant.current())]


def get_job(job_id: str) -> dict | None:
    r = _one("select data from jobs where company_id = %s and job_id = %s", tenant.current(), job_id)
    return r[0] if r else None


def save_job(job: dict) -> None:
    # created_by comes with db/migrations/003_members.sql. A database that has not
    # run it yet must still save jobs, so the column is only written once it exists.
    who = has_members_table()
    _rows(f"""insert into jobs (company_id, job_id, site_id, plant_id, technician_id, status, created_at, data{', created_by' if who else ''})
             values (%s, %s, %s, %s, %s, %s, %s, %s::jsonb{', %s' if who else ''})
             on conflict (company_id, job_id) do update set
               site_id = excluded.site_id, plant_id = excluded.plant_id,
               technician_id = excluded.technician_id, status = excluded.status,
               data = excluded.data, updated_at = now()""",
          tenant.current(), job["job_id"], job["site_id"], job["plant_id"], job["technician_id"], job["status"],
          job["created_at"], json.dumps(job, ensure_ascii=False), *([tenant.current_user()] if who else []))


def next_job_number() -> int:
    return int(_one("select nextval('job_number_seq')")[0])


# --------------------------------------------------------- site settings
def get_site_settings(site_id: str) -> dict | None:
    r = _one("select data from site_settings where company_id = %s and site_id = %s", tenant.current(), site_id)
    return r[0] if r else None


def save_site_settings(site_id: str, data: dict) -> None:
    _rows("""insert into site_settings (company_id, site_id, data) values (%s, %s, %s::jsonb)
             on conflict (company_id, site_id) do update set data = excluded.data, updated_at = now()""",
          tenant.current(), site_id, json.dumps(data, ensure_ascii=False))


# ---------------------------------------------------------------- photos
def save_photo(photo_id: str, job_id: str, content_type: str, size: int, path: str) -> None:
    _rows("""insert into photos (company_id, photo_id, job_id, content_type, bytes, object_path)
             values (%s, %s, %s, %s, %s, %s)
             on conflict (company_id, photo_id) do update set content_type = excluded.content_type,
               bytes = excluded.bytes, object_path = excluded.object_path""",
          tenant.current(), photo_id, job_id, content_type, size, path)


def get_photo(photo_id: str) -> tuple[str, str] | None:
    """(object path, content type)"""
    r = _one("select object_path, content_type from photos where company_id = %s and photo_id = %s",
             tenant.current(), photo_id)
    return (r[0], r[1]) if r else None


def delete_photo(photo_id: str) -> str | None:
    r = _one("delete from photos where company_id = %s and photo_id = %s returning object_path",
             tenant.current(), photo_id)
    return r[0] if r else None


def all_photo_paths() -> list[str]:
    return [r[0] for r in _rows("select object_path from photos where company_id = %s", tenant.current())]


# -------------------------------------------------------------- AI spend
def spent(day: str) -> float:
    r = _one("select sek from ai_spend where company_id = %s and day = %s", tenant.current(), day)
    return float(r[0]) if r else 0.0


def charge(day: str, sek: float) -> None:
    _rows("""insert into ai_spend (company_id, day, sek) values (%s, %s, %s)
             on conflict (company_id, day) do update set sek = ai_spend.sek + excluded.sek""",
          tenant.current(), day, sek)


def reset() -> None:
    """Demo reset: empties this company's jobs, settings and photo records (not
    the spend meter). Never a truncate: that would empty every company."""
    for table in ("photos", "site_settings", "jobs"):
        _rows(f"delete from {table} where company_id = %s", tenant.current())


# ------------------------------------------------------------- companies
# As the owner: a request has no company until its key has been looked up.
_has: tuple[float, bool] = (0.0, False)


def has_companies() -> bool:
    """Is any company key set? Cached for a minute: asked on every request."""
    global _has
    if time.monotonic() - _has[0] > 60:
        _has = (time.monotonic(), bool(_owner_rows("select 1 from companies where key_hash is not null limit 1")))
    return _has[1]


def company_for_key_hash(key_hash: str) -> str | None:
    # A company with personal logins no longer accepts its shared key.
    if not has_members_table():
        r = _owner_rows("select company_id from companies where key_hash = %s", key_hash)
    else:
        r = _owner_rows("""select c.company_id from companies c where c.key_hash = %s
                           and not exists (select 1 from members m where m.company_id = c.company_id)""", key_hash)
    return r[0][0] if r else None


_members: tuple[float, bool] = (0.0, False)


def has_members_table() -> bool:
    """Personal logins need db/migrations/003_members.sql. Until it is applied
    the app runs as before (keys and the demo), instead of failing."""
    global _members
    if not ENABLED:
        return False
    if _members[1] or time.monotonic() - _members[0] > 60:      # checked again each minute until it exists
        if not _members[1]:
            try:
                _members = (time.monotonic(), bool(_owner_rows("select to_regclass('public.members') is not null")[0][0]))
            except Exception as e:
                print(f"[db] could not check for the members table: {e!r}")
                _members = (time.monotonic(), False)
    return _members[1]


def add_company(company_id: str, name: str, key_hash: str) -> None:
    global _has
    _owner_rows("""insert into companies (company_id, name, key_hash) values (%s, %s, %s)
                   on conflict (company_id) do update set name = excluded.name, key_hash = excluded.key_hash""",
                company_id, name, key_hash)
    _has = (0.0, False)


_NAMES: dict[str, str] = {}


def company_name(company_id: str) -> str:
    """The name people see ("NCG Kyl AB"); remembered, since it is read on every page."""
    if company_id not in _NAMES:
        r = _owner_rows("select name from companies where company_id = %s", company_id)
        _NAMES[company_id] = (r[0][0] if r else "") or company_id
    return _NAMES[company_id]


def list_companies() -> list[tuple]:
    """(id, name, has a key, jobs, photos, created)"""
    return _owner_rows("""select c.company_id, c.name, c.key_hash is not null,
                                 (select count(*) from jobs j where j.company_id = c.company_id),
                                 (select count(*) from photos p where p.company_id = c.company_id),
                                 c.created_at
                          from companies c order by c.created_at""")


def delete_company_rows(company_id: str) -> list[str]:
    """Erase one company's data (end of contract, GDPR). Returns the photo
    paths so the caller can delete the files too. Keeps the company row with
    its key removed, so the id is not reused by accident."""
    global _has
    with tenant.use(company_id):
        paths = all_photo_paths()
        for table in ("photos", "site_settings", "jobs", "ai_spend"):
            _rows(f"delete from {table} where company_id = %s", company_id)
    _owner_rows("update companies set key_hash = null where company_id = %s", company_id)
    _has = (0.0, False)
    return paths


# --------------------------------------------------------------- members
# As the owner: the person's company is what we are trying to find out.
_COLS = "user_id::text, company_id, email, name, role, must_change_password"


def _member(row) -> dict | None:
    if not row:
        return None
    return dict(zip(("user_id", "company_id", "email", "name", "role", "must_change_password"), row[0]))


def member(user_id: str) -> dict | None:
    import re
    if not re.fullmatch(r"[0-9a-f-]{36}", user_id or ""):
        return None
    return _member(_owner_rows(f"select {_COLS} from members where user_id = %s", user_id))


def member_by_email(email: str) -> dict | None:
    return _member(_owner_rows(f"select {_COLS} from members where email = %s", email.lower()))


def add_member(user_id: str, company_id: str, email: str, name: str, role: str) -> None:
    _owner_rows("insert into members (user_id, company_id, email, name, role) values (%s, %s, %s, %s, %s)",
                user_id, company_id, email.lower(), name, role)


def set_must_change(user_id: str, value: bool) -> None:
    _owner_rows("update members set must_change_password = %s where user_id = %s", value, user_id)


def set_role(user_id: str, company_id: str, role: str) -> None:
    _owner_rows("update members set role = %s where user_id = %s and company_id = %s", role, user_id, company_id)


def remove_member(user_id: str) -> None:
    _owner_rows("delete from members where user_id = %s", user_id)


def members_of(company_id: str) -> list[dict]:
    rows = _owner_rows(f"select {_COLS} from members where company_id = %s order by created_at", company_id)
    return [_member([r]) for r in rows]


def company_has_members(company_id: str) -> bool:
    return bool(_owner_rows("select 1 from members where company_id = %s limit 1", company_id))
