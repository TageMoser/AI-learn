"""The app must keep working on a database that has not run the newest migration.

The deployment once had 001 and 002 but not 003_members.sql, and every new job
failed with a 500 because jobs.created_by did not exist yet. Here the database
is put back in that state and an engineer's whole job goes through.
"""
import psycopg
import pytest
from fastapi.testclient import TestClient

from app import config, db, main, store
from tests.test_companies import URL, pg  # noqa: F401  (the Postgres fixture)

needs_pg = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
NOTE = "Replaced the compressor. Fitted a new filter drier. 8 hours of work in total."


@pytest.fixture
def before_003(pg, monkeypatch):  # noqa: F811
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("drop table if exists members cascade")
        c.execute("alter table jobs drop column if exists created_by")
        c.execute("delete from schema_migrations where name = '003_members.sql'")
    monkeypatch.setattr(db, "_members", (0.0, False))
    monkeypatch.setattr(config, "DEMO_KEY", "k")
    yield
    from scripts import migrate
    migrate.main()                                     # put 003 back for the other tests
    db._members = (0.0, False)


@needs_pg
def test_a_job_goes_through_on_a_database_without_logins(before_003):
    assert not db.has_members_table()
    site = next(iter(store.SITES.values())); plant = site.plants[0]
    with TestClient(main.app, headers={"x-demo-key": "k"}) as c:
        assert c.get("/api/auth/me").json()["logins"] is False
        r = c.post("/api/jobs", data={"technician_id": "T-01", "site_id": site.site_id, "plant_id": plant.plant_id, "text": NOTE})
        assert r.status_code == 200, r.text
        job = r.json()
        assert {l["code"]: l["qty"] for l in job["lines"]}["ARB"] == 8
        for q in job["questions"]:
            assert c.post(f"/api/jobs/{job['job_id']}/questions/{q['question_id']}/answer", json={"yes": False}).status_code == 200
        r = c.post(f"/api/jobs/{job['job_id']}/approve")
        assert r.status_code == 200, r.text
        assert c.get(f"/api/jobs/{job['job_id']}").json()["status"] == "approved"


def test_an_unexpected_error_reads_as_a_sentence(monkeypatch):
    from app import service
    def boom(*a, **k):
        raise RuntimeError("a bug")
    monkeypatch.setattr(service, "meta", boom)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        r = c.get("/api/meta")
    assert r.status_code == 500 and "try again" in r.json()["detail"]


def test_the_hours_said_are_billed_even_when_the_model_misses_them():
    from app.providers import parse_reply
    assert parse_reply('{"labour_hours": 0, "materials": []}', NOTE)["labour_hours"] == 8
    assert parse_reply('{"labour_hours": 0}', "Why would I use leak spray?")["labour_hours"] == 0
