# Monday demo: script and failure checklist

Ten minutes, on two devices: your phone as the engineer and the laptop as the
service manager. Checked end to end in a browser on 10 Dec (phone-size
Chromium and a 1366 px laptop), on main with PR 1 merged.

> The figures in this script are from the first synthetic data. After PR 2
> (realistic data, threshold 0.10) is merged, rerun `python -m scripts.catch_rate`
> and tap through the samples once, then update the numbers in steps 2 and 4.
> At 0.10 expect about two questions per job, most answered "no". That makes
> "no is a normal answer" (step 2) more important to say.

## The day before

- [ ] Vercel: Supabase set up as in EU-HOSTING.md (`/healthz` shows `"storage": "postgres"`), or for a quick demo Upstash Redis (`"shared"`). Without it the job made on the phone can be missing on the laptop.
- [ ] `DEMO_KEY` set. Open `https://<link>/?key=<DEMO_KEY>` once on the phone **and** the laptop. A shared link is then view-only.
- [ ] Decide **with or without the key** (`AI_API_KEY`). Without it: samples and typing only, no microphone, and it can't fail on the network. With it: rehearse one real voice note on the same phone and network, and set `STT_LANGUAGE=en` (the demo runs in English for now).
- [ ] Sign in on both devices: the phone as an engineer, the laptop as **Service manager**.
- [ ] Tap **Reset demo data**, then **Reset**, under **Settings** on the manager's laptop so the list holds the three seeded jobs.
- [ ] Open the link once 5 minutes before the meeting, to warm up a cold start (the first request after a quiet spell can take a few seconds).
- [ ] Have the Render link or `uvicorn app.main:app` on the laptop as a fallback, and the static page (`docs/index.html`) as a last resort.

## Script

1. **The problem, in his words (30 s).** "Your service managers patch invoices from memory: a half hour here, a can of leak spray there. In a heatwave they don't have time, and the money is lost."
2. **The engineer (2 min, phone).** Sign in as an engineer (sign in once per device, the day before). The first screen asks which unit you're at: recent units on top, search for the rest. Tap the **Poor cooling** sample (H-025: the engineer says "brazed it in" and "didn't change the filter drier" but never mentions the new expansion valve, 2,450 kr, or the depot run). The draft appears. First question: "Did you replace the expansion valve?" (18 of 25 similar jobs had one). Tap **Yes**. Second: "Any depot time for waste oil or scrap?" Tap **Yes**. Third: "Did you replace the filter drier?" Tap **No**, to show that "no" is a normal answer: on the realistic data about 7 in 10 questions get a "no", which is the price of catching most misses (threshold 0.10, about 1-2 questions per job). Answer "No, that's all". Then tap **Add a photo** and photograph anything (on a laptop, pick any image). The reply says what the unit is and where it is: "the next engineer won't have to hunt for it on the roof". Without the AI key this comes from the unit register, not from the image, so don't claim it read the photo.
3. **The manager (2 min, laptop).** Signed in as **Service manager**. The job is at the top, with the added line in orange and "+2,450 kr". The photo sits under the title with "Unit is at: …"; tap it to see it full size. Open **Details** to show the transcript and why it asked, and **Unit history** for where the unit is now. Approve in one click. If there's time: **Billing** exports the approved invoice as a CSV for their invoicing system, and **Sites** shows where each unit is and lets them switch photos off for a customer that bans cameras. Back on the phone, **My jobs** shows the job as approved.
4. **The numbers (2 min, Results).** Say it straight. On realistic synthetic data (messy speech, twelve speaking styles), about **7 in 10** planted misses are caught (95% interval 62-85%), with about 1-2 questions per job. The manager already catches many of these today, so the honest new money is roughly **4,000 SEK per engineer per month** (this assumes the manager catches 70% today), plus the manager's correcting time. AI cost is about **0.05 SEK per job**.
5. **His question: does it pay for the whole chain? (1 min).** Model cost is a rounding error at this design: recorded notes rather than live calls, and code rather than an LLM for matching. The real costs are hosting, integration with their FSM system and support. Ask what those cost today with Sana.
6. **The ask (1 min).** 6-12 months of anonymised work orders **and** the invoices they became, from one NCG company. Both are needed: the difference between them is the signal the system learns from.

## If something goes wrong

| What happens | What it looks like | What to do |
|---|---|---|
| Job missing on the laptop | Manager list doesn't show the phone's job | Shared storage isn't on. Refresh once, then demo on one device (the tab bar has both screens) |
| No network on the phone | "Failed to fetch", and the sample buttons are gone | Type the note or tap **New job** when back online. Better: use the laptop's network, or a hotspot |
| Cold start | First tap takes several seconds | That's why you warm it up. Talk over it |
| Mikael types something odd ("hello") | "No job found in that note. Say what you did…" | Fixed: it no longer sends a 0-hour draft. Type a real line, e.g. "Swapped the TX valve, three hours" |
| A wrong answer tapped | An extra line added | Tap **Undo** in the chat, or remove the line on the manager screen (✕) |
| A voice answer is unclear ("not sure", "ja… nej") | It asks for a tap | By design: it never guesses on a line that bills money |
| The AI service is slow or down | The draft comes after about 20 s, from the free rules | It falls back on its own. Mention it as a feature: no single point of failure |
| Daily AI budget used up | "The AI budget for today is used up" | Type instead, or raise `AI_BUDGET_SEK_PER_DAY` in Vercel |
| Someone else resets the demo | The list is back to three jobs | `DEMO_KEY` prevents this |
| Photo fails ("HEIC photos aren't supported yet") | A message instead of the photo | Only from a photo picked from an iPhone's library in an old browser. Take a new one with **Add a photo**: it's converted to JPEG on the phone |
| Sample tapped twice | The same job twice in the manager list | Harmless. Reset before the meeting |

## What not to claim

- Not "74% caught": say "about two thirds to four fifths, on synthetic data".
- Not "14,000 SEK per engineer per month": that counts money the manager would have billed anyway.
- Not "works on real speech": Swedish voice has not run on real audio yet (`scripts/make_test_audio.py` and `scripts/run_test_audio.py` are ready for when the key arrives).

## Tutorial video

`docs/tutorial.mp4` (about 2 minutes, captions, no sound) walks through the whole product on the real backend: the engineer on a phone, then the manager on a laptop.
To record it again after the data or the screens change, start the server on port 8000 and run:

```bash
node scripts/tutorial/record.js && ffmpeg -ss 0.6 -i video/*.webm -c:v libx264 -crf 20 -pix_fmt yuv420p -movflags +faststart docs/tutorial.mp4
```

It needs Playwright (`npm i playwright`) and resets the demo data first.
