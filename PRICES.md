# Prices from the company's own data

Customers get annoyed when an invoice has the wrong item or the wrong price.
So no price ever comes from a model. Every line is priced from the company's own
price list and past invoices. If the system isn't sure what an item is, the
line is flagged for the service manager. It is never quietly added or quietly
dropped.

## What to ask NCG for

Any business system can export these to Excel. Column names can be Swedish or
English, and the import recognises the usual headers.

**1. Price list** (one row per article, the current list)

| Needed | Example header | Example |
|---|---|---|
| Article number | Artikelnr | 10021 |
| Name | Benämning | Termostatisk expansionsventil TE2 |
| Price, excluding VAT | À-pris, Pris | 2 450,00 |
| Unit *(nice to have)* | Enhet | st, tim, kg, l |
| Group *(nice to have)* | Varugrupp | Reservdel, Köldmedium, Arbete |

**2. Invoice lines, 6 to 12 months** (one row per invoice line, not one per invoice)

| Needed | Example header | Example |
|---|---|---|
| Invoice number | Fakturanr | F1001 |
| Invoice date | Fakturadatum | 2026-03-02 |
| Customer | Kund | Matbutiken Sverige AB |
| Article number | Artikelnr | 10021 |
| Line text | Beskrivning | TX-ventil |
| Quantity | Antal | 1 |
| Unit price *or* line amount, excluding VAT | À-pris, Belopp | 2 200,00 |
| Work order number *(nice to have)* | Arbetsorder | AO-5531 |

Things to ask for explicitly:
- **Customer agreement prices** (avtalspriser), if they keep them anywhere other
  than on invoices. Without them, the system learns them from invoices (see below).
- Lines that were **credited or corrected** afterwards. Those are the mistakes
  we want to stop, so they're worth more than clean invoices.
- The **work orders** the invoices came from. The difference between the work
  order and the invoice is what the check questions learn from (see DEMO.md, step 6).

## Import

```bash
python -m scripts.import_prices --prices prislista.xlsx --invoices fakturarader_2026.xlsx --check   # report only
python -m scripts.import_prices --prices prislista.xlsx --invoices fakturarader_2026.xlsx           # write it
```

Or upload the files from a screen: `POST /api/prices/import` with `prices` and
`invoices` files (and `dry_run=true` for the report only).

From Settings > Price list in the app, a manager does the same: check the
files (nothing saved), read the report, then use the list. The list belongs to
that company only. With Postgres it is kept in the database
(`site_settings`, key `__price_book__`), so it survives restarts and reaches
every server instance; without Postgres it goes to the file below.

It reads .xlsx and .csv files (comma, semicolon or tab, UTF-8 or Windows-1252,
decimal commas, a title row above the header). It writes
`data/internal/price_book.json`, which git ignores, so real prices never end up
in the repo. It also prints a report:

- which columns it used, and which it ignored
- rows it skipped, and why
- articles that were billed but aren't on the price list (it learns these from the invoices)
- articles billed at prices that vary a lot (often the mistakes themselves)
- which of our items (TXV, LSPR...) it linked to their articles, and which it couldn't find

Two sample files to try it with are in `data/samples/`. Without an imported
price book, the app uses the synthetic demo list, so the demo works as before.

## How a line gets its price

1. **Which article?** If the structuring step finds a known code, that code is
   used. Anything else the engineer names ("Danfoss flödesvakt", "kondensatpumpen")
   is matched against article names, aliases and past invoice texts. Swedish
   endings and compounds are handled ("torkfiltret", "magnetventilspole").
   - Sure match (≥ 0.86): priced.
   - Unsure (0.62 to 0.86), for example only the head word was said: priced,
     flagged `unsure_match`, and the alternatives are shown.
   - No match, or two articles fit equally well: **not priced** and flagged
     `unmatched`, with suggestions. The invoice can't be approved until the
     manager picks an article or removes the line.
2. **What does this customer pay?** If the customer's last invoices show the
   same price at least twice, and it differs from the list, that is taken as
   their agreement price (`price_source: "customer"`). One odd invoice isn't an
   agreement, because it may be the very mistake we want to stop. Otherwise
   the list price is used (`"list"`). With no list price, the median of past
   invoices is used (`"history"`). With no price at all, the line is flagged
   `no_price`, and that blocks approval.
3. **Anything wrong?**
   - The manager sets a price more than 15% off the usual price: `off_price`.
   - Refrigerant other than what the unit runs on: `wrong_refrigerant`.

You can tune the thresholds with `MATCH_SURE`, `MATCH_MAYBE` and `PRICE_TOLERANCE`.

## For the front end

Each invoice line now carries:

| Field | Meaning |
|---|---|
| `price_source` | `customer`, `list`, `history`, `manager` or `none` |
| `price_note` | e.g. "Matbutiken Sverige AB's price on 3 of their last 3 invoices (list price 2,450 kr)" |
| `article_no` | the company's own article number |
| `said_as` | what the engineer said, when it had to be matched |
| `flag`, `flag_note` | `unmatched`, `no_price` (block approval), `unsure_match`, `off_price`, `wrong_refrigerant` |
| `suggestions` | `[{code, name, unit_price_sek}]` to pick from on a flagged line |

Each job also has `flags` (one entry per flagged line, with `blocking`) and
`can_approve`. `POST /api/jobs/{id}/approve` returns 400 while a blocking flag
is open.

`PUT /api/jobs/{id}/lines` accepts any article code or article number in the
price book, an optional `unit_price_sek` (the manager's own price, which gets
checked), and `{"code": "", "description": ...}` to keep an unmatched line as
it is while other lines are edited.

`GET /api/prices?q=torkfilter&customer=...` searches the price book, for a
"pick article" box on a flagged line. With `DEMO_KEY` set, the price endpoints
need the key, like photos, because customer prices are private.

The Review screen shows each flag on its line, offers the suggestions, takes a
price for a `no_price` line, and keeps Approve disabled while a blocking flag is
open. Items the model lists as `unpriced` go through the same matching, so a
part that isn't on the list becomes a flagged line, never a silent omission.
