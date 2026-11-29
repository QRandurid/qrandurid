-- QRANDURID: ONE-OFF LAUNCH RESET 2026-11-29. RUN THIS ENTIRE FILE AS OWNER.
-- Never include this script in normal schema activation or automatic startup.
-- Accounts, authentication sessions and voucher spending remain unchanged.
begin;
set local lock_timeout = '5s';
set local statement_timeout = '60s';

do $preflight$
declare owner_id oid;
begin
  if current_user in ('anon', 'authenticated') then
    raise exception 'DATABASE_OWNER_REQUIRED: run in Supabase SQL Editor as the project owner';
  end if;
  if to_regprocedure('public.qrandurid_claim_visit(text,double precision,double precision)') is null
     or to_regclass('public.qrandurid_progress') is null
     or to_regclass('auth.users') is null then
    raise exception 'APPLY_PRODUCTION_MIGRATION_FIRST: run the complete supabase/activate-community.sql before this reset';
  end if;
  select relowner into owner_id from pg_class where oid = 'public.qrandurid_progress'::regclass;
  if not pg_has_role(current_user, owner_id, 'USAGE') then
    raise exception 'DATABASE_OWNER_REQUIRED: progress table owner privileges are required';
  end if;
  perform pg_advisory_xact_lock(hashtextextended('qrandurid:20261129_launch', 0));
end;
$preflight$;

-- Use the same auth -> progress lock order as account deletion. Trigger DDL
-- needs ACCESS EXCLUSIVE anyway; acquire it up front to avoid lock upgrades.
lock table auth.users in share mode;
lock table public.qrandurid_progress in access exclusive mode;

create schema if not exists qrandurid_admin;
revoke all on schema qrandurid_admin from public, anon, authenticated;
create table if not exists qrandurid_admin.operations (
  operation_id text primary key,
  applied_at timestamptz not null default now(),
  players_reset bigint not null
);
create table if not exists qrandurid_admin.progress_backups (
  operation_id text not null references qrandurid_admin.operations(operation_id),
  user_id uuid not null references auth.users(id) on delete cascade,
  progress jsonb not null,
  version bigint not null,
  updated_at timestamptz not null,
  primary key (operation_id, user_id)
);
alter table qrandurid_admin.operations enable row level security;
alter table qrandurid_admin.progress_backups enable row level security;
revoke all on qrandurid_admin.operations from public, anon, authenticated;
revoke all on qrandurid_admin.progress_backups from public, anon, authenticated;

-- Reinstall the canonical starter/progress guard in this same transaction.
-- Authenticated clients may change preferences but cannot restore old gameplay.
create or replace function public.qrandurid_initial_progress()
returns jsonb language sql immutable set search_path = '' as $$
  select '{"schemaVersion":1,"username":"Mängija","totalXp":0,"weeklyXp":0,"scanned":[],"claimed":[],"skins":["s1","s5"],"songs":["m1"],"frames":["f1","f2"],"equippedSkin":"s1","equippedSong":"m1","equippedFrame":"f1","musicMuted":false}'::jsonb;
$$;
revoke all on function public.qrandurid_initial_progress() from public, anon;
grant execute on function public.qrandurid_initial_progress() to authenticated;

-- This trigger intentionally runs with the invoker's privileges. Direct client
-- writes run as authenticated; owner-defined RPCs run as their trusted owner.
-- No caller-controlled flag is used to authorize gameplay mutations.
create or replace function public.qrandurid_guard_progress()
returns trigger language plpgsql set search_path = '' as $$
declare
  requested jsonb := new.progress;
  pair text[];
  selected text;
begin
  if current_user not in ('anon', 'authenticated') then
    if tg_op = 'INSERT' then new.progress := public.qrandurid_initial_progress() || new.progress; end if;
    return new;
  end if;
  if new.user_id is distinct from auth.uid() then
    raise exception 'ACCOUNT_FORBIDDEN' using errcode = '42501';
  end if;
  if tg_op = 'INSERT' then
    new.progress := public.qrandurid_initial_progress();
    new.version := 1;
  else
    new.progress := old.progress;
    new.version := old.version + 1;
  end if;
  -- Only profile preferences cross the client write boundary. Inventory, visits,
  -- opened cards and points remain the server's saved values.
  if jsonb_typeof(requested->'username') = 'string' and btrim(requested->>'username') <> '' then
    new.progress := jsonb_set(new.progress, '{username}', to_jsonb(left(regexp_replace(btrim(requested->>'username'), '[[:cntrl:]]', '', 'g'), 20)));
  end if;
  foreach pair slice 1 in array array[
    ['equippedSkin','skins'], ['equippedSong','songs'], ['equippedFrame','frames']
  ] loop
    selected := requested->>pair[1];
    if pair[1] = 'equippedFrame' and requested->pair[1] = 'null'::jsonb then
      new.progress := jsonb_set(new.progress, array[pair[1]], 'null'::jsonb);
    elsif selected is not null and (new.progress->pair[2]) ? selected then
      new.progress := jsonb_set(new.progress, array[pair[1]], to_jsonb(selected));
    end if;
  end loop;
  if jsonb_typeof(requested->'musicMuted') = 'boolean' then
    new.progress := jsonb_set(new.progress, '{musicMuted}', requested->'musicMuted');
  end if;
  return new;
end;
$$;
revoke all on function public.qrandurid_guard_progress() from public, anon, authenticated;
drop trigger if exists qrandurid_guard_progress on public.qrandurid_progress;
create trigger qrandurid_guard_progress before insert or update on public.qrandurid_progress
  for each row execute function public.qrandurid_guard_progress();


-- A temporary result survives COMMIT only in this SQL Editor connection.
-- It holds counts, never account data; the final SELECT is the visible result.
drop table if exists pg_temp.qrandurid_launch_reset_result;
create temporary table qrandurid_launch_reset_result (
  players_reset bigint not null,
  already_applied boolean not null
) on commit preserve rows;

do $reset$
declare
  operation constant text := '20261129_launch';
  affected bigint;
  starter jsonb := public.qrandurid_initial_progress();
begin
  select players_reset into affected from qrandurid_admin.operations where operation_id = operation;
  if found then
    insert into pg_temp.qrandurid_launch_reset_result values (affected, true);
    return;
  end if;
  -- Auth and progress remain locked until backup and reset commit together.
  insert into qrandurid_admin.operations(operation_id, players_reset) values (operation, 0);
  insert into qrandurid_admin.progress_backups(operation_id, user_id, progress, version, updated_at)
    select operation, p.user_id, p.progress, p.version, p.updated_at
    from public.qrandurid_progress p;
  update public.qrandurid_progress p set
    progress = starter || jsonb_build_object(
      'username', case when jsonb_typeof(p.progress->'username') = 'string'
                           and btrim(p.progress->>'username') <> ''
                      then p.progress->'username' else starter->'username' end,
      'musicMuted', case when jsonb_typeof(p.progress->'musicMuted') = 'boolean'
                        then p.progress->'musicMuted' else starter->'musicMuted' end),
    version = p.version + 1,
    updated_at = now();
  get diagnostics affected = row_count;
  update qrandurid_admin.operations set players_reset = affected where operation_id = operation;
  insert into pg_temp.qrandurid_launch_reset_result values (affected, false);
end;
$reset$;
commit;

select players_reset, already_applied from pg_temp.qrandurid_launch_reset_result;
