"""An imported price list is this company's, and is kept in the database (no file on a serverless host)."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main, pricebook, tenant
from tests.test_companies import URL, pg  # noqa: F401  (the Postgres fixture)

pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
SAMPLES = Path(__file__).resolve().parent.parent / "data" / "samples"


def test_import_is_per_company_and_survives_a_restart(pg, monkeypatch):  # noqa: F811
    from scripts import company
    key = company.add("ncg", "NCG")
    monkeypatch.setattr(pricebook, "BOOK_FILE", Path("/nonexistent/price_book.json"))   # never a file
    pricebook._BOOKS.clear(); pricebook._PINNED.clear()
    with TestClient(main.app) as c:
        files = {"prices": ("prislista_exempel.csv", (SAMPLES / "prislista_exempel.csv").read_bytes())}
        r = c.post(f"/api/prices/import?key={key}", files=files)
        assert r.status_code == 200 and r.json()["saved"], r.text
        assert c.get(f"/api/prices?key={key}").json()["summary"]["source"] == "imported"
    pricebook._BOOKS.clear()                                  # another instance, or a cold start
    with tenant.use("ncg"):
        assert pricebook.book().source == "imported" and pricebook.book().get("10022").name == "Torkfilter DML 083"
    with tenant.use(tenant.DEMO):
        assert pricebook.book().source == "synthetic"         # the demo's list is untouched
