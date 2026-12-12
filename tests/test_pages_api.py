"""The endpoints behind the engineer's unit picker and the manager's billing
export, and that every screen is served."""
import csv
import io

import pytest
from fastapi.testclient import TestClient

from app import config, main, store

NOTE = "Replaced the fan motor on the condenser, 2 hours."


@pytest.fixture
def client(monkeypatch, tmp_path):
    for k, v in dict(MOCK=True, AI_API_KEY="", DEMO_KEY="").items():
        monkeypatch.setattr(config, k, v)
    monkeypatch.setattr(store, "SHARED", False)
    monkeypatch.setattr(store, "RUNTIME", tmp_path)
    monkeypatch.setattr(store, "_file", tmp_path / "jobs.json")
    store.JOBS.clear()
    with TestClient(main.app) as c:
        yield c
    store.JOBS.clear()


def job(c, tech="T-01", plant="S-001-P1"):
    r = c.post("/api/jobs", data={"technician_id": tech, "site_id": store.PLANTS[plant].site_id, "plant_id": plant, "text": NOTE})
    assert r.status_code == 200, r.text
    return r.json()


def test_recent_units_newest_first_and_includes_new_jobs(client):
    before = client.get("/api/technicians/T-01/recent").json()
    assert before and all(u["plant_id"] in store.PLANTS for u in before)
    assert [u["last"] for u in before] == sorted((u["last"] for u in before), reverse=True)
    plant = next(p for p in store.PLANTS if p not in {u["plant_id"] for u in before})
    job(client, plant=plant)
    after = client.get("/api/technicians/T-01/recent").json()
    assert after[0]["plant_id"] == plant and len(after) <= 8


def test_recent_units_unknown_engineer(client):
    assert client.get("/api/technicians/nobody/recent").status_code == 404


def test_export_only_approved_and_marks_exported(client):
    j = job(client)
    assert client.post("/api/billing/export", json={"job_ids": [j["job_id"]]}).status_code == 400
    assert client.post("/api/billing/export", json={"job_ids": []}).status_code == 400
    client.post(f"/api/jobs/{j['job_id']}/approve")
    r = client.post("/api/billing/export", json={"job_ids": [j["job_id"], j["job_id"]]}).json()
    rows = list(csv.DictReader(io.StringIO(r["csv"])))
    assert len(rows) == len(j["lines"]) and {x["invoice"] for x in rows} == {j["job_id"]}
    assert abs(sum(float(x["amount_sek"]) for x in rows) - j["total_sek"]) < 0.01
    assert r["jobs"][0]["exported_at"]
    listed = next(x for x in client.get("/api/manager/jobs").json() if x["job_id"] == j["job_id"])
    assert listed["exported_at"]


def test_every_screen_is_served(client):
    for path in ["/", "/manager", "/catchrate", "/signin", "/my", "/sites", "/billing", "/settings"]:
        r = client.get(path)
        assert r.status_code == 200 and "<html" in r.text, path
    assert client.get("/nope").status_code == 404
