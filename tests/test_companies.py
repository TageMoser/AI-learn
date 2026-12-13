"""Each company sees only its own data (app/tenant.py).

The first half runs on the local-file backend with COMPANY_KEYS. The second
half runs against a real Postgres when TEST_DATABASE_URL is set, and checks
that row level security holds even for a query that forgets to filter.
"""
import os

import pytest
from fastapi.testclient import TestClient

from app import config, db, filestore, main, matching, service, store, tenant

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 2000
NOTE = "Replaced the fan motor on the condenser, 2 hours."
KEYS = {"ncg": "ncg-key-123", "other": "other-key-456"}


@pytest.fixture
def companies(monkeypatch, tmp_path):
    for k, v in dict(MOCK=True, AI_API_KEY="", DEMO_KEY="demo-key", NO_PHOTO_SITES=set(), KEEP_PHOTOS=True).items():
        monkeypatch.setattr(config, k, v)
    monkeypatch.setenv("COMPANY_KEYS", ",".join(f"{c}={k}" for c, k in KEYS.items()))
    monkeypatch.setattr(store, "SHARED", False)
    monkeypatch.setattr(store, "PG", False)
    monkeypatch.setattr(store, "RUNTIME", tmp_path)
    monkeypatch.setattr(service, "_spent", {})
    store.JOBS.clear_all(); store.SITE_SETTINGS.clear_all()
    yield tmp_path
    store.JOBS.clear_all(); store.SITE_SETTINGS.clear_all()


def client(company: str) -> TestClient:
    c = TestClient(main.app)
    c.headers["x-demo-key"] = KEYS.get(company, "demo-key")
    return c


def _new_job(c):
    s = store.SITES["S-001"]
    r = c.post("/api/jobs", data={"technician_id": "T-01", "site_id": s.site_id,
                                  "plant_id": s.plants[0].plant_id, "text": NOTE})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_company_sees_only_its_own_jobs(companies):
    with client("ncg") as ncg, client("other") as other, client("demo") as demo:
        assert ncg.get("/api/meta").json()["company"] == "ncg"
        assert ncg.get("/api/manager/jobs").json() == []              # a new company starts empty, no demo jobs
        job = _new_job(ncg)
        assert [j["transcript"] for j in ncg.get("/api/manager/jobs").json()] == [NOTE]
        assert other.get("/api/manager/jobs").json() == []
        assert NOTE not in [j["transcript"] for j in demo.get("/api/manager/jobs").json()]
        # job numbers are per company, so NCG's first job may share a number with a demo job
        assert ncg.get(f"/api/jobs/{job['job_id']}").json()["transcript"] == NOTE
        # not by guessing the id either: reading, answering, editing, approving
        assert other.get(f"/api/jobs/{job['job_id']}").status_code == 404
        assert other.post(f"/api/jobs/{job['job_id']}/approve").status_code == 404
        assert other.put(f"/api/jobs/{job['job_id']}/lines", json={"lines": []}).status_code == 404
        assert ncg.get(f"/api/jobs/{job['job_id']}").status_code == 200


def test_no_key_never_shows_a_company(companies):
    with client("ncg") as ncg:
        job = _new_job(ncg)
    with TestClient(main.app) as anon:
        assert anon.get("/api/meta").json()["company"] == "demo"
        assert NOTE not in [j["transcript"] for j in anon.get("/api/manager/jobs").json()]
        assert anon.post("/api/demo/reset").status_code == 403                    # and the demo is read-only
        anon.headers["x-demo-key"] = "made-up"
        assert NOTE not in [j["transcript"] for j in anon.get("/api/manager/jobs").json()]
        assert anon.post("/api/demo/reset").status_code == 403


def test_the_key_in_the_link_picks_the_company_and_is_remembered(companies):
    with TestClient(main.app) as c:
        c.get("/manager?key=" + KEYS["ncg"])
        assert c.get("/api/meta").json()["company"] == "ncg"
        _new_job(c)                                                   # the cookie allows changes
        c.get("/?key=" + KEYS["other"])                                # the link wins over an old cookie
        assert c.get("/api/meta").json()["company"] == "other"


def test_photos_and_site_settings_are_per_company(companies):
    with client("ncg") as ncg, client("other") as other:
        job = _new_job(ncg)
        r = ncg.post(f"/api/jobs/{job['job_id']}/photos", files={"image": ("p.jpg", JPEG, "image/jpeg")})
        pid = r.json()["photo"]["photo_id"]
        assert ncg.get(f"/api/photos/{pid}").status_code == 200
        assert other.get(f"/api/photos/{pid}").status_code == 404
        assert (companies / "companies" / "ncg" / "photos" / pid).exists()
        ncg.put("/api/sites/S-001/photo-policy", json={"allowed": False, "note": "no cameras"})
        assert ncg.get("/api/sites/S-001/memory").json()["photos_allowed"] is False
        assert other.get("/api/sites/S-001/memory").json()["photos_allowed"] is True


def test_reset_is_for_the_demo_only(companies):
    with client("ncg") as ncg, client("demo") as demo:
        job = _new_job(ncg)
        assert ncg.post("/api/demo/reset").status_code == 403
        assert demo.post("/api/demo/reset").status_code == 200
        assert ncg.get(f"/api/jobs/{job['job_id']}").json()["transcript"] == NOTE    # demo reset left NCG alone


def test_jobs_survive_a_restart_per_company(companies):
    with client("ncg") as ncg:
        job = _new_job(ncg)
    store.JOBS.clear_all()                                             # a new process
    with client("ncg") as ncg:
        assert ncg.get(f"/api/jobs/{job['job_id']}").status_code == 200


def test_learning_and_ai_budget_are_per_company(companies, monkeypatch):
    monkeypatch.setattr(matching, "ANSWERS", store.PerCompany(matching._seed))
    with tenant.use("ncg"):
        matching.record_answer("leak", "LSPR", False)
        ncg = matching.ANSWERS[("leak", "LSPR")]
        service._charge(5.0)
    with tenant.use("other"):
        assert matching.ANSWERS.get(("leak", "LSPR"), [0, 0])[0] == ncg[0] - 1
        assert service.spent_today() == 0
    with tenant.use("ncg"):
        assert service.spent_today() == 5.0


def test_bad_company_ids_are_refused():
    for bad in ("", "../x", "NCG", "a", "x" * 41, "a b"):
        with pytest.raises(ValueError):
            with tenant.use(bad):
                pass


# ------------------------------------------------------------------ Postgres
URL = os.getenv("TEST_DATABASE_URL")
needs_pg = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture
def pg(monkeypatch):
    import psycopg
    from scripts import migrate
    from tests.test_postgres import FakeStorage
    monkeypatch.setenv("DATABASE_URL", URL)
    migrate.main()
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("truncate jobs, site_settings, photos, ai_spend")
        c.execute("delete from members")
        c.execute("delete from companies where company_id <> 'demo'")
    fake = FakeStorage()
    monkeypatch.setattr(db, "URL", URL)
    monkeypatch.setattr(db, "ENABLED", True)
    monkeypatch.setattr(db, "_has", (0.0, False))
    monkeypatch.setattr(store, "PG", True)
    monkeypatch.setattr(store, "SHARED", False)
    monkeypatch.setattr(filestore, "URL", fake.url)
    monkeypatch.setattr(filestore, "KEY", "sb_secret_test")
    monkeypatch.setattr(filestore, "ENABLED", True)
    monkeypatch.delenv("COMPANY_KEYS", raising=False)
    for k, v in dict(MOCK=True, AI_API_KEY="", DEMO_KEY="", NO_PHOTO_SITES=set(), KEEP_PHOTOS=True).items():
        monkeypatch.setattr(config, k, v)
    tenant.forget_keys()
    store.JOBS.clear_all(); store.SITE_SETTINGS.clear_all()
    yield fake
    fake.srv.shutdown()
    tenant.forget_keys()
    store.JOBS.clear_all(); store.SITE_SETTINGS.clear_all()


@needs_pg
def test_keys_from_the_companies_table(pg):
    from scripts import company
    key = company.add("ncg", "NCG Kyl AB")
    with TestClient(main.app) as anon:
        assert anon.post("/api/demo/reset").status_code == 403         # a company exists: no key, no changes
    with TestClient(main.app) as c:
        c.headers["x-demo-key"] = key
        assert c.get("/api/meta").json()["company"] == "ncg"
        job = _new_job(c)
        r = c.post(f"/api/jobs/{job['job_id']}/photos", files={"image": ("p.jpg", JPEG, "image/jpeg")})
        assert r.status_code == 200, r.text
        assert any(k.startswith(f"job-photos/ncg/{job['job_id']}/") for k in pg.objects)
    with tenant.use("demo"):
        assert NOTE not in [j["transcript"] for j in db.all_jobs()]
    # the key itself is not in the database
    import psycopg
    with psycopg.connect(URL) as conn:
        assert key not in str(conn.execute("select * from companies").fetchall())


@needs_pg
def test_row_level_security_holds_without_a_filter(pg):
    """Even a query with no `where company_id` sees only the current company."""
    from scripts import company
    company.add("ncg", "NCG"); company.add("other", "Other")
    with tenant.use("ncg"):
        ncg_job = service.create_job("T-01", "S-001", store.SITES["S-001"].plants[0].plant_id, NOTE)
        store.save_site_settings("S-001", {"photos_allowed": False})
        service._charge(2.0)
    with tenant.use("other"):
        assert db._rows("select job_id from jobs") == []
        assert db._rows("select * from site_settings") == []
        assert db._rows("select * from ai_spend") == []
        import psycopg
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db._rows("select * from companies")                            # keys are not readable at all
        # writing a row for another company is refused by the database
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db._rows("insert into site_settings (company_id, site_id, data) values ('ncg', 'S-002', '{}')")
        assert db._rows("update jobs set status = 'x'") == []                # touches nothing
        db._rows("delete from jobs")                                       # deletes nothing of NCG's
        # a job with the same number in two companies is fine
        db.save_job({**ncg_job, "status": "draft"})
    with tenant.use("ncg"):
        assert [r[0] for r in db._rows("select job_id from jobs")] == [ncg_job["job_id"]]
        assert db.get_job(ncg_job["job_id"])["status"] == ncg_job["status"]
        assert service.spent_today() == 2.0


@needs_pg
def test_erasing_a_company_removes_its_data_only(pg):
    from scripts import company
    key = company.add("ncg", "NCG")
    company.add("other", "Other")
    for cid in ("ncg", "other"):
        with tenant.use(cid):
            job = service.create_job("T-01", "S-001", store.SITES["S-001"].plants[0].plant_id, NOTE)
            store.save_photo(f"{job['job_id']}-P1", JPEG, "image/jpeg", job["job_id"])
    paths = db.delete_company_rows("ncg")
    filestore.delete(paths)
    with tenant.use("ncg"):
        assert db.all_jobs() == []
    with tenant.use("other"):
        assert len(db.all_jobs()) == 1
    assert all(k.startswith("job-photos/other/") for k in pg.objects) and pg.objects
    tenant.forget_keys()
    assert tenant.company_for_key(key, "") is None                          # its key no longer works
