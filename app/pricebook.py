"""Prices from the company's own data, not from a model.

The price book answers three questions for every invoice line:

1. Which article is this?  `match()` maps what the engineer said ("bytte
   torkfiltret", "a Danfoss TX valve") to an article. Below a confidence
   threshold it does not guess: the line is added *flagged* for the manager.
2. What does this customer pay for it?  `price_for()` uses the price the
   customer has actually been billed on past invoices when that is a stable
   agreement price, otherwise the list price. Every line says where its price
   came from.
3. Does anything look wrong?  `check_line()` flags a price that is off the
   usual price for that customer, an item with no known price, and refrigerant
   that is not what the unit runs on.

Where the data comes from:

- `data/internal/price_book.json`, written by `python -m scripts.import_prices`
  from the company's own Excel or CSV exports (price list and past invoice
  lines). That folder is git-ignored: real prices never go in the repo.
- Without it, the synthetic price list in `catalog.py` and the synthetic
  invoice history, so the demo and the tests work on the same code path.

Imported articles keep their own article numbers. Where one is the same thing
as an item the rest of the system knows (the matching and the check questions
work on codes such as TXV or LSPR), the import links them, and the line keeps
our code but takes the company's price, name and article number.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from statistics import median

from .catalog import PRICE_ITEMS

ROOT = Path(__file__).resolve().parent.parent
BOOK_FILE = Path(os.getenv("PRICE_BOOK_FILE", ROOT / "data" / "internal" / "price_book.json"))

# A line is matched only at or above SURE; between MAYBE and SURE it is added
# with a "check" flag and the best guess; below MAYBE it is not priced at all.
SURE = float(os.getenv("MATCH_SURE", "0.86"))
MAYBE = float(os.getenv("MATCH_MAYBE", "0.62"))
# A price more than this far from the usual price is flagged.
PRICE_TOLERANCE = float(os.getenv("PRICE_TOLERANCE", "0.15"))

# Flags. Blocking ones stop approval until the manager fixes the line.
UNMATCHED, NO_PRICE = "unmatched", "no_price"
UNSURE, OFF_PRICE, WRONG_REFRIGERANT = "unsure_match", "off_price", "wrong_refrigerant"
BLOCKING = {UNMATCHED, NO_PRICE}


@dataclass
class PastPrice:
    date: str            # YYYY-MM-DD
    customer: str
    unit_price: float
    description: str = ""
    invoice: str = ""


@dataclass
class Article:
    code: str                       # our code (TXV) when linked, otherwise the company's article number
    name: str
    unit: str
    list_price: float | None        # None: no price on the list (seen on invoices only, or blank)
    category: str = "material"
    article_no: str = ""            # the company's own article number
    aliases: list[str] = field(default_factory=list)
    past: list[PastPrice] = field(default_factory=list)


def norm(text: str) -> str:
    """Lower case, no punctuation (å, ä and ö kept)."""
    t = unicodedata.normalize("NFC", str(text).lower())
    t = "".join(c if c.isalnum() else " " for c in t)
    return re.sub(r"\s+", " ", t).strip()


def _stem_match(word: str, name: str) -> bool:
    if len(word) < 6:
        return False
    common = len(os.path.commonprefix([word, name]))
    return common >= len(name) - 2 and common >= 6 and (common == len(name) or len(word) <= len(name) + 3)


class PriceBook:
    def __init__(self, articles: list[Article], source: str, imported_at: str = ""):
        self.articles: dict[str, Article] = {a.code: a for a in articles}
        self.by_article_no = {a.article_no: a for a in articles if a.article_no}
        self.source, self.imported_at = source, imported_at
        # every way an article is named, for matching
        self._names: list[tuple[str, Article]] = []
        for a in articles:
            seen = set()
            for n in [a.name, *a.aliases, *(p.description for p in a.past)]:
                k = norm(n)
                if k and k not in seen:
                    seen.add(k)
                    self._names.append((k, a))

    # ---- lookup and matching
    def get(self, code: str) -> Article | None:
        return self.articles.get(code) or self.by_article_no.get(code)

    def match(self, said: str) -> tuple[Article | None, float, list[Article]]:
        """What the engineer said -> (best article, score 0-1, runners-up).
        Exact codes and article numbers score 1. A known name or alias inside
        the text scores 0.95. Otherwise a fuzzy score on the words."""
        s = norm(said)
        if not s:
            return None, 0.0, []
        exact = self.get(said.strip()) or self.get(said.strip().upper())
        if exact:
            return exact, 1.0, []
        scores: dict[str, float] = {}
        words = set(s.split())
        for name, a in self._names:
            if name == s:
                sc = 1.0
            elif len(name) >= 4 and re.search(rf"\b{re.escape(name)}\b", s):
                sc = 0.95
            elif " " not in name and len(name) >= 6 and any(_stem_match(w, name) for w in words):
                sc = 0.9          # Swedish endings and compounds: torkfiltret, pressostaten, magnetventilspole
            elif len(name.split()[0]) >= 5 and any(w == name.split()[0] or _stem_match(w, name.split()[0]) for w in words):
                sc = 0.8          # the article's head word was said ("torkfilter" for "Torkfilter DML 083"): a guess
            else:
                nw = set(name.split())
                overlap = len(words & nw) / max(len(nw), 1)
                ratio = SequenceMatcher(None, s, name).ratio()
                sc = max(ratio, 0.5 * ratio + 0.5 * overlap) * 0.94
            if sc > scores.get(a.code, 0):
                scores[a.code] = sc
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        if not ranked:
            return None, 0.0, []
        best, score = self.articles[ranked[0][0]], ranked[0][1]
        others = [self.articles[c] for c, sc in ranked[1:4] if sc >= MAYBE]
        # Two articles fit about equally well ("torkfilter": DML 083 or DML 164?).
        # Pricing either would be a coin toss, so it counts as no match, and the
        # line carries both as suggestions for the manager to pick from.
        if len(ranked) > 1 and score < SURE and ranked[1][1] >= score - 0.03:
            score = min(score, MAYBE - 0.01)
        return best, round(score, 3), others

    # ---- prices
    def usual_price(self, code: str, customer: str = "") -> tuple[float | None, str, str]:
        """(price, source, note). source is "customer" (a stable price this
        customer has been billed), "list", "history" (no list price, the median
        of past invoices) or "none"."""
        a = self.get(code)
        if a is None:
            return None, "none", "Not in the price book"
        if customer:
            theirs = sorted((p for p in a.past if p.customer == customer), key=lambda p: p.date, reverse=True)[:3]
            # An agreement price shows up as the same price on most recent invoices.
            # One odd invoice is not an agreement: it may be the very mistake we want to stop.
            if len(theirs) >= 2:
                top = median(p.unit_price for p in theirs)
                same = [p for p in theirs if abs(p.unit_price - top) <= 0.01 * max(top, 1)]
                if len(same) >= 2 and (a.list_price is None or abs(top - a.list_price) > 0.005 * a.list_price):
                    note = f"{customer}'s price on {len(same)} of their last {len(theirs)} invoices"
                    if a.list_price is not None:
                        note += f" (list price {a.list_price:,.0f} kr)"
                    return round(top, 2), "customer", note
        if a.list_price is not None:
            return a.list_price, "list", ""
        if a.past:
            return round(median(p.unit_price for p in a.past), 2), "history", \
                f"No list price: median of {len(a.past)} past invoices"
        return None, "none", "No price on the list or on past invoices"

    def summary(self) -> dict:
        arts = list(self.articles.values())
        return {"source": self.source, "imported_at": self.imported_at, "articles": len(arts),
                "with_list_price": sum(a.list_price is not None for a in arts),
                "past_invoice_lines": sum(len(a.past) for a in arts),
                "customers": len({p.customer for a in arts for p in a.past})}

    # ---- storage
    def to_json(self) -> dict:
        return {"source": self.source, "imported_at": self.imported_at, "articles": [asdict(a) for a in self.articles.values()]}

    @classmethod
    def from_json(cls, data: dict) -> "PriceBook":
        arts = [Article(**{**a, "past": [PastPrice(**p) for p in a.get("past", [])]}) for a in data["articles"]]
        return cls(arts, data.get("source", "imported"), data.get("imported_at", ""))


def synthetic() -> PriceBook:
    """The demo's price list, with the synthetic invoice history as past prices."""
    from . import store
    arts = {p.code: Article(code=p.code, name=p.name, unit=p.unit, list_price=p.unit_price_sek, category=p.category,
                            aliases=list(p.spoken)) for p in PRICE_ITEMS}
    for j in store.HISTORY:
        customer = store.SITES[j.site_id].customer if j.site_id in store.SITES else ""
        for l in j.lines:
            if l.code in arts:
                arts[l.code].past.append(PastPrice(j.date, customer, l.unit_price_sek, l.description, j.job_id))
    return PriceBook(list(arts.values()), "synthetic")


# Each company has its own price book. With Postgres it is kept in the
# database (site_settings, under DB_KEY), so an import from Settings survives a
# restart and reaches every server instance (a serverless host can't write
# files). Without Postgres: data/internal/price_book.json, as before.
DB_KEY = "__price_book__"
_TTL = 60                                          # seconds: another instance's import shows up within a minute
_BOOKS: dict[str, tuple[float, PriceBook]] = {}
_PINNED: dict[str, PriceBook] = {}                 # use(): tests, or right after an import


def _company() -> str:
    from . import tenant
    return tenant.current()


def load() -> PriceBook:
    from . import db
    if db.ENABLED:
        try:
            raw = db.get_site_settings(DB_KEY)
        except Exception as e:                     # an old schema or a hiccup: never take the app down over prices
            print(f"[pricebook] could not read the price book: {e!r}")
            raw = None
        if raw:
            return PriceBook.from_json(raw)
        return synthetic()
    if BOOK_FILE.exists():
        return PriceBook.from_json(json.loads(BOOK_FILE.read_text(encoding="utf-8")))
    return synthetic()


def book() -> PriceBook:
    import time
    cid = _company()
    if cid in _PINNED:
        return _PINNED[cid]
    hit = _BOOKS.get(cid)
    if hit is None or time.monotonic() - hit[0] > _TTL:
        hit = _BOOKS[cid] = (time.monotonic(), load())
    return hit[1]


def reload() -> PriceBook:
    _BOOKS.pop(_company(), None)
    _PINNED.pop(_company(), None)
    return book()


def save(b: PriceBook) -> str:
    """Keep an imported book for this company. Returns where it went."""
    from . import db
    if db.ENABLED:
        db.save_site_settings(DB_KEY, b.to_json())
        where = "database"
    else:
        BOOK_FILE.parent.mkdir(parents=True, exist_ok=True)
        BOOK_FILE.write_text(json.dumps(b.to_json(), ensure_ascii=False, indent=1), encoding="utf-8")
        where = str(BOOK_FILE)
    import time
    _BOOKS[_company()] = (time.monotonic(), b)
    return where


def use(b: PriceBook | None) -> None:
    """Swap this company's price book in memory (tests); None goes back to the stored one."""
    if b is None:
        _PINNED.pop(_company(), None); _BOOKS.pop(_company(), None)
    else:
        _PINNED[_company()] = b
