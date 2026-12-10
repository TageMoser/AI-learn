# Red-team review (10 Dec 2026)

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
| 11 | **Vercel keeps jobs in memory per instance.** A job created on the phone can be missing on the manager's laptop if the request hits another instance or a cold start. This can break the live two-device demo. | Live demo | Open. Use Render (one process) for Monday, or one device. |
| 12 | **No login, and a public reset endpoint.** With an API key set, anyone with the link can upload audio and spend money, or wipe the demo. | Security | Open. Fine on synthetic data without a key; add a shared demo token before a key goes on a public link. |
| 13 | The static build's `/more` route had a broken pattern (`[\\w-]`) and never matched. | Bug | Fixed. |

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
python -m pytest tests                  # regression tests for the fixes
```
