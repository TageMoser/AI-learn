# Personal logins

Each person at each company signs in with their own email and password. The
login says which company they belong to and what they may do there.

## How it works

- **Supabase Auth** does the sign-in: the same EU project as the database
  (Stockholm), included in the plan at no extra cost (Pro includes 100,000
  monthly active users).
- The server signs in on the browser's behalf (`POST /api/auth/login`) and keeps
  the session in two httponly cookies. The screens need no Supabase library,
  and a phone stays signed in for weeks: the short-lived access token is
  renewed automatically.
- Every request checks the token's signature against the project's public keys
  and looks the person up in `members` (`db/migrations/003_members.sql`): their
  company and role. The company then decides which rows Postgres shows, as in
  [COMPANIES.md](COMPANIES.md).
- Each job records who created it (`jobs.created_by`).

| Role | Can |
|---|---|
| technician | record jobs, answer check questions, add photos |
| manager | also see the manager list, edit lines, approve, change site photo rules, see prices |
| admin | also add and remove people, change roles, give a new one-time password |

The demo is unchanged: no login, `DEMO_KEY` as before. A company's shared key
(from COMPANIES.md) stops working once the company has its first login.

## No email needed

An admin adds a person with a **one-time password**, shown once, and gives it
to them in person or by phone. At first sign-in they choose their own (at least
10 characters); until then they can't change anything. Forgot the password?
The admin gives a new one-time password from the People page.

This avoids email on purpose: Supabase's built-in email only sends to your own
team's addresses and a few per hour. Magic links or "forgot password" by email
need a custom SMTP sender in Supabase (Authentication, Emails, SMTP Settings).
Free tiers exist (Brevo, for example, sends 300 a day for free), so it can be
added later at no cost.

## Setting it up

1. **Supabase, Authentication, Sign In / Providers:** keep Email on, and switch
   **Allow new users to sign up off**. People are only ever added by an admin.
   (A stranger who signed up anyway would belong to no company and be refused.)
2. **Supabase, SQL Editor:** run `db/migrations/003_members.sql`. Until it has
   run, the app works as before (keys and the demo) and the sign-in page stays
   the demo's choice of name: logins switch on within a minute of the table
   existing. Then run it, then
   `insert into schema_migrations (name) values ('003_members.sql');`
   (or `python -m scripts.migrate`). It only adds a table and a column, so it is
   safe to run before the code is deployed.
3. **Vercel** already has `SUPABASE_URL` and `SUPABASE_SECRET_KEY`; nothing new
   is needed for a project on Supabase's signing keys (the default for projects
   made since 2025). An older project still on the legacy JWT secret also needs
   `SUPABASE_JWT_SECRET` (Project Settings, JWT Keys).
4. **The first admin of a company**, from your computer:
   ```bash
   python -m scripts.company add ncg "NCG Kyl AB"          # if the company is new
   python -m scripts.company add-user ncg anna@ncg.se "Anna Berg" admin
   ```
   It prints a one-time password. Anna signs in at `https://<host>/login` and
   adds her colleagues at `https://<host>/people`.

## Pages

- `/signin` (`/login` redirects there): email and password; at first sign-in,
  the person chooses their own password. An engineer whose name isn't on the
  job sheets picks it once on that device. With logins not set up, the same page
  is the demo's choice of name.
- `/people` (admins, in the sidebar): add a person and get their one-time
  password, change roles, give a new one-time password, remove people.
- Every screen shows who is signed in and a Sign out link. The menu follows the
  role: engineers get New job and My jobs, managers the office screens, admins
  also People. A session that ends (signed out elsewhere, removed, role changed)
  is noticed on the next page.

The one-file demo (`docs/index.html`) simulates logins in the browser, with
one-click demo accounts (password `demo`), so the flow can be tried without a server.

Engineers are still linked to the job sheets' technician list by name
(`/api/meta` technicians). A company's own technicians come with its pilot
data; until then, an engineer whose name isn't on the list picks it once.

## Limits

- Supabase limits sign-ins per IP address (by default 30 in 5 minutes). All
  sign-ins come from our server, so they share that limit; it is plenty for a
  pilot and can be raised in Authentication, Rate Limits.
- A role change or a removed person takes effect within 30 seconds on every
  server instance. A removed person's existing session also ends then.
