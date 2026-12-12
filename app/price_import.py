"""Builds the price book from the company's own exports.

Two kinds of file, Excel (.xlsx) or CSV, in Swedish or English:

- **Price list**: one row per article. Needs an article number or a name, and
  a price. Unit, category and our internal code are used when present.
- **Past invoice lines**: one row per invoiced line. Needs an article number or
  a description, a unit price (or an amount and a quantity), a customer and a
  date. Invoice number is used when present.

Column names are recognised from the usual Swedish and English headers
(Artikelnr, Benämning, Enhet, À-pris, Kund, Fakturadatum, Antal, Belopp...),
so an export from Visma, Fortnox, Monitor, Pyramid, Business Central or an
FSM system usually works without editing. Anything the import can't use is
listed in the report, not dropped silently.
"""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from statistics import median

from . import pricebook
from .catalog import PRICE_ITEMS
from .pricebook import Article, PastPrice, PriceBook, norm

# Our field -> header names seen in exports (compared after norm()).
COLUMNS: dict[str, list[str]] = {
    "article_no": ["artikelnr", "artikelnummer", "art nr", "artnr", "art nr", "artikel nr", "artikelkod", "artikel id",
                   "article no", "article number", "article", "item no", "item number", "item", "part no",
                   "part number", "sku", "product code", "produktkod", "kod", "code"],
    "name": ["benämning", "beskrivning", "artikelbenämning", "artikelnamn", "text", "radtext", "fakturatext",
             "description", "name", "item name", "product", "produkt", "artikelbeskrivning"],
    "unit": ["enhet", "enh", "me", "måttenhet", "unit", "uom", "unit of measure"],
    "price": ["à pris", "a pris", "àpris", "apris", "pris", "styckpris", "försäljningspris", "listpris", "utpris",
              "pris exkl moms", "pris ex moms", "unit price", "price", "list price", "sales price", "unit price sek",
              "unit_price_sek"],
    "category": ["kategori", "varugrupp", "artikelgrupp", "produktgrupp", "grupp", "typ", "category", "group",
                 "item group", "product group", "type"],
    "internal_code": ["intern kod", "vår kod", "internal code", "app code", "kod i appen"],
    "customer": ["kund", "kundnamn", "kundnr", "kundnummer", "customer", "customer name", "customer no", "client"],
    "date": ["datum", "fakturadatum", "date", "invoice date", "bokföringsdatum", "orderdatum"],
    "invoice": ["fakturanr", "fakturanummer", "faktura", "invoice", "invoice no", "invoice number", "ordernr",
                "order no", "arbetsorder", "work order"],
    "qty": ["antal", "kvantitet", "levererat", "qty", "quantity", "amount qty"],
    "amount": ["belopp", "summa", "radbelopp", "totalt", "netto", "amount", "total", "line amount", "line total",
               "belopp exkl moms"],
}
_HEADER = {norm(h): f for f, hs in COLUMNS.items() for h in hs}

CATEGORIES = {"labour": ["arbete", "arbetstid", "labour", "labor", "tid"], "travel": ["resa", "restid", "travel", "utryckning"],
              "refrigerant": ["köldmedium", "köldmedia", "refrigerant", "gas"],
              "part": ["reservdel", "reservdelar", "komponent", "part", "parts", "spare part"],
              "fee": ["avgift", "fee", "tillägg", "miljöavgift"], "depot": ["depå", "depot"],
              "material": ["material", "förbrukning", "förbrukningsmaterial", "consumable", "consumables"]}


# ---- reading files
def read_table(path: str | Path) -> list[dict[str, str]]:
    """Rows as {header: text} from .xlsx or .csv (comma, semicolon or tab;
    UTF-8 or Windows-1252, as Swedish Excel saves it)."""
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(p, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        rows = [[("" if c is None else c) for c in r] for r in ws.iter_rows(values_only=True)]
        wb.close()
        rows = [r for r in rows if any(str(c).strip() for c in r)]
        head = _find_header(rows)
        keys = [str(c).strip() for c in rows[head]]
        return [{k: _cell(v) for k, v in zip(keys, r) if k} for r in rows[head + 1:]]
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    head = _find_header(rows)
    keys = [c.strip() for c in rows[head]]
    return [{k: v.strip() for k, v in zip(keys, r) if k} for r in rows[head + 1:]]


def _cell(v) -> str:
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _find_header(rows: list[list]) -> int:
    """Exports often start with a title or a date line: the header is the
    first row with at least two names we recognise."""
    for i, r in enumerate(rows[:15]):
        if sum(norm(str(c)) in _HEADER for c in r) >= 2:
            return i
    return 0


def map_columns(headers: list[str]) -> tuple[dict[str, str], list[str]]:
    """{our field: their header}, and the headers we did not use."""
    found, unused = {}, []
    for h in headers:
        f = _HEADER.get(norm(h))
        if f and f not in found:
            found[f] = h
        else:
            unused.append(h)
    return found, unused


def number(text: str) -> float | None:
    """'1 450,00 kr', '1.450,00', '1,450.00', '1450' -> 1450.0"""
    t = re.sub(r"[^\d,.\-]", "", str(text).replace(" ", "").replace(" ", ""))
    if not t or t in "-.,":
        return None
    if "," in t and "." in t:                    # the last one is the decimal mark
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif t.count(",") > 1:                       # 1,450,000
        t = t.replace(",", "")
    elif "," in t:                               # Swedish decimal comma: 189,50
        t = t.replace(",", ".")
    elif t.count(".") > 1:                       # 1.450.000
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


def iso_date(text: str) -> str:
    t = str(text).strip()[:19]
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y%m%d", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(t if "%H" in fmt else t[:10], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _category(text: str, name: str) -> str:
    t = norm(text)
    for cat, words in CATEGORIES.items():
        if t in words:
            return cat
    n = norm(name)
    if re.search(r"\br\s?\d{3}", n) or "köldmedi" in n:
        return "refrigerant"
    return "material"


_UNITS = {"st": "pcs", "styck": "pcs", "pcs": "pcs", "pc": "pcs", "ea": "pcs", "tim": "h", "timme": "h",
          "timmar": "h", "h": "h", "hour": "h", "hours": "h", "kg": "kg", "l": "l", "liter": "l", "litre": "l",
          "m": "m", "meter": "m"}


# ---- building the book
def build(price_list: list[Path] = (), invoices: list[Path] = (), today: str | None = None) -> tuple[PriceBook, dict]:
    report: dict = {"files": [], "skipped": [], "price_conflicts": [], "linked": {}, "not_linked": [],
                    "invoice_only_articles": []}
    arts: dict[str, Article] = {}            # by the company's article number (or name when there is none)

    def key_for(no: str, name: str) -> str:
        return no or f"name:{norm(name)}"

    for path in price_list:
        rows = read_table(path)
        cols, unused = map_columns(list(rows[0].keys()) if rows else [])
        report["files"].append({"file": Path(path).name, "kind": "price list", "rows": len(rows),
                                "columns": cols, "unused_columns": unused})
        if "price" not in cols or not ({"article_no", "name"} & cols.keys()):
            report["skipped"].append({"file": Path(path).name, "reason": "needs a price column and an article number or name"})
            continue
        for i, r in enumerate(rows, start=2):
            no, name = r.get(cols.get("article_no", ""), "").strip(), r.get(cols.get("name", ""), "").strip()
            price = number(r.get(cols["price"], ""))
            if not (no or name):
                report["skipped"].append({"file": Path(path).name, "row": i, "reason": "no article number or name"})
                continue
            k = key_for(no, name)
            if k in arts and price is not None and arts[k].list_price not in (None, price):
                report["price_conflicts"].append({"article": no or name, "prices": [arts[k].list_price, price],
                                                  "reason": "listed twice with different prices; kept the first"})
                continue
            arts[k] = Article(code=no or name, name=name or no, article_no=no, list_price=price,
                              unit=_UNITS.get(norm(r.get(cols.get("unit", ""), "")), "pcs"),
                              category=_category(r.get(cols.get("category", ""), ""), name),
                              aliases=[r[cols["internal_code"]]] if r.get(cols.get("internal_code", "")) else [])

    for path in invoices:
        rows = read_table(path)
        cols, unused = map_columns(list(rows[0].keys()) if rows else [])
        report["files"].append({"file": Path(path).name, "kind": "invoice lines", "rows": len(rows),
                                "columns": cols, "unused_columns": unused})
        if not ({"article_no", "name"} & cols.keys()) or not ({"price"} & cols.keys() or {"amount", "qty"} <= cols.keys()):
            report["skipped"].append({"file": Path(path).name,
                                      "reason": "needs an article number or description, and a unit price (or amount and quantity)"})
            continue
        for i, r in enumerate(rows, start=2):
            no, desc = r.get(cols.get("article_no", ""), "").strip(), r.get(cols.get("name", ""), "").strip()
            unit_price = number(r.get(cols.get("price", ""), "")) if "price" in cols else None
            if unit_price is None and "amount" in cols and "qty" in cols:
                amt, qty = number(r.get(cols["amount"], "")), number(r.get(cols["qty"], ""))
                unit_price = round(amt / qty, 2) if amt is not None and qty else None
            if not (no or desc) or unit_price is None:
                report["skipped"].append({"file": Path(path).name, "row": i,
                                          "reason": "no article" if not (no or desc) else "no unit price"})
                continue
            if unit_price <= 0:                       # credits and free lines say nothing about the price
                continue
            k = key_for(no, desc)
            if k not in arts:
                # Billed but not on the list: learn it, and say so in the report.
                arts[k] = Article(code=no or desc, name=desc or no, article_no=no, list_price=None,
                                  unit=_UNITS.get(norm(r.get(cols.get("unit", ""), "")), "pcs"),
                                  category=_category("", desc))
                report["invoice_only_articles"].append(no or desc)
            arts[k].past.append(PastPrice(date=iso_date(r.get(cols.get("date", ""), "")),
                                          customer=r.get(cols.get("customer", ""), "").strip(), unit_price=unit_price,
                                          description=desc, invoice=r.get(cols.get("invoice", ""), "").strip()))

    # Prices that wander: the same article billed at very different prices.
    for a in arts.values():
        ps = [p.unit_price for p in a.past]
        if len(ps) >= 3:
            m = median(ps)
            off = [p for p in a.past if abs(p.unit_price - m) > pricebook.PRICE_TOLERANCE * m]
            if len(off) >= max(2, len(ps) // 5):
                report["price_conflicts"].append({"article": a.article_no or a.name, "median": m,
                                                  "off_lines": len(off), "of": len(ps),
                                                  "reason": "billed at very different prices"})

    _link(arts, report)
    book = PriceBook(list(arts.values()), "imported", (today or datetime.now().isoformat(timespec="seconds")))
    report["summary"] = book.summary()
    return book, report


# Invoice and price-list wording for items engineers rarely name out loud, so
# their `spoken` lists are empty. Used for linking only, never for reading notes.
LINK_NAMES: dict[str, list[str]] = {
    "ARB": ["arbete", "arbetstid", "arbete kyltekniker", "kyltekniker", "servicetekniker", "montör", "timpris",
            "labour", "labor", "technician hour"],
    "RESA": ["utryckning", "utryckningsavgift", "resa", "restid", "framkörning", "servicebil", "bilkostnad",
             "call out", "travel"],
    "MILJ": ["miljöavgift", "avfallsavgift", "miljö och avfall", "destruktionsavgift", "waste fee", "disposal fee"],
    "DEPA": ["depåtid", "depåarbete"],
}


def _link(arts: dict[str, Article], report: dict) -> None:
    """Link articles to the codes the rest of the system uses (TXV, LSPR...),
    so check questions and matching keep working on the company's prices.
    An explicit internal code wins; otherwise a confident name match."""
    ours = PriceBook([Article(code=p.code, name=p.name, unit=p.unit, list_price=p.unit_price_sek,
                              category=p.category, aliases=list(p.spoken) + LINK_NAMES.get(p.code, []))
                      for p in PRICE_ITEMS], "catalog")
    taken: dict[str, tuple[float, str]] = {}
    for k, a in arts.items():
        explicit = next((x.upper() for x in a.aliases if x.upper() in ours.articles), "")
        if explicit:
            taken[explicit] = (2.0, k)
            continue
        hit, score, _ = ours.match(a.name)
        if hit and score >= pricebook.SURE and score > taken.get(hit.code, (0, ""))[0]:
            taken[hit.code] = (score, k)
    # One labour or travel article on their list is the one, whatever it is called.
    for code, cat in (("ARB", "labour"), ("RESA", "travel")):
        only = [k for k, a in arts.items() if a.category == cat and a.list_price is not None]
        if code not in taken and len(only) == 1 and only[0] not in {k for _, k in taken.values()}:
            taken[code] = (pricebook.SURE, only[0])
    used: set[str] = set()
    for code, (score, k) in sorted(taken.items(), key=lambda kv: kv[1][0], reverse=True):
        if k in used:                     # one article can stand for one of our items only
            taken[code] = (0, "")
            continue
        used.add(k)
        a = arts[k]
        a.aliases = [x for x in a.aliases if x.upper() != code] + list(ours.articles[code].aliases) + [ours.articles[code].name]
        a.category = ours.articles[code].category
        a.code = code
        report["linked"][code] = {"article_no": a.article_no, "name": a.name, "how": "column" if score >= 2 else f"name, {score:.0%}"}
    report["not_linked"] = [p.code for p in PRICE_ITEMS if not taken.get(p.code, (0, ""))[1]]


def write(book: PriceBook, report: dict, out: Path = pricebook.BOOK_FILE) -> Path:
    import json
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(book.to_json(), ensure_ascii=False, indent=1), encoding="utf-8")
    out.with_name("price_import_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return out
