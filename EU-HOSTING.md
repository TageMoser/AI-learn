# EU hosting for the pilot: Vercel Pro + Supabase (Stockholm)

Everything that touches customer data stays in the EU:

| Part | Service | Where |
|---|---|---|
| The app (FastAPI functions) | Vercel Pro, region `arn1` | Stockholm |
| Jobs, site settings, AI spend | Supabase Postgres, `eu-north-1` | Stockholm |
| Photo files | Supabase Storage, private bucket, same project | Stockholm |
| Speech-to-text, language and vision models | Scaleway Generative APIs | Paris |
| Voice recordings | not stored: sent to speech-to-text, then dropped | |

`vercel.json` pins the functions to Stockholm. The static files (HTML, CSS,
icons) are served from Vercel's CDN worldwide, which holds no customer data.

## Accounts for now: in your own name

There is no company yet, so open the accounts in your own name. **Before the
first real NCG data goes in**, move them to the company (Vercel: transfer the
project to the company's team; Supabase: transfer the project to the company's
organization) and sign the DPAs again as the company. Until then, run the pilot
on the synthetic demo data only.

## Steps

### 1. Vercel (Parker or you)

1. Parker's existing account is Hobby (free, non-commercial only). Create a
   **Pro team** (Dashboard, Settings, Billing, Upgrade or Create a Team).
   $20 per developer seat per month; viewers are free.
2. Invite the other person to the team. Import the `tagemoser/ai-learn` repo
   into the team (Add New, Project).
3. Project Settings, Functions: check that **Function Region** shows
   Stockholm (arn1). `vercel.json` sets it; the dashboard should agree.
4. The **Vercel DPA** is part of Vercel's terms for Pro teams
   (vercel.com/legal/dpa). Save a copy for the records.

### 2. Supabase (you)

1. Create an organization, then a project. **Region: North EU (Stockholm)**.
   The region cannot be changed later. Save the database password somewhere safe.
2. Plan: Free is fine to try this out, but Free projects pause after a week
   without use. Take **Pro** for the pilot.
3. Sign the **Supabase DPA**: supabase.com/legal/dpa (request it from the
   organization's Legal Documents page).
4. Storage: create a bucket named `job-photos`, **Public bucket: off**.
5. Database tables: on your own computer, from the repo folder:
   ```bash
   pip install -r requirements.txt
   DATABASE_URL='<Session pooler string, port 5432>' python -m scripts.migrate
   ```
   It prints `001_init.sql applied` and `002_companies.sql applied`. Running it
   again is harmless. To give a customer company its own key and data, see
   [COMPANIES.md](COMPANIES.md).
6. Copy for step 4: the **Transaction pooler** connection string (Connect
   button, port 6543), the **Project URL**, and a **secret key**
   (Project Settings, API Keys, `sb_secret_...`).

### 3. Scaleway (you)

1. Use a Scaleway project for this app only. IAM, API keys: create a key
   allowed to use **Generative APIs** only.
2. Scaleway's DPA is part of its terms of service (scaleway.com, Legal).
   Save a copy for the records. Keep the Generative APIs region on Paris.

### 4. Environment variables (Vercel, Project Settings, Environment Variables)

| Name | Value |
|---|---|
| `DATABASE_URL` | Supabase Transaction pooler string (port 6543) |
| `SUPABASE_URL` | `https://<project>.supabase.co` |
| `SUPABASE_SECRET_KEY` | `sb_secret_...` (mark as Sensitive) |
| `SUPABASE_BUCKET` | `job-photos` |
| `AI_API_KEY` | Scaleway key (Sensitive) |
| `STT_LANGUAGE` | `sv` |
| `DEMO_KEY` | a long random string |
| `AI_BUDGET_SEK_PER_DAY` | `20` (or what you want) |

Remove `KV_REST_API_URL` / `KV_REST_API_TOKEN` and disconnect Upstash Redis:
it is no longer used, and its data may not be in the EU.

### 5. Check

Redeploy, then open `https://<host>/healthz`. It should show
`"storage": "postgres"` and no `warnings`. Record a job on the phone and check
that it shows up on the laptop's manager page.

## Time and size limits on Vercel

- **Function time:** each request may run 300 s (`vercel.json`; Pro allows up
  to 800 s). A voice note is one speech-to-text call (timeout 60 s, one retry)
  plus one language-model call (20 s), and a photo one vision call (30 s), so
  the worst case is about 2.5 minutes. Normal jobs take a few seconds. No
  background queue is needed at this size.
- **Upload size is the real limit:** Vercel refuses a request body over
  **4.5 MB**. Voice is fine (32 kbit/s, about 18 minutes fits). A phone photo
  straight from the camera is often 3 to 6 MB and **will be refused**. When the
  photo screen is built, the browser should shrink the image before upload
  (about 1600 px on the long side, JPEG quality 0.8, which is 300 to 600 kB).
  Vercel has a beta for 20 MiB bodies (`VERCEL_SUPPORT_LARGE_REQUEST_BODY=1`
  plus 4 GB function memory), but shrinking in the browser is cheaper and faster
  on a site with poor signal.
- **Database connections:** use the Transaction pooler (port 6543) on Vercel.
  The direct connection runs out of slots when many functions start at once.
