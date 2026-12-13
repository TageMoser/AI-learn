"""Import the company's price list and past invoices into the price book.

    python -m scripts.import_prices --prices prislista.xlsx --invoices fakturarader_2026.xlsx
    python -m scripts.import_prices --invoices jan.csv feb.csv mar.csv      # invoices alone also work
    python -m scripts.import_prices --check                                   # report only, write nothing

Writes data/internal/price_book.json (git-ignored) and a report next to it,
then prints what it found: which columns it used, rows it skipped and why,
articles billed at wandering prices, and which of our items it linked.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import price_import, pricebook  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prices", nargs="*", default=[], help="price list files (.xlsx or .csv)")
    ap.add_argument("--invoices", nargs="*", default=[], help="past invoice line files (.xlsx or .csv)")
    ap.add_argument("--out", default=str(pricebook.BOOK_FILE))
    ap.add_argument("--check", action="store_true", help="print the report, write nothing")
    a = ap.parse_args(argv)
    if not (a.prices or a.invoices):
        ap.error("give at least one --prices or --invoices file")
    book, report = price_import.build([Path(p) for p in a.prices], [Path(p) for p in a.invoices])
    s = report["summary"]
    print(f"{s['articles']} articles, {s['with_list_price']} with a list price, "
          f"{s['past_invoice_lines']} past invoice lines from {s['customers']} customers")
    for f in report["files"]:
        print(f"  {f['file']} ({f['kind']}, {f['rows']} rows): used {f['columns']}; not used {f['unused_columns']}")
    if report["skipped"]:
        print(f"Skipped {len(report['skipped'])} rows, e.g. {report['skipped'][:3]}")
    if report["invoice_only_articles"]:
        print(f"{len(report['invoice_only_articles'])} articles were billed but are not on the price list")
    if report["price_conflicts"]:
        print(f"{len(report['price_conflicts'])} articles have wandering prices, e.g. {report['price_conflicts'][:3]}")
    print(f"Linked to our items: {', '.join(report['linked']) or 'none'}")
    if report["not_linked"]:
        print(f"Not found in their data (lines for these get flagged 'no price'): {', '.join(report['not_linked'])}")
    if a.check:
        print(json.dumps(report, ensure_ascii=False, indent=1)[:4000])
        return 0
    out = price_import.write(book, report, Path(a.out))
    print(f"Wrote {out}. Restart the server to use it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
