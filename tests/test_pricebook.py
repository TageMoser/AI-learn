"""Prices from the company's own data: import, matching, customer prices, flags."""
import io

import pytest
from fastapi.testclient import TestClient

from app import main, pipeline, price_import, pricebook, service, store
from app.models import WorkOrderExtraction

SITE = store.SITES["S-001"]
CUSTOMER, PLANT = SITE.customer, SITE.plants[0]

# As a Swedish Excel saves CSV: Windows-1252, semicolons, decimal commas, a title row first.
PRICE_LIST = ("Prislista 2026;;;;\n"
              "Artikelnr;Benämning;Enhet;À-pris;Varugrupp\n"
              "10021;Termostatisk expansionsventil TE2;st;2 450,00;Reservdel\n"
              "10022;Torkfilter DML 083;st;640,00;Reservdel\n"
              "20001;Läcksökningsspray 400 ml;st;189,00;Förbrukning\n"
              "30449;Köldmedium R449A;kg;1 450,00;Köldmedium\n"
              "40001;Arbete kyltekniker;tim;895,00;Arbete\n"
              "40002;Utryckning servicebil;st;495,00;Resa\n"
              "50077;Kondensatpump Aspen Mini;st;1 890,00;Reservdel\n").encode("cp1252")

INVOICES = ("Fakturanr,Fakturadatum,Kund,Artikelnr,Beskrivning,Antal,Belopp\n"
            f"F1001,2026-03-02,{CUSTOMER},10021,TX-ventil,1,\"2200,00\"\n"
            f"F1040,2026-05-11,{CUSTOMER},10021,TX-ventil,1,\"2200,00\"\n"
            f"F1102,2026-08-20,{CUSTOMER},10021,TX-ventil,1,\"2200,00\"\n"
            "F1110,2026-08-22,Annan Kund AB,10021,TX-ventil,1,\"2450,00\"\n"
            "F1111,2026-08-22,Annan Kund AB,60001,Rörisolering Armaflex 22 mm,4,\"356,00\"\n"
            "F1112,2026-08-23,Annan Kund AB,10022,Torkfilter,1,\"0,00\"\n").encode("utf-8")


@pytest.fixture
def imported(tmp_path):
    (tmp_path / "prislista.csv").write_bytes(PRICE_LIST)
    (tmp_path / "fakturor.csv").write_bytes(INVOICES)
    book, report = price_import.build([tmp_path / "prislista.csv"], [tmp_path / "fakturor.csv"])
    pricebook.use(book)
    yield book, report
    pricebook.use(None)                       # back to the synthetic book


@pytest.mark.parametrize("text,value", [("1 450,00", 1450.0), ("2.450,50 kr", 2450.5), ("1,450.00", 1450.0),
                                        ("189", 189.0), ("189,5", 189.5), ("1.450.000", 1450000.0), ("", None)])
def test_numbers_as_exports_write_them(text, value):
    assert price_import.number(text) == value


def test_import_reads_swedish_exports_and_links_our_items(imported):
    book, report = imported
    assert report["files"][0]["columns"]["price"] == "À-pris"
    assert report["files"][1]["columns"]["customer"] == "Kund"
    # Linked by name to the codes the questions use, keeping the company's article number and price
    assert book.get("TXV").article_no == "10021"
    assert book.get("FILT").article_no == "10022"
    assert book.get("R449A").category == "refrigerant"
    assert book.get("10021") is book.get("TXV")
    # Billed but missing from the price list: learnt from the invoice, and reported
    assert "60001" in report["invoice_only_articles"]
    assert book.usual_price("60001")[0] == 89.0
    # Our items they don't sell (so a line for them gets flagged, not priced from our demo list)
    assert "KOMP" in report["not_linked"]


def test_customer_agreement_price_wins_over_list(imported):
    book, _ = imported
    price, src, note = book.usual_price("TXV", CUSTOMER)
    assert (price, src) == (2200.0, "customer") and "list price 2,450" in note
    assert book.usual_price("TXV", "Annan Kund AB")[:2] == (2450.0, "list")
    line = pipeline.mk_line("TXV", 1, "note", customer=CUSTOMER)
    assert line.unit_price_sek == 2200 and line.price_source == "customer" and line.article_no == "10021"


def test_one_odd_invoice_is_not_an_agreement():
    a = pricebook.Article("X", "Thing", "pcs", 100.0, past=[pricebook.PastPrice("2026-01-01", "K", 60.0)])
    assert pricebook.PriceBook([a], "t").usual_price("X", "K")[:2] == (100.0, "list")


def test_spoken_items_match_or_get_flagged(imported):
    fields = WorkOrderExtraction(job_type="exp_valve", work_done="x", labour_hours=2, materials=[
        {"code": "", "name": "bytte torkfiltret", "qty": 1},           # Swedish ending: still a sure match
        {"code": "", "name": "kondensatpumpen", "qty": 1},             # only in their price list
        {"code": "", "name": "Danfoss flödesvakt FQS", "qty": 1},      # nothing like it: flagged, not priced
        {"code": "KOMP", "qty": 1}])                                    # ours, but not in their book
    lines = {l.said_as or l.code: l for l in pipeline.lines_from(fields, PLANT.refrigerant, CUSTOMER)}
    assert lines["bytte torkfiltret"].code == "FILT" and not lines["bytte torkfiltret"].flag
    assert lines["kondensatpumpen"].code == "50077" and lines["kondensatpumpen"].unit_price_sek == 1890
    odd = lines["Danfoss flödesvakt FQS"]
    assert odd.flag == "unmatched" and odd.code == "" and odd.amount_sek == 0
    assert lines["KOMP"].flag == "no_price" and lines["KOMP"].amount_sek == 0


def test_two_equally_good_articles_are_not_a_sure_match():
    book = pricebook.PriceBook([pricebook.Article("10022", "Torkfilter DML 083", "pcs", 640.0),
                                pricebook.Article("10023", "Torkfilter DML 164", "pcs", 910.0)], "t")
    a, score, others = book.match("bytte torkfilter")
    assert score < pricebook.MAYBE and {a.code, *(o.code for o in others)} == {"10022", "10023"}
    pricebook.use(book)
    line = pipeline.line_for_said("bytte torkfilter", 1, "note")
    pricebook.use(None)
    assert line.flag == "unmatched" and {s["code"] for s in line.suggestions} == {"10022", "10023"}


def test_wrong_refrigerant_is_flagged():
    line = pipeline.mk_line("R404A", 2, "note", customer=CUSTOMER, refrigerant="R449A")
    assert line.flag == "wrong_refrigerant" and "R449A" in line.flag_note


def _job(materials):
    store.JOBS.clear()
    job = pipeline.create_job(technician_id="T-01", site_id=SITE.site_id, plant_id=PLANT.plant_id,
                              transcript="Bytte grejen, två timmar.", audio_seconds=0, use_llm=False)
    job.lines += pipeline.lines_from(WorkOrderExtraction(job_type="exp_valve", work_done="x", labour_hours=0,
                                                         materials=materials), PLANT.refrigerant, CUSTOMER)[2:]
    return store.save(pipeline.recalc(job))


def test_manager_must_resolve_unmatched_lines_before_approval():
    job = _job([{"code": "", "name": "Danfoss flödesvakt FQS", "qty": 1}])
    view = service.get_job(job.job_id)
    assert not view["can_approve"] and view["flags"][-1]["blocking"]
    with pytest.raises(service.ServiceError):
        service.approve(job.job_id)
    # Keeping it as it is is allowed while editing other lines...
    keep = [{"code": l.code, "qty": l.qty, "description": l.description} for l in job.lines]
    assert not service.edit_lines(job.job_id, keep)["can_approve"]
    # ...and picking an article (here at the manager's own price) clears it.
    fixed = [{"code": l.code, "qty": l.qty} for l in job.lines if l.code] + [{"code": "PRESS", "qty": 1, "unit_price_sek": 1850}]
    view = service.edit_lines(job.job_id, fixed)
    assert view["can_approve"]
    assert service.approve(job.job_id)["status"] == "approved"
    store.JOBS.clear()


def test_manager_price_far_off_the_usual_is_flagged():
    job = _job([])
    lines = [{"code": l.code, "qty": l.qty} for l in job.lines] + [{"code": "TXV", "qty": 1, "unit_price_sek": 3400}]
    view = service.edit_lines(job.job_id, lines)
    txv = next(l for l in view["lines"] if l["code"] == "TXV")
    assert txv["flag"] == "off_price" and txv["price_source"] == "manager" and view["can_approve"]
    store.JOBS.clear()


def test_import_over_the_api(monkeypatch, tmp_path):
    monkeypatch.setattr(pricebook, "BOOK_FILE", tmp_path / "price_book.json")
    c = TestClient(main.app)
    r = c.post("/api/prices/import", data={"dry_run": "true"},
               files=[("prices", ("prislista.csv", io.BytesIO(PRICE_LIST), "text/csv")),
                      ("invoices", ("fakturor.csv", io.BytesIO(INVOICES), "text/csv"))])
    assert r.status_code == 200, r.text
    assert r.json()["saved"] is False and r.json()["report"]["summary"]["articles"] >= 8
    assert pricebook.book().source == "synthetic"          # a dry run changes nothing
    assert c.post("/api/prices/import", files=[("prices", ("x.pdf", b"%PDF", "application/pdf"))]).status_code == 400
    hits = c.get("/api/prices", params={"q": "torkfilter"}).json()["matches"]
    assert hits[0]["code"] == "FILT" and hits[0]["unit_price_sek"] == 640
