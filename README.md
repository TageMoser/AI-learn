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
| Pricing | `app/pipeline.py` | No | A lookup in the price list. Never let a model invent prices. |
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

- **Vercel:** import the repo and deploy with the default settings. Vercel finds
  the FastAPI app through `main.py`. Add `AI_API_KEY` under Environment
  Variables to leave demo mode. **For a demo on two devices** (phone and
  laptop), connect shared storage: in the Vercel project, Storage, add
  Upstash Redis (free tier). That sets `KV_REST_API_URL` and
  `KV_REST_API_TOKEN`, and jobs are then shared by every instance. Without it,
  each Vercel instance has its own memory, so a job made on the phone can be
  missing on the laptop. `/healthz` shows `"storage": "shared"` when it works.
- **Render:** New, Blueprint, pick the repo (`render.yaml`).

### Before you share the link

- Set `DEMO_KEY`. Then nothing can be changed (new jobs, answers, approvals,
  reset) without the key. Open `https://<host>/?key=<DEMO_KEY>` once on each
  of your own devices; a cookie remembers it. Anyone else can look but not change.
- `AI_BUDGET_SEK_PER_DAY` (default 20 SEK) caps paid speech and language-model
  calls per server instance. After that, typed notes still work on the free rules.
- `/healthz` lists anything still unsafe under `warnings`.

### Static click-through demo (no server)

```bash
python -m scripts.build_static         # writes docs/index.html
```

One self-contained page that can be hosted anywhere, including GitHub Pages
(Settings, Pages, branch `main`, folder `/docs`). The real pipeline runs at
build time for every demo note and every yes/no answer path, and the page only
looks the results up. It supports demo notes only (no microphone, free text or
AI calls), and jobs stay in one browser.

## Synthetic data

`data/generate.py` builds one fictional service company: 34 sites, 75 plants,
12 technicians, 300 past jobs with invoices, and 100 held-back jobs. The screens
and notes are in English while we develop; every held-back note also has a
Swedish twin (`note_sv`) for speech tests, and the rules read both languages. In the
held-back jobs the engineer's note leaves out things that were really done
(leak spray, depot time for waste oil and scrap, nitrogen, an expansion valve).
Because we planted them, we can count how many the chain catches.

Latest run (rules for structuring, 100 held-back jobs):

| | |
|---|---|
| Planted misses caught | 34 of 46 (74%) |
| SEK recovered | 24,061 of 29,226 (82%) |
| Questions per job | 0.76 |
| Questions answered "no" | 42 of 76 (55%) |

**Read these with care.** The data is synthetic and the rule-based structuring
was written against the same phrases the generator uses, so it parses these
notes perfectly. Real speech will be messier. The numbers show that the chain
works end to end, not what a real company would recover. That needs 6 to 12
months of real work orders and invoices.

## Data shapes

All in `app/models.py`: `PriceItem`, `Site`, `Plant`, `Technician`, `PastJob`,
`InvoiceLine`, `DraftWorkOrder`, `CheckQuestion` (with `Evidence`),
`CostBreakdown`, `PlantRecordEntry`. The API is documented at `/docs`.

## Not done yet

- Real speech has only been wired, not tested: it needs an API key.
- No login, only the shared `DEMO_KEY`. Fine for a demo on synthetic data,
  not for a pilot.
- Jobs are kept in a JSON file or Upstash Redis. A pilot needs a database.
- See `REDTEAM.md` for the review findings and `python -m scripts.eval_audit`
  for the stress tests.
