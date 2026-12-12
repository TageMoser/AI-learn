-- One database, many companies: every row carries company_id, and Postgres
-- itself refuses to show or change another company's rows.
--
-- How it is enforced: the app connects as the owner (postgres) but runs every
-- query inside a transaction that first does
--     set local role wo_app;  select set_config('app.company_id', '<id>', true);
-- wo_app has no BYPASSRLS, so the policies below apply to it. Only the key
-- lookup in `companies` and migrations run as the owner.
--
-- Rows that exist from before (the demo) are given to the 'demo' company.

-- ------------------------------------------------------------- companies
create table if not exists companies (
    company_id  text primary key check (company_id ~ '^[a-z0-9][a-z0-9_-]{1,39}$'),
    name        text not null,
    key_hash    text unique,                 -- sha256 of the access key; the key itself is never stored
    created_at  timestamptz not null default now()
);
alter table companies enable row level security;     -- no policies: wo_app and the REST API see nothing
insert into companies (company_id, name) values ('demo', 'Demo') on conflict do nothing;

-- ---------------------------------------------------------- the app role
do $$ begin
    if not exists (select from pg_roles where rolname = 'wo_app') then
        create role wo_app nologin;
    end if;
end $$;
grant wo_app to current_user;                -- lets the owner `set role wo_app`
grant usage on schema public to wo_app;

-- ------------------------------------------------- company_id on every table
alter table jobs          add column if not exists company_id text not null default 'demo' references companies;
alter table site_settings add column if not exists company_id text not null default 'demo' references companies;
alter table photos        add column if not exists company_id text not null default 'demo' references companies;
alter table ai_spend      add column if not exists company_id text not null default 'demo' references companies;

-- New rows take the company of the transaction, so no insert can forget it.
alter table jobs          alter column company_id set default current_setting('app.company_id', true);
alter table site_settings alter column company_id set default current_setting('app.company_id', true);
alter table photos        alter column company_id set default current_setting('app.company_id', true);
alter table ai_spend      alter column company_id set default current_setting('app.company_id', true);

-- Keys are per company: two companies can both have a job N-1001 or a site S01.
alter table jobs          drop constraint if exists jobs_pkey;
alter table jobs          add primary key (company_id, job_id);
alter table site_settings drop constraint if exists site_settings_pkey;
alter table site_settings add primary key (company_id, site_id);
alter table photos        drop constraint if exists photos_pkey;
alter table photos        add primary key (company_id, photo_id);
alter table ai_spend      drop constraint if exists ai_spend_pkey;
alter table ai_spend      add primary key (company_id, day);

drop index if exists jobs_site_idx;
drop index if exists jobs_plant_idx;
drop index if exists jobs_created_idx;
drop index if exists photos_job_idx;
create index if not exists jobs_company_site_idx    on jobs (company_id, site_id);
create index if not exists jobs_company_plant_idx   on jobs (company_id, plant_id);
create index if not exists jobs_company_created_idx on jobs (company_id, created_at desc);
create index if not exists photos_company_job_idx   on photos (company_id, job_id);

-- ---------------------------------------------------------------- policies
grant select, insert, update, delete on jobs, site_settings, photos, ai_spend to wo_app;
grant usage, select, update on sequence job_number_seq to wo_app;

drop policy if exists own_company on jobs;
drop policy if exists own_company on site_settings;
drop policy if exists own_company on photos;
drop policy if exists own_company on ai_spend;
create policy own_company on jobs          for all to wo_app
    using (company_id = current_setting('app.company_id', true))
    with check (company_id = current_setting('app.company_id', true));
create policy own_company on site_settings for all to wo_app
    using (company_id = current_setting('app.company_id', true))
    with check (company_id = current_setting('app.company_id', true));
create policy own_company on photos        for all to wo_app
    using (company_id = current_setting('app.company_id', true))
    with check (company_id = current_setting('app.company_id', true));
create policy own_company on ai_spend      for all to wo_app
    using (company_id = current_setting('app.company_id', true))
    with check (company_id = current_setting('app.company_id', true));
