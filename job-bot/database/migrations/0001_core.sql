-- Initial Supabase PostgreSQL schema for shared jobs and private user data.
-- Apply only to a new project. This migration is additive and enables RLS before granting access.
create extension if not exists pgcrypto;

create table public.user_profiles (
    user_id uuid primary key references auth.users(id) on delete cascade,
    display_name text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table public.search_profiles (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    name text not null check (length(trim(name)) between 1 and 100),
    target_titles text[] not null default '{}',
    required_skills text[] not null default '{}',
    preferred_skills text[] not null default '{}',
    excluded_keywords text[] not null default '{}',
    locations text[] not null default '{}',
    work_modes text[] not null default '{}',
    employment_types text[] not null default '{}',
    preferred_companies text[] not null default '{}',
    excluded_companies text[] not null default '{}',
    min_experience numeric(4,1) check (min_experience is null or min_experience >= 0),
    max_experience numeric(4,1) check (max_experience is null or max_experience >= 0),
    min_salary numeric(12,2) check (min_salary is null or min_salary >= 0),
    max_salary numeric(12,2) check (max_salary is null or max_salary >= 0),
    salary_currency text,
    max_age_days integer check (max_age_days is null or max_age_days between 1 and 365),
    min_score smallint not null default 0 check (min_score between 0 and 100),
    active boolean not null default true,
    config_version integer not null default 1 check (config_version > 0),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (id, user_id),
    check (min_experience is null or max_experience is null or min_experience <= max_experience),
    check (min_salary is null or max_salary is null or min_salary <= max_salary),
    check (cardinality(target_titles) <= 10),
    check (cardinality(required_skills) <= 20),
    check (cardinality(preferred_skills) <= 20),
    check (cardinality(work_modes) <= 4)
);
create index search_profiles_active_user_idx on public.search_profiles(user_id) where active;

create or replace function public.enforce_active_profile_limit() returns trigger
language plpgsql security definer set search_path = '' as $$
declare active_count integer;
begin
    perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(new.user_id::text, 0));
    if new.active then
        select count(*) into active_count from public.search_profiles
        where user_id = new.user_id and active and id is distinct from new.id;
        if active_count >= 3 then
            raise exception using errcode = '23514', message = 'a user may have at most three active search profiles';
        end if;
    end if;
    return new;
end;
$$;
revoke all on function public.enforce_active_profile_limit() from public, anon, authenticated;
create trigger search_profiles_active_limit before insert or update of user_id, active on public.search_profiles
    for each row execute function public.enforce_active_profile_limit();

create table public.jobs (
    id uuid primary key default gen_random_uuid(),
    canonical_url text not null unique,
    title text not null,
    company text not null,
    location text not null default 'Unknown',
    country text,
    description text,
    work_mode text not null default 'unknown' check (work_mode in ('unknown','remote','hybrid','onsite')),
    employment_type text,
    min_experience numeric(4,1) check (min_experience is null or min_experience >= 0),
    max_experience numeric(4,1) check (max_experience is null or max_experience >= 0),
    skills text[] not null default '{}',
    salary_text text,
    salary_min numeric(12,2),
    salary_max numeric(12,2),
    salary_currency text,
    salary_period text,
    posted_at timestamptz,
    first_discovered_at timestamptz not null default now(),
    last_observed_at timestamptz not null default now(),
    last_verified_at timestamptz,
    source_confidence numeric(3,2) check (source_confidence is null or source_confidence between 0 and 1),
    status text not null default 'unknown' check (status in ('active','possibly_stale','closed','unknown')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    check (min_experience is null or max_experience is null or min_experience <= max_experience),
    check (salary_min is null or salary_max is null or salary_min <= salary_max)
);
create index jobs_posted_at_idx on public.jobs(posted_at desc nulls last);
create index jobs_active_posted_idx on public.jobs(posted_at desc) where status = 'active';
create index jobs_title_search_idx on public.jobs using gin (to_tsvector('simple', title || ' ' || company));

create table public.job_occurrences (
    id uuid primary key default gen_random_uuid(),
    job_id uuid not null references public.jobs(id) on delete cascade,
    source_id text not null,
    source_key text not null unique,
    external_id text,
    original_url text not null,
    source_posted_at timestamptz,
    first_seen_at timestamptz not null default now(),
    last_seen_at timestamptz not null default now()
);
create index job_occurrences_job_idx on public.job_occurrences(job_id);

create table public.job_matches (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    profile_id uuid not null references public.search_profiles(id) on delete cascade,
    job_id uuid not null references public.jobs(id) on delete cascade,
    score smallint not null check (score between 0 and 100),
    reasons jsonb not null default '[]'::jsonb check (jsonb_typeof(reasons) = 'array'),
    algorithm_version text not null,
    profile_config_version integer not null,
    notification_eligible boolean not null default false,
    matched_at timestamptz not null default now(),
    unique(profile_id, job_id),
    foreign key (profile_id, user_id) references public.search_profiles(id, user_id) on delete cascade
);
create index job_matches_user_recent_idx on public.job_matches(user_id, matched_at desc);
create index job_matches_profile_score_idx on public.job_matches(profile_id, score desc, matched_at desc);

create table public.saved_jobs (
    user_id uuid not null references auth.users(id) on delete cascade,
    job_id uuid not null references public.jobs(id) on delete cascade,
    created_at timestamptz not null default now(),
    primary key (user_id, job_id)
);

create table public.applications (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    job_id uuid not null references public.jobs(id) on delete restrict,
    status text not null default 'applied' check (status in ('saved','applied','interviewing','offer','rejected','withdrawn')),
    applied_at timestamptz,
    notes text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique(user_id, job_id)
);
create index applications_user_updated_idx on public.applications(user_id, updated_at desc);

create table public.notification_preferences (
    user_id uuid primary key references auth.users(id) on delete cascade,
    enabled boolean not null default true,
    frequency text not null default 'daily' check (frequency in ('instant','daily','weekly','off')),
    delivery_time time not null default '09:00',
    timezone text not null default 'UTC',
    minimum_score smallint not null default 0 check (minimum_score between 0 and 100),
    max_jobs_per_digest smallint not null default 20 check (max_jobs_per_digest between 1 and 100),
    quiet_start time,
    quiet_end time,
    paused_until timestamptz,
    updated_at timestamptz not null default now()
);

create table public.notification_batches (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    idempotency_key text not null unique,
    status text not null default 'pending' check (status in ('pending','claimed','accepted','failed','cancelled')),
    attempt_count smallint not null default 0 check (attempt_count >= 0),
    next_attempt_at timestamptz not null default now(),
    lease_until timestamptz,
    provider_message_id text,
    last_error text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table public.notification_outbox (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    profile_id uuid references public.search_profiles(id) on delete set null,
    batch_id uuid references public.notification_batches(id) on delete set null,
    idempotency_key text not null unique,
    payload jsonb not null,
    status text not null default 'pending' check (status in ('pending','claimed','accepted','delivered','failed','suppressed','cancelled')),
    attempt_count smallint not null default 0 check (attempt_count >= 0),
    next_attempt_at timestamptz not null default now(),
    lease_until timestamptz,
    provider_message_id text,
    last_error text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index notification_outbox_claim_idx on public.notification_outbox(next_attempt_at, created_at)
    where status in ('pending','claimed');

create table public.notification_deliveries (
    id uuid primary key default gen_random_uuid(),
    outbox_id uuid not null references public.notification_outbox(id) on delete cascade,
    provider text not null,
    provider_message_id text,
    state text not null check (state in ('accepted','delivered','bounced','complained','failed')),
    occurred_at timestamptz not null default now(),
    details jsonb not null default '{}'::jsonb
);
create index notification_deliveries_outbox_idx on public.notification_deliveries(outbox_id, occurred_at desc);

create table public.collection_runs (
    id uuid primary key default gen_random_uuid(),
    task_type text not null,
    status text not null check (status in ('running','succeeded','partial','failed')),
    started_at timestamptz not null default now(),
    finished_at timestamptz,
    metrics jsonb not null default '{}'::jsonb,
    error_category text
);

create table public.matching_runs (
    id uuid primary key default gen_random_uuid(),
    collection_run_id uuid references public.collection_runs(id) on delete set null,
    status text not null check (status in ('running','succeeded','failed')),
    profile_count integer not null default 0 check (profile_count >= 0),
    job_count integer not null default 0 check (job_count >= 0),
    match_count integer not null default 0 check (match_count >= 0),
    error_category text,
    started_at timestamptz not null default now(),
    finished_at timestamptz
);
create index matching_runs_recent_idx on public.matching_runs(started_at desc);

create table public.profile_matching_state (
    profile_id uuid primary key references public.search_profiles(id) on delete cascade,
    config_version integer not null check (config_version > 0),
    cursor_at timestamptz,
    cursor_job_id uuid,
    updated_at timestamptz not null default now(),
    check ((cursor_at is null) = (cursor_job_id is null))
);

create table public.source_queries (
    id text primary key,
    source_id text not null,
    parameters jsonb not null,
    priority integer not null default 0,
    last_success_at timestamptz,
    next_eligible_at timestamptz not null default now(),
    failure_count integer not null default 0 check (failure_count >= 0),
    rate_limited_until timestamptz,
    disabled_until timestamptz,
    updated_at timestamptz not null default now()
);
create index source_queries_due_idx on public.source_queries(source_id, next_eligible_at, priority desc)
    where disabled_until is null;

-- A composite reference prevents a bug in worker code from associating a match with another user's profile.
alter table public.user_profiles enable row level security;
alter table public.search_profiles enable row level security;
alter table public.jobs enable row level security;
alter table public.job_occurrences enable row level security;
alter table public.job_matches enable row level security;
alter table public.matching_runs enable row level security;
alter table public.profile_matching_state enable row level security;
alter table public.saved_jobs enable row level security;
alter table public.applications enable row level security;
alter table public.notification_preferences enable row level security;
alter table public.notification_batches enable row level security;
alter table public.notification_outbox enable row level security;
alter table public.notification_deliveries enable row level security;
alter table public.collection_runs enable row level security;
alter table public.source_queries enable row level security;

create policy user_profile_owner on public.user_profiles for all to authenticated
    using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy search_profile_owner on public.search_profiles for all to authenticated
    using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy jobs_authenticated_read on public.jobs for select to authenticated using (true);
create policy job_occurrences_authenticated_read on public.job_occurrences for select to authenticated using (true);
create policy job_matches_owner on public.job_matches for select to authenticated
    using (user_id = (select auth.uid()));
create policy saved_jobs_owner on public.saved_jobs for all to authenticated
    using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy applications_owner on public.applications for all to authenticated
    using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy notification_preferences_owner on public.notification_preferences for all to authenticated
    using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy notification_outbox_owner_read on public.notification_outbox for select to authenticated
    using (user_id = (select auth.uid()));
create policy notification_deliveries_owner_read on public.notification_deliveries for select to authenticated
    using (exists (select 1 from public.notification_outbox o
                   where o.id = notification_deliveries.outbox_id and o.user_id = (select auth.uid())));

-- Catalog writes and all worker coordination are reserved for trusted service-role processes.
revoke all on public.job_occurrences, public.collection_runs, public.matching_runs, public.profile_matching_state,
    public.source_queries
    from anon, authenticated;
revoke insert, update, delete on public.jobs from anon, authenticated;
revoke insert, update, delete on public.job_matches from anon, authenticated;
revoke insert, update, delete on public.notification_outbox from anon, authenticated;
revoke all on public.notification_batches from anon, authenticated;
revoke insert, update, delete on public.notification_deliveries from anon, authenticated;
grant select on public.jobs, public.job_occurrences to authenticated;
grant select, insert, update, delete on public.user_profiles, public.search_profiles,
    public.saved_jobs, public.applications, public.notification_preferences to authenticated;
grant select on public.job_matches, public.notification_outbox, public.notification_deliveries to authenticated;

-- Keep updated_at consistent for mutable user-facing rows.
create or replace function public.touch_updated_at() returns trigger language plpgsql as $$
begin
    new.updated_at = now();
    return new;
end;
$$;
create trigger user_profiles_touch before update on public.user_profiles
    for each row execute function public.touch_updated_at();

create or replace function public.bump_search_profile_config_version() returns trigger
language plpgsql as $$
begin
    if row(new.name, new.target_titles, new.required_skills, new.preferred_skills, new.excluded_keywords,
           new.locations, new.work_modes, new.employment_types, new.preferred_companies, new.excluded_companies,
           new.min_experience, new.max_experience, new.min_salary, new.max_salary, new.salary_currency,
           new.max_age_days, new.min_score, new.active)
       is distinct from
       row(old.name, old.target_titles, old.required_skills, old.preferred_skills, old.excluded_keywords,
           old.locations, old.work_modes, old.employment_types, old.preferred_companies, old.excluded_companies,
           old.min_experience, old.max_experience, old.min_salary, old.max_salary, old.salary_currency,
           old.max_age_days, old.min_score, old.active) then
        new.config_version = old.config_version + 1;
    else
        new.config_version = old.config_version;
    end if;
    return new;
end;
$$;
revoke all on function public.bump_search_profile_config_version() from public, anon, authenticated;
create trigger search_profiles_config_version before update on public.search_profiles
    for each row execute function public.bump_search_profile_config_version();

create or replace function public.sync_profile_matching_state() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
    insert into public.notification_preferences (user_id) values (new.user_id)
    on conflict (user_id) do nothing;
    insert into public.profile_matching_state (profile_id, config_version)
    values (new.id, new.config_version)
    on conflict (profile_id) do update set
        config_version = excluded.config_version,
        cursor_at = null,
        cursor_job_id = null,
        updated_at = pg_catalog.now()
    where public.profile_matching_state.config_version is distinct from excluded.config_version;
    delete from public.job_matches where profile_id = new.id;
    return new;
end;
$$;
revoke all on function public.sync_profile_matching_state() from public, anon, authenticated;
create trigger search_profiles_matching_state_insert after insert on public.search_profiles
    for each row execute function public.sync_profile_matching_state();
create trigger search_profiles_matching_state_update after update on public.search_profiles
    for each row when (old.config_version is distinct from new.config_version)
    execute function public.sync_profile_matching_state();

create trigger search_profiles_touch before update on public.search_profiles
    for each row execute function public.touch_updated_at();
create trigger applications_touch before update on public.applications
    for each row execute function public.touch_updated_at();
create trigger notification_preferences_touch before update on public.notification_preferences
    for each row execute function public.touch_updated_at();
create trigger notification_batches_touch before update on public.notification_batches
    for each row execute function public.touch_updated_at();
