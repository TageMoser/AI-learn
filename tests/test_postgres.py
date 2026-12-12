"""Postgres + Supabase Storage backend (app/db.py, app/filestore.py).

Runs against a real Postgres when TEST_DATABASE_URL is set (it is wiped), e.g.
    TEST_DATABASE_URL=postgresql://postgres:pw@localhost/wo_test pytest tests/test_postgres.py
Supabase Storage is replaced by a small local HTTP server speaking the same API.
"""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from app import config, db, filestore, main, service, store

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 2000
NOTE = "Replaced the fan motor on the condenser, 2 hours."


class FakeStorage:
    """POST/GET /storage/v1/object/<bucket>/<path>, DELETE /storage/v1/object/<bucket> {prefixes}."""
    def __init__(self):
        self.objects, self.keys = {}, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def _path(self):
                return self.path.split("/storage/v1/object/", 1)[1]

            def do_POST(self):
                outer.keys.append(self.headers.get("apikey"))
                n = int(self.headers["Content-Length"])
                outer.objects[self._path()] = (self.rfile.read(n), self.headers["Content-Type"])
                self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

            def do_GET(self):
                got = outer.objects.get(self._path())
                if got is None:
                    self.send_response(400); self.end_headers(); self.wfile.write(b'{"error":"not_found"}'); return
                self.send_response(200); self.send_header("Content-Type", got[1]); self.end_headers(); self.wfile.write(got[0])

            def do_DELETE(self):
                bucket = self._path()
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                for p in body["prefixes"]:
                    outer.objects.pop(f"{bucket}/{p}", None)
                self.send_response(200); self.end_headers(); self.wfile.write(b"[]")

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}"


@pytest.fixture
def pg(monkeypatch):
    import psycopg
    from scripts import migrate
    monkeypatch.setenv("DATABASE_URL", URL)
    migrate.main()
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("truncate jobs, site_settings, photos, ai_spend")
    fake = FakeStorage()
    monkeypatch.setattr(db, "URL", URL)
    monkeypatch.setattr(store, "PG", True)
    monkeypatch.setattr(store, "SHARED", False)
    monkeypatch.setattr(filestore, "URL", fake.url)
    monkeypatch.setattr(filestore, "KEY", "sb_secret_test")
    monkeypatch.setattr(filestore, "ENABLED", True)
    for k, v in dict(MOCK=True, AI_API_KEY="", DEMO_KEY="", NO_PHOTO_SITES=set(), KEEP_PHOTOS=True).items():
        monkeypatch.setattr(config, k, v)
    store.JOBS.clear(); store.SITE_SETTINGS.clear()
    yield fake
    fake.srv.shutdown()
    store.JOBS.clear(); store.SITE_SETTINGS.clear()


def other_instance():
    store.JOBS.clear(); store.SITE_SETTINGS.clear()


def test_phone_and_laptop_share_jobs(pg):
    service.seed_demo_jobs()
    n = store.DEMO_NOTES[0]
    job = service.create_job(n["technician_id"], n["site_id"], n["plant_id"], n["note"])
    assert job["job_id"].startswith("N-2")
    other_instance()
    assert any(j["job_id"] == job["job_id"] for j in service.manager_jobs())
    other_instance()
    assert service.approve(job["job_id"])["status"] == "approved"
    other_instance()
    assert service.get_job(job["job_id"])["status"] == "approved"


def test_job_numbers_unique_across_instances(pg):
    ids = set()
    for _ in range(5):
        other_instance()
        ids.add(store.next_job_id())
    assert len(ids) == 5


def test_site_settings_survive_a_new_instance(pg):
    store.save_site_settings("S-001", {"photos_allowed": False, "note": "no cameras"})
    other_instance()
    assert store.site_settings("S-001")["note"] == "no cameras"


def test_photo_goes_to_storage_not_the_database(pg):
    site = store.SITES["S-001"]
    with TestClient(main.app) as c:
        job = c.post("/api/jobs", data={"technician_id": "T-01", "site_id": site.site_id,
                                        "plant_id": site.plants[0].plant_id, "text": NOTE}).json()
        r = c.post(f"/api/jobs/{job['job_id']}/photos", files={"image": ("p.jpg", JPEG, "image/jpeg")})
        assert r.status_code == 200, r.text
        pid = r.json()["photo"]["photo_id"]
        assert r.json()["photo"]["image_kept"]
        assert any(k.startswith(f"job-photos/demo/{job['job_id']}/") for k in pg.objects)
        assert pg.keys == ["sb_secret_test"]
        other_instance()
        got = c.get(f"/api/photos/{pid}")
        assert got.status_code == 200 and got.content == JPEG
        c.delete(f"/api/jobs/{job['job_id']}/photos/{pid}")
        assert not pg.objects and db.get_photo(pid) is None


def test_ai_budget_is_shared_by_all_instances(pg):
    service._charge(3.0)
    service._spent.clear()                       # a fresh instance has no memory of it
    service._charge(1.5)
    assert service.spent_today() == pytest.approx(4.5)


def test_reset_empties_everything(pg):
    site = store.SITES["S-001"]
    with TestClient(main.app) as c:
        job = c.post("/api/jobs", data={"technician_id": "T-01", "site_id": site.site_id,
                                        "plant_id": site.plants[0].plant_id, "text": NOTE}).json()
        c.post(f"/api/jobs/{job['job_id']}/photos", files={"image": ("p.jpg", JPEG, "image/jpeg")})
        assert c.get("/healthz").json()["storage"] == "postgres"
    store.reset()
    assert db.all_jobs() == [] and not pg.objects
