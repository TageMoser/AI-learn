# Voice work-order assistant (MVP)

After a job, a refrigeration engineer records a one to two minute voice note. The system drafts the work order and invoice, compares it with the
company's past jobs, and asks one to three yes/no questions about things that
are usually billed on such a job but were not mentioned. The service manager
sees the draft with the added lines highlighted and approves it in one click.

Everything runs on **synthetic data**. No real customer data is in this repo.

## The three screens

| Screen | Path | What it does |
|---|---|---|
| Engineer (phone) | `/` | A chat: say or type the note, tap yes or no on the check questions |
| Manager | `/manager` | Draft invoices, added lines marked in orange, edit, approve |
| Results | `/catchrate` | How many planted misses the chain catches, and what it costs |

## How it works

```
voice note ──► speech-to-text ──► transcript ──► structuring ──► invoice lines
               (Whisper, paid)                   (LLM, paid)     (price list, code)
                                                                      │
   service manager ◄── updated draft ◄── answers ◄── 1-3 questions ◄──┘
   (approve)                             (tap/voice)  (matching, code, free)
```

| Step | File | Costs money? | Why this choice |
|---|---|---|---|
| Speech to text | `app/providers.py` | Yes, per audio minute | A recorded note, not a live call. Live voice was what made this too expensive for the buyer. |
| Structuring | `app/providers.py`, fallback `app/rules.py` | Yes, a few hundred tokens | Free speech is messy, so this is the one place a language model earns its cost. |
| Pricing | `app/pricebook.py`, `app/pipeline.py` | No | A lookup in the company's own price list and past invoices, with each customer's agreement price. Items it can't match are flagged for the manager, never guessed. See [PRICES.md](PRICES.md). |
| Matching and questions | `app/matching.py` | No | "What do similar jobs bill that this one lacks?" is counting. Code does it free, instantly, and every question can show its evidence. |
| Yes/no answers | `app/pipeline.py` | Tap is free, voice is a 3 second clip | |

The matching uses one signal worth knowing about: lines the **service manager
added afterwards** in past jobs. If the engineer did not mention leak spray, and
on similar jobs the manager had to add it 6 times out of 9, it is worth asking.

### Cost per job

Prices are list prices for open-weight models hosted in Paris by Scaleway
(December 2026): Whisper large-v3 at EUR 0.003 per audio minute, Qwen at
EUR 0.25 / 1.50 per million tokens in / out.

| | Usage | Cost |
|---|---|---|
| Speech to text | 2 minute note | about 0.07 SEK |
| Structuring | about 900 tokens in, 200 out | about 0.006 SEK |
| Matching, questions, pricing | plain code | 0 |
| **Total** | | **under 0.1 SEK per job** |

The cost meter on every job shows the real figure. Without an API key it shows
an estimate from the same prices.

### Swappable by design

Speech and language model are reached through the OpenAI-compatible API that
most hosts of open-weight models offer. Changing provider or model is a change
of environment variables (`AI_BASE_URL`, `STT_BASE_URL`, `STT_MODEL`,
`LLM_MODEL`), not code. That is how we can later compare standard Whisper with
KB-Whisper (the Swedish National Library's model, roughly half the word error
rate on Swedish, but self-hosted).

## Run it

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload          # http://localhost:8000
```

With no `AI_API_KEY` it runs in **demo mode**: tap a sample job or type a note,
structuring uses rules, and the microphone is off. Set the variables in
`.env.example` to go live.

```bash
python -m data.generate                # rebuild the synthetic data (seeded)
python -m scripts.catch_rate           # catch rate with rules (free)
python -m scripts.catch_rate --llm     # catch rate with the real model
```

### Deploy

- **Pilot on Vercel (EU):** follow [EU-HOSTING.md](EU-HOSTING.md): Vercel Pro
  with functions in Stockholm (`vercel.json`), Supabase Postgres and a private
  Storage bucket in Stockholm, Scaleway for the AI. `/healthz` shows
  `"storage": "postgres"` when it works.
- **Quick demo on Vercel:** import the repo and deploy with the default settings.
  Add `AI_API_KEY` to leave demo mode. For two devices without Postgres, connect
  Upstash Redis (Storage tab), which sets `KV_REST_API_URL`/`KV_REST_API_TOKEN`;
  `/healthz` then shows `"storage": "shared"`. Demo data only: Upstash's region
  is not pinned to the EU.
- **Render:** New, Blueprint, pick the repo (`render.yaml`).

### Before you share the link

- Set `DEMO_KEY`. Then nothing can be changed (new jobs, answers, approvals,
  reset) without the key. Open `https://<host>/?key=<DEMO_KEY>` once on each
  of your own devices; a cookie remembers it. Anyone else can look but not change.
- `AI_BUDGET_SEK_PER_DAY` (default 20 SEK) caps paid speech and language-model
  calls per server instance. After that, typed notes still work on the free rules.
- `/healthz` lists anything still unsafe under `warnings`.
- Each customer company gets its own key and its own data: see [COMPANIES.md](COMPANIES.md).

### Static click-through demo (no server)

```bash
python -m scripts.build_static         # writes docs/index.html
```

One self-contained page that can be hosted anywhere, including GitHub Pages
(Settings, Pages, branch `main`, folder `/docs`). It carries `static/engine.js`,
a JavaScript port of the backend's free path (rules, matching, pipeline), so any
typed or dictated note works, not only the samples. `tests/test_engine_parity.py`
runs the port and the Python on every held-out note and fails if they differ.
No AI calls; voice uses the browser's speech recognition (or Claude dictation
inside a Claude artifact); jobs stay in one browser.

## Synthetic data

`data/generate.py` builds one fictional service company: 37 sites, 70 plants,
12 technicians, 300 past jobs with invoices, and 150 held-back jobs. Each
held-back note has an English version (what the app parses while we develop)
and a Swedish twin (`note_sv`) side by side. In the held-back jobs the note
leaves out things that were really done, and we know which, so we can count
what the chain catches.

The first version wrote tidy textbook notes that the rule parser was written
against. The current version tries to sound like a phone in a van:

| Realism added | What it looks like |
|---|---|
| 12 technicians with habits | tidy, terse, rambling, heavy jargon, clock times, second-language speaker. Each has their own forget rate. Each customer mostly gets the same technician. See `technician_habits.json`. |
| Spoken noise | filler words, run-on sentences, self-corrections ("took three hours, no wait, three and a half"), slang and brands (Snoop, TEV, CCMT, Emkarate), speech-to-text errors ("contractor", "depo", "lake spray"), stray numbers (pressures, how long the unit was off) |
| More plants | CO2 booster racks and freezer tunnels, plug-in propane cases, ground-source and air-to-water heat pumps, ammonia engine rooms; new parts (high-pressure valve, pressure transmitter, four-way valve, circulation pump) and refrigerants (R410A, R717) |
| Invoice patterns | service agreements that include consumables and travel, out-of-hours surcharge, a manager who catches big misses (85%) more than small ones (55%) and fewer in the summer, one subsidiary whose export does not show what the manager added, 8% of past jobs filed as the wrong type |
| Decoys | items similar jobs bill that were NOT billable here: not used, said not used, mentioned in passing, covered by the agreement, not used on ammonia. A question about one is a false question. |

Prices are plausible Swedish 2026 list prices, not supplier quotes.
`test_notes_sv.json` holds 20 Swedish notes across all speaking styles to read
aloud for speech tests. Demo notes in the app come from the clearer speakers.

Latest run (rules for structuring, 150 held-back jobs):

| | Tidy data (before) | Realistic data |
|---|---|---|
| Planted misses caught | 34 of 46 (74%) | 14 of 65 (22%, 95% range 12% to 32%) |
| SEK recovered | 82% | 17% |
| Questions per job | 0.76 | 0.35 |
| Questions answered "no" | 55% | 31% |
| Invoice total exactly right | | 32% of jobs |

`python -m data.realism_report` breaks this down by speaking style: the parser
gets the job type right 93% of the time, the hours 75% (23% for clock times),
77% of the items that were said, and 5% of the items said in slang.

What each realism feature costs (switch it off with `REALISM_OFF=...`; the same
jobs are drawn each time):

| Switched off | Caught | Questions answered "no" |
|---|---|---|
| nothing | 14 of 65 (22%) | 31% |
| speech noise | 22% | 58% |
| service agreements | 26% | 29% |
| hidden manager edits | 26% | 32% |
| manager catches a flat 70% | 32% | 35% |
| all four history patterns | 56% | 41% |
| everything | 59% | 59% |

**The biggest drop is not the messy speech, it is the history.** Matching
learns what to ask from what the service manager added in the past. Where the
manager misses small items, or the export does not show the edits, there is
nothing to learn from, so the system inherits the manager's blind spots. Check
that the real export keeps both work order and invoice before anything else.

All numbers are still synthetic. They show where the chain breaks, not what a
real company would recover. That needs 6 to 12 months of real work orders and
invoices.

## What lifts the catch rate (round 2)

Every change was measured on its own, on three sets: the held-back jobs it was
developed on (dev), 150 new jobs from another seed (fresh), and the same new
jobs with every slang word and speech-to-text garble swapped for a second list
the parser never saw (unseen, `VOCAB=unseen`). Rule parser, threshold 0.25 (the default then).

| Change | Caught, fresh | Caught, unseen | Invoice total off, unseen | Keep? |
|---|---|---|---|---|
| none of the below | 9% | 9% | 25% | |
| Learning from engineers' answers (red-team branch) | 27% | 27% | 22% | yes |
| Parser: clock times | same | same | 22% to 17% (hours right 67% to 80%) | yes, it generalises |
| Parser: slang, bare "gas", oil by the litre, out-of-hours | same | same | small gain | yes, but see below |
| Parser: drop asides ("the fan on the other unit sounds rough") | same | same | fewer false lines | yes |
| Matching: base rate x forget rate | 35% | 44% | | no |
| Matching: items that go together | 42% | 41% | | no |
| Matching: depot after a part swap | 41% | 42% | | no |

**Red-teaming the gains.** The three matching signals raise the catch rate only
because they ask more questions. Lowering the threshold from 0.25 to 0.15
without them catches more at the same number of questions (fresh: 62% at 1.1
questions per job, against 51% at 1.1 for all three signals together). So they
are switched off (`MATCH_*` in `app/config.py`) and kept only to re-test on real
data. The honest lever is the question budget, and that is a product choice:

| Threshold | Questions per job | Caught (fresh / unseen) | Answered "no" |
|---|---|---|---|
| 0.25 (before) | 0.4 to 0.6 | 26% / 27% | 49% to 62% |
| 0.15 | 1.1 to 1.5 | 62% / 65% | 59% to 65% |
| 0.10 (chosen, now the default) | 1.7 to 1.8 | 79% / 76% | 62% to 69% |

These rows come from freshly generated test sets, and sets of 150 jobs vary a
lot. On the committed set, which is what the Results screen shows, 0.10 gives
1.15 questions per job and 74% caught (95% range 62% to 85%). Other seeds gave
1.9 questions and 75% (seed 4242) and 2.2 questions and 67% (seed 4242, unseen
vocabulary). Say "one to two questions per job, about two thirds to four fifths
caught".

**The slang list is mostly overfit.** It reads 94% of the slang in the
generator's own words and 21% of unseen slang. Clock times generalise; slang
does not. That is the job for the language model, and the unseen set is the test
to hold it to. Speech-to-text garbles ("contractor", "depo") are not handled in
the parser on purpose: that belongs to a better Swedish speech model and its
vocabulary prompt.

**Run-on notes.** `test_holdout_without_punctuation_parses_like_with` now passes:
all 150 held-back notes parse the same with and without full stops (37 differed
before). A note with hardly any full stops is cut before generic clause-opening
words (trade verbs, "took", "got there", "didn't", "no ...", "the X was ..."),
and "eight hours, no wait, nine" keeps the last figure. This is tuned on the
committed notes, so the honest number is from notes it was not tuned on: 1 to 5
of 150 still differ on three freshly generated sets (seeds 4242, 7, and 99 with
unseen vocabulary). The rest is a job for the language model.

## Photos and site memory

Voice alone misses *where* a unit is and which one it is, and units get moved
between buildings. So a job report can carry one or two photos. A vision model
reads what each photo shows and saves it on the job, which makes every job
report also build the site's memory, with no extra work for the technician.

- **What it reads** (`app/photos.py`): equipment type, brand, model, serial and
  refrigerant from the rating plate, visible parts, visible faults, and where
  the unit is (roof, plant room, building or room names on signs).
- **Moved units**: the new location is compared with the last one known for
  that unit. "Roof of building A" and then "basement, building B" is marked as a
  move. "Plant room in the cellar" and "basement plant room" is the same place.
- **Register checks**: when the plate disagrees with the unit register (brand
  or refrigerant), the job says so. Nothing is changed silently.
- **No camera allowed**: photos can be switched off per site
  (`PUT /api/sites/{id}/photo-policy`, or `NO_PHOTO_SITES`). The voice note
  still feeds the memory: when the technician says where the unit is, the
  language model (or the free rules) picks it up as `location_said`.
- **Privacy**: `KEEP_PHOTOS=0` keeps only what was read off a photo, never the
  image. A technician can delete a photo before approval. With `DEMO_KEY` set,
  photos can only be viewed with the key.
- **Model**: `VISION_MODEL`, by default the same Qwen 3.6 that structures notes
  (it takes images on Scaleway). `mistral-small-3.2-24b-instruct-2506` is the
  other serverless option there. About 2,000 tokens per photo, around 0.01 SEK.
- **Without a key** the demo stand-in fills in the analysis from the unit
  register and the words typed with the photo. It never looks at the image, and
  the job marks it `analysed_by: "demo"`.

| Endpoint | What it does |
|---|---|
| `POST /api/jobs/{id}/photos` | form: `image` (JPEG, PNG or WebP), optional `hint`, optional `plant_id` for another unit on the site. Returns the job plus `photo`, `last_location`, `moved`. |
| `DELETE /api/jobs/{id}/photos/{photo_id}` | take a photo back |
| `GET /api/photos/{photo_id}` | the image, if kept |
| `GET /api/sites/{id}/memory` | per unit: where it is now and how that is known, moves, what the plate says, last visible faults, photos |
| `PUT /api/sites/{id}/photo-policy` | `{"allowed": false, "note": "No cameras in the dairy"}` |
| `GET /api/plants/{id}/record` | now also has `memory` for that unit |

## Data shapes

All in `app/models.py`: `PriceItem`, `Site`, `Plant`, `Technician`, `PastJob`,
`InvoiceLine`, `DraftWorkOrder`, `CheckQuestion` (with `Evidence`),
`CostBreakdown`, `PlantRecordEntry`, `PhotoAnalysis`, `JobPhoto`. The API is documented at `/docs`.

## Not done yet

- Real speech has only been wired, not tested: it needs an API key.
- Each company sees only its own data ([COMPANIES.md](COMPANIES.md)), and each
  person signs in with their own email ([LOGINS.md](LOGINS.md)): sign in at
  `/signin`, admins manage people at `/people`.
- See `REDTEAM.md` for the review findings and `python -m scripts.eval_audit`
  for the stress tests.

The interface font is Geist (SIL Open Font License 1.1), shipped in `static/geist-latin.woff2` so it looks the same on every device.
