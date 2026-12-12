-- Pilot storage: jobs, per-site settings, photo records and the AI spend meter.
-- Applied by `python -m scripts.migrate` (needs DATABASE_URL). Safe to run twice.
--
-- A job is kept whole as JSON (the same shape the app already uses), with the
-- fields we filter on copied into columns. Photos themselves live in Supabase
-- Storage; this table only records where.

create table if not exists jobs (
    job_id        text primary key,
    site_id       text not null,
    plant_id      text not null,
    technician_id text not null,
    status        text not null,
    created_at    timestamptz not null,
    updated_at    timestamptz not null default now(),
    data          jsonb not null
);
create index if not exists jobs_site_idx on jobs (site_id);
create index if not exists jobs_plant_idx on jobs (plant_id);
create index if not exists jobs_created_idx on jobs (created_at desc);

-- Job numbers N-2001, N-2002, ...: two server instances never get the same one.
create sequence if not exists job_number_seq start 2001;

create table if not exists site_settings (
    site_id    text primary key,
    data       jsonb not null,
    updated_at timestamptz not null default now()
);

create table if not exists photos (
    photo_id     text primary key,
    job_id       text not null,
    content_type text not null,
    bytes        integer not null,
    object_path  text not null,          -- path inside the storage bucket
    created_at   timestamptz not null default now()
);
create index if not exists photos_job_idx on photos (job_id);

-- Paid AI calls per day, shared by every instance (the daily budget).
create table if not exists ai_spend (
    day date primary key,
    sek numeric(12, 4) not null default 0
);

-- Supabase publishes every table in `public` through its REST API with the
-- anon key. The app talks to Postgres directly as the owner, so switch on row
-- level security with no policies: the REST API then sees nothing.
alter table jobs          enable row level security;
alter table site_settings enable row level security;
alter table photos        enable row level security;
alter table ai_spend      enable row level security;
