-- Personal logins (app/auth.py). The person signs in with Supabase Auth
-- (auth.users, same project); this table says which company they belong to and
-- what they may do there. One person, one company.
create table if not exists members (
    user_id              uuid primary key,          -- auth.users.id
    company_id           text not null references companies,
    email                text not null unique,
    name                 text not null,
    role                 text not null check (role in ('technician', 'manager', 'admin')),
    must_change_password boolean not null default true,
    created_at           timestamptz not null default now()
);
create index if not exists members_company_idx on members (company_id);

-- Read by the app as the owner, before it knows the company. wo_app and the
-- REST API get nothing.
alter table members enable row level security;

-- Who did what: the person behind each job (null for the demo and key logins).
alter table jobs add column if not exists created_by uuid;
