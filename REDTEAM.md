# Red-team review (10 Dec 2026)

> **Note (10 Dec, later):** the numbers below were measured on the first
> synthetic data with a question threshold of 0.25. Since then the realistic
> data (PR 2) has replaced it, and Verdan chose a threshold of **0.10** (about
> 1.8 questions per job). On fresh jobs that catches about 79% of misses, and
> 62-69% of questions get a "no". The findings still hold. Rerun
> `python -m scripts.eval_audit` for current figures.

A skeptical read of the MVP as the buyer (Mikael), an engineer, and a senior
engineer would read it. Numbers come from `python -m scripts.eval_audit`, which
writes `data/generated/eval_audit.json`. Synthetic data only.

## Ranked findings

| # | Finding | Who cares | Status |
|---|---|---|---|
| 1 | **The headline SEK is not new money.** The generator assumes the service manager already patches about 70% of misses today. Of the ~14,000 SEK per engineer per month the screen implies, only ~4,250 is money that would otherwise be lost. The rest is manager time saved, which is real but is a different line in the business case. | Buyer | Now in `catch_rate.json` as `new_money_per_engineer_month_sek`. Screen not changed. |
| 2 | **"Yes to everything" bills work that was never done.** A hurried or dishonest engineer who taps yes to every question adds ~29,700 SEK over 100 jobs, more than the whole recovered amount. The manager's highlight is the only safeguard. This is a customer-trust and legal risk, and it pulls against the "never about monitoring workers" promise. | Buyer, customer | Open. Ideas: ask for the quantity on expensive items, keep the evidence on the invoice line, spot-check yes-rates by item rather than by person. |
| 3 | **The free parser was fitted to the generator's own phrases.** It scores 100% on the synthetic notes, but on 10 hand-written, naturally phrased notes it got 5 right before this review (8 now). "Compressor was dead, swapped it for a new one" became an alarm job with no compressor line: a 38,500 SEK miss. | Engineer, senior engineer | Improved (see fixes). Real speech still needs the LLM path, which has never run against a key. |
| 4 | **Run-on speech broke the parser.** Without full stops (common in speech-to-text), one "should" turned the whole note into a "next step": 29 of 100 jobs lost their labour hours and ~100,000 SEK of invoice lines. | Live demo | Fixed. |
| 5 | **A crash on compressor questions.** If a compressor job's note did not mention the compressor, matching asked about it and crashed with `KeyError('KOMP')` (a 500 in the app). | Live demo | Fixed. |
| 6 | **The catch rate is a small sample.** 34 of 46 misses = 74%, with a 95% interval of 61% to 86%. Say "about two thirds to four fifths", not "74%". | Buyer | Interval now in `catch_rate.json`. |
| 7 | **SEK recovered was credited at the true amount**, which the system never sees. A "yes" adds the typical quantity from similar jobs. | Honesty | Fixed: the eval now counts what the invoice actually gets (23,613 vs 24,061 SEK). |
| 8 | **"Not sure" counted as "no",** and "ja, det gjorde jag inte" counted as yes. Both silently change the invoice. | Engineer | Fixed: unsure or mixed answers now ask for a tap. |
| 9 | **The threshold is a knife edge** (0.25 gives 74% caught, 0.30 gives 63%). It was not cherry-picked on the held-back jobs: tuning on the last 60 past jobs prefers an even lower threshold. It is a trade-off between SEK and engineer patience, so it should be a visible setting, not a constant. | Senior engineer | Tuning-on-history added to the audit. |
| 10 | **AI cost per job was understated 3x in the eval** (it assumed ~30 s notes; the brief says 1-2 minutes). Now 90 s: about 0.05 SEK per job. Still negligible, which is the real point for Mikael: model cost is not the blocker at this design. The cost to show him is hosting, integration and support per engineer. | Buyer | Fixed in the eval. |
| 11 | **Vercel keeps jobs in memory per instance.** A job created on the phone can be missing on the manager's laptop if the request hits another instance or a cold start. This can break the live two-device demo. | Live demo | Fixed in code: shared storage over Upstash Redis's REST API (no new package). **Needs Verdan:** add Upstash Redis to the Vercel project (Storage, free tier). Until then `/healthz` warns, and Render or one device is the safe choice. |
| 12 | **No login, and a public reset endpoint.** With an API key set, anyone with the link can upload audio and spend money, or wipe the demo. | Security | Fixed: `DEMO_KEY` makes every change need the key (a cookie set by opening `/?key=...`, so the screens need no change), and `AI_BUDGET_SEK_PER_DAY` caps paid calls. Audio length for the budget comes from the file size, not the phone's claim. |
| 13 | The static build's `/more` route had a broken pattern (`[\\w-]`) and never matched. | Bug | Fixed. |

## Round 2: can we cut the false questions?

About half of all questions get a "no". I tried three changes and measured
each on 1,500 fresh synthetic jobs (the 100 held-back jobs are too few: a
change that "won" 4 points there was noise):

| Change | Caught | SEK per job | "No" answers |
|---|---|---|---|
| As is (threshold 0.25, three questions up front) | 72.6% | 263 | 50.5% |
| One question at a time, and leave out past jobs with what the engineer just said "no" to | 70.7% | 260 | 50.9% |
| Skip questions worth less than 40-120 SEK in expectation | 35-71% | 218-260 | 47.5-50.9% |
| Threshold 0.30 instead of 0.25 | 49.7% | 202 | 46.4% |

None of them is worth it, so none is merged. The "no" rate has a floor of
about 46%: in this data, an item the engineer didn't mention was really used
about half the time, and nothing in the note tells the two apart. Cutting it
needs a new signal, not a better formula. The best candidate is the answers
themselves: log every yes and no, and stop asking a question that mostly gets
"no" for that job type. On the fresh jobs, "leak spray on an alarm call-out"
is yes only 7% of the time and "brazing on a leak search" 16%, while "depot
time on a compressor job" is yes 89% of the time. Per-engineer patterns would
also help, but that is monitoring, which the pitch rules out.

A "no" costs the engineer about three seconds. That's 0.75 SEK at 895 SEK/h,
against about 260 SEK recovered per job. So false questions cost patience and
trust, not money. Show it to Mikael that way.

Also from the 1,500 jobs: a "yes" adds the typical quantity, which bills about
10% less than the truth (395,000 vs 436,000 SEK). It's safe, since it under-
rather than over-bills, but it is money left on the table on refrigerant and
depot hours. Asking for the quantity on those two would close it.

## Round 3: learning from past answers

Built: every yes/no is counted per job type and item, and blended with the
similar-jobs estimate, `p = (yes + 10 * p_similar) / (asked + 10)`. It is
seeded from 600 simulated first-months jobs (`scripts/simulate_answers.py`,
its own seed) and updated whenever a manager approves a job.

Measured on the 1,500 fresh jobs:

| | Caught | SEK caught | Questions per job | "No" answers |
|---|---|---|---|---|
| Without learning, threshold 0.25 | 72.6% | 395,000 | 0.75 | 50.5% |
| With learning, threshold 0.25 (default now) | 70.7% | 374,000 | 0.71 | 48.5% |
| Without learning, threshold 0.30 | 51.5% | 302,000 | 0.48 | 45.1% |
| With learning, threshold 0.35 | 62.3% | 316,000 | 0.59 | 45.4% |

The honest verdict: **a small gain, not a fix.** At the same threshold it
trades 5% of the SEK for 2 points fewer "no"s. What it does buy is a better
dial: to get "no"s down to about 45%, it keeps 62% of misses instead of 52%.
The threshold (0.25) was picked on a separate validation split of the
warm-up jobs, not on the 1,500.

Red-teaming the learning itself:

- **Lazy "no"s switch questions off.** If engineers lazily answer "no" to 40%
  of real yeses, learning from taps cuts the catch rate from 73% to 56%.
  Fixed: on approval the system learns from the final invoice, so a "no" the
  manager overrides counts as a "yes". That only helps as far as the manager
  catches it.
- **Once a question is switched off, it never gets a new answer**, so it can't
  come back if habits change. A pilot should still ask a small random share
  of switched-off questions.
- Live learning is kept in memory per server instance and the seed log is
  rebuilt from the generator, so it resets on restart. A pilot needs it in the
  database.

## Round 3b: the AI path, proven apart from the key

`tests/test_ai_path.py` runs phone audio, then Whisper, then Qwen, then the
draft, then a spoken answer through the real `openai` client against a fake
Scaleway over real HTTP (`tests/fake_scaleway.py`). It checks the key, the
model names, the Swedish vocabulary hint, `language=sv`, JSON mode, token
counting and the budget. What it found and fixed:

- **One stray word threw away a good reply.** Qwen 3 is a reasoning model and
  can put a `<think>` block or a ``` fence around the JSON, or write
  `"2,5"` for hours or `"Leak search"` for the job type. Any of these used to
  send the whole note to the free rules. Now each field is repaired on its own.
- **A slow model could hold the engineer for 2 minutes** (60 s timeout plus a
  retry). Now it waits 20 s, then falls back to the rules.
- `STT_LANGUAGE=sv` is now in `.env.example`: language detection on a
  two-second "ja" is unreliable.

Still unproven: real Swedish audio from a real phone through real Whisper,
and how well Qwen reads it. That needs the key and 15 to 20 recorded notes.

## What still makes the numbers optimistic

- History and held-back jobs come from the same generator, with fixed
  "forget" rates per item. Matching learns those rates exactly. Real engineers
  forget differently by person, season and customer.
- The history labels every line the manager added. A real export only has this
  if the work order and the invoice are both kept, so check that first in the
  data request to NCG.
- Answers are simulated as truthful and certain.

## Run it

```bash
python -m scripts.eval_audit            # the report above, as JSON
python -m pytest tests                  # regression tests, two-device storage, demo key, AI budget
```
