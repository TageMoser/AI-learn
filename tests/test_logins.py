"""Personal logins (app/auth.py) against a fake Supabase Auth and a real Postgres.

Runs when TEST_DATABASE_URL is set, like tests/test_postgres.py.
"""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app import auth, db, main, store, tenant
from tests.fake_supabase_auth import FakeAuth
from tests.test_companies import NOTE, URL, pg  # noqa: F401  (the Postgres fixture)

pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture
def gotrue(pg, monkeypatch):  # noqa: F811
    fake = FakeAuth()
    monkeypatch.setattr(auth, "URL", fake.url)
    monkeypatch.setattr(auth, "_jwks", (0.0, {}))
    auth.forget_people()
    with __import__("psycopg").connect(URL, autocommit=True) as c:
        c.execute("delete from members")
    yield fake
    fake.close()


def _company(cid):
    from scripts import company
    return company.add(cid, cid.upper())


def _person(cid, email, role, fake):
    """A person who has already picked their own password."""
    p, pw = auth.add_person(cid, email, email.split("@")[0], role)
    db.set_must_change(p.user_id, False)
    auth.forget_people()
    fake.users[p.user_id]["password"] = "own-password-123"
    return p


def _signed_in(email, password="own-password-123") -> TestClient:
    c = TestClient(main.app)
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return c


def _job(c):
    s = store.SITES["S-001"]
    return c.post("/api/jobs", data={"technician_id": "T-01", "site_id": s.site_id,
                                     "plant_id": s.plants[0].plant_id, "text": NOTE})


def test_first_sign_in_with_a_one_time_password(gotrue):
    _company("ncg")
    p, pw = auth.add_person("ncg", "Anna@NCG.se", "Anna", "admin")
    with TestClient(main.app) as c:
        assert c.post("/api/auth/login", json={"email": "anna@ncg.se", "password": "wrong"}).status_code == 401
        me = c.post("/api/auth/login", json={"email": "anna@ncg.se", "password": pw}).json()
        assert me["company"] == "ncg" and me["must_change_password"]
        assert _job(c).json()["detail"] == "Choose your own password first."
        assert c.post("/api/auth/password", json={"password": "short"}).status_code == 400
        assert c.post("/api/auth/password", json={"password": "a-long-own-password"}).status_code == 200
        job = _job(c)
        assert job.status_code == 200, job.text
        assert c.get("/api/meta").json()["company"] == "ncg"
        assert c.get("/api/auth/me").json()["company_name"] == "NCG"
        assert c.get("/login", follow_redirects=False).headers["location"] == "/signin"
    assert gotrue.users[p.user_id]["password"] == "a-long-own-password"
    with tenant.use("ncg"):
        assert db._rows("select created_by::text from jobs")[0][0] == p.user_id


def test_roles(gotrue):
    _company("ncg")
    _person("ncg", "tech@ncg.se", "technician", gotrue)
    _person("ncg", "boss@ncg.se", "manager", gotrue)
    _person("ncg", "admin@ncg.se", "admin", gotrue)
    with _signed_in("tech@ncg.se") as tech, _signed_in("boss@ncg.se") as boss, _signed_in("admin@ncg.se") as adm:
        job = _job(tech).json()
        assert tech.get("/api/manager/jobs").status_code == 403
        assert tech.post(f"/api/jobs/{job['job_id']}/approve").status_code == 403
        assert tech.put(f"/api/jobs/{job['job_id']}/lines", json={"lines": []}).status_code == 403
        assert tech.get(f"/api/jobs/{job['job_id']}").status_code == 200           # their own job, yes
        assert [j["job_id"] for j in boss.get("/api/manager/jobs").json()] == [job["job_id"]]
        assert boss.post(f"/api/jobs/{job['job_id']}/approve").json()["status"] == "approved"
        assert boss.get("/api/people").status_code == 403
        added = adm.post("/api/people", json={"email": "new@ncg.se", "name": "New", "role": "technician"}).json()
        assert added["one_time_password"] and added["company"] == "ncg"
        assert adm.post("/api/people", json={"email": "new@ncg.se"}).status_code == 409
        assert {p["email"] for p in adm.get("/api/people").json()} == {"tech@ncg.se", "boss@ncg.se", "admin@ncg.se", "new@ncg.se"}
        assert adm.put(f"/api/people/{added['user_id']}", json={"role": "manager"}).json()["role"] == "manager"
        assert adm.delete(f"/api/people/{added['user_id']}").status_code == 200
        assert added["user_id"] not in gotrue.users
        me = adm.get("/api/auth/me").json()
        assert adm.delete(f"/api/people/{db.member_by_email('admin@ncg.se')['user_id']}").status_code == 400
        assert me["role"] == "admin"


def test_one_company_cant_touch_another_companys_people_or_jobs(gotrue):
    _company("ncg"); _company("other")
    tech = _person("ncg", "tech@ncg.se", "technician", gotrue)
    _person("other", "admin@other.se", "admin", gotrue)
    with _signed_in("tech@ncg.se") as ncg, _signed_in("admin@other.se") as other:
        job = _job(ncg).json()
        assert other.get(f"/api/jobs/{job['job_id']}").status_code == 404
        assert other.get("/api/manager/jobs").json() == []
        assert [p["email"] for p in other.get("/api/people").json()] == ["admin@other.se"]
        assert other.delete(f"/api/people/{tech.user_id}").status_code == 404
        assert other.post(f"/api/people/{tech.user_id}/reset-password").status_code == 404
        assert other.put(f"/api/people/{tech.user_id}", json={"role": "admin"}).status_code == 404


def test_the_shared_key_stops_once_a_company_has_logins(gotrue):
    key = _company("ncg")
    assert tenant.company_for_key(key, "") == "ncg"
    _person("ncg", "tech@ncg.se", "technician", gotrue)
    tenant.forget_keys()
    assert tenant.company_for_key(key, "") is None
    with TestClient(main.app) as c:
        c.headers["x-demo-key"] = key
        assert c.get("/api/meta").json()["company"] == "demo"
        assert _job(c).status_code == 403


def test_an_expired_token_is_renewed_and_a_dead_session_ends(gotrue):
    _company("ncg")
    _person("ncg", "tech@ncg.se", "technician", gotrue)
    with _signed_in("tech@ncg.se") as c:
        old = c.cookies.get("sb_refresh")
        gotrue.ttl = -100
        c.cookies.set("sb_access", gotrue.tokens(next(iter(gotrue.users)))["access_token"])   # an hour later
        gotrue.ttl = 3600
        assert c.get("/api/meta").json()["company"] == "ncg"           # renewed with the refresh token
        assert c.cookies.get("sb_refresh") != old
        assert _job(c).status_code == 200
        gotrue.refresh.clear(); gotrue.ttl = -100
        c.cookies.set("sb_access", gotrue.tokens(next(iter(gotrue.users)))["access_token"])
        gotrue.refresh.clear()
        r = c.get("/api/meta")
        assert r.json()["company"] == "demo"                           # refresh refused: signed out
        assert any(h.startswith('sb_access=""') and "Max-Age=0" in h for h in r.headers.get_list("set-cookie"))


def test_a_forged_token_is_refused(gotrue):
    _company("ncg")
    p = _person("ncg", "tech@ncg.se", "technician", gotrue)
    other_key = ec.generate_private_key(ec.SECP256R1())
    now = int(time.time())
    forged = jwt.encode({"sub": p.user_id, "aud": "authenticated", "exp": now + 3600}, other_key,
                        algorithm="ES256", headers={"kid": gotrue.kid})
    none_alg = jwt.encode({"sub": p.user_id, "aud": "authenticated", "exp": now + 3600}, None, algorithm="none")
    for tok in (forged, none_alg, "garbage"):
        with TestClient(main.app) as c:
            c.cookies.set("sb_access", tok)
            assert c.get("/api/meta").json()["company"] == "demo"
            assert _job(c).status_code in (200, 403)                    # the demo, never NCG
            assert c.get("/api/auth/me").json()["signed_in"] is False


def test_a_login_without_a_company_is_refused(gotrue):
    gotrue.users["0b7e0a3c-0000-4000-8000-000000000001"] = {"email": "stray@x.se", "password": "pw-123456789"}
    with TestClient(main.app) as c:
        r = c.post("/api/auth/login", json={"email": "stray@x.se", "password": "pw-123456789"})
        assert r.status_code == 403 and not c.cookies.get("sb_access")
