# Each company's data kept apart

Every customer company (NCG and the ones after it) gets its own jobs, photos,
site settings, AI budget and learning, and can never see another company's.

## The choice: one database, a company id on every row, enforced by Postgres

| | One database, row level security (**built**) | A schema per company | A Supabase project per company |
|---|---|---|---|
| Extra cost | none | none | about USD 10 a month per company (one more Micro compute on Pro) |
| How strong the wall is | Postgres refuses other companies' rows, even if the code forgets a filter | strong | strongest: separate database, keys and backups |
| Work per new company | one command | a migration run per company | a new project, bucket, keys and a deploy setting each |
| Schema changes | once | once per company | once per company |
| Region | all in Stockholm | all in Stockholm | each can be anywhere in the EU |

One database with row level security is what most multi-company apps use, and
it is enough for GDPR: the law asks for appropriate technical measures, not for
separate servers. A company that demands its own database (some larger firms
write it into their contracts) can still get a dedicated Supabase project
later: the code is the same, only `DATABASE_URL` differs, so that would be a
separate deployment for that company.

## How it works

- **The company of a request** comes from its key (`app/tenant.py`). Each
  company gets its own access key. A device opens the link once as
  `https://<host>/?key=<company key>` and a cookie remembers it, the same way
  `DEMO_KEY` worked, so the screens needed no change. `DEMO_KEY` still opens
  the shared demo company. A device with no key sees the demo only, read-only
  once any key is set, and **never a company's data**.
- **In Postgres** (`db/migrations/002_companies.sql`) every table has
  `company_id`. Each query runs inside a transaction as the role `wo_app` with
  `app.company_id` set; row level security lets `wo_app` see and write only
  rows of that company. The code filters on `company_id` too, so there are two
  walls. Tests check that a query with *no* filter still sees only one
  company, and that writing a row for another company is refused.
- **Keys** are stored only as SHA-256 hashes, in a `companies` table that
  `wo_app` can't read at all.
- **Photos** go to `job-photos/<company>/<job>/<photo>` in the private bucket,
  and are only served through the app after the database (with row level
  security) has said the photo belongs to the caller's company.
- **Learning** from yes/no answers is per company: one company's answers never
  change which questions another company's engineers get.
- **AI budget**: `AI_BUDGET_SEK_PER_DAY` is per company, so one company can't
  use up another's.
- **Reset** works only on the demo. A company's own jobs are never wiped from a
  button.
- Existing rows (the demo so far) are given to the `demo` company by the
  migration, so the demo carries on as it is.

## Adding a company

```bash
DATABASE_URL='<Session pooler string, port 5432>' python -m scripts.migrate      # once, applies 002
DATABASE_URL='<...>' python -m scripts.company add ncg "NCG Kyl AB"
```

It prints the key once. Send NCG the link `https://<host>/?key=<key>` (by a
channel you trust, not in a shared document). Other commands:

```bash
python -m scripts.company list                 # companies, jobs and photos each
python -m scripts.company new-key ncg          # if a key leaks; the old one stops within a minute
python -m scripts.company export ncg > ncg.json   # all of a company's jobs (GDPR access, end of contract)
python -m scripts.company erase ncg            # deletes all its jobs, photos, settings and spend
```

Without Postgres (a laptop), `COMPANY_KEYS="ncg=<key>,other=<key>"` in the
environment does the same, with each company's files under
`data/runtime/companies/<id>/`.

## Deploying this change

1. Run the migration first (`python -m scripts.migrate`, it prints
   `002_companies.sql applied`), then merge and let Vercel deploy. Between the
   two, a minute or so, the running demo can't save jobs.
2. Nothing changes for the demo: same link, same `DEMO_KEY`.

## GDPR notes

- Each company is the controller of its data; we are its processor. The DPA
  with each company should name Supabase (Stockholm) and Scaleway (Paris) as
  sub-processors, as in EU-HOSTING.md.
- `export` and `erase` cover a company's request for its data and deletion at
  the end of a contract. Supabase keeps daily backups for 7 days on Pro, so an
  erased company is fully gone from backups a week later. Say so in the DPA.

## Not done yet

- **Logins.** A key per company says *which company*, not *which person*.
  Anyone with NCG's link is NCG. For the pilot that is the same level as
  today's demo key, but per company. Next: Supabase Auth (email link) with each
  user belonging to one company and a role (technician or manager). Only
  `tenant.company_for_key` changes (the company then comes from the signed-in user); the database side is already built for it.
- **A company's own sites, technicians and past jobs.** These are still the
  synthetic sample set, shared by all companies (no real data in it). When
  NCG's real sites and technicians are loaded, they go per company the same way.
- **The price book** from the price-list import (PR 4, not merged yet) is one
  file for the whole app. Once that is merged it should move to one price book
  per company, stored in the database. It is a small follow-up.
