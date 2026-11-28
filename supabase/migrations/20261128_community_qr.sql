-- Apply after schema.sql as the database owner. This migration is repeatable.
begin;
create table if not exists public.qrandurid_qr_places (id text primary key);
alter table public.qrandurid_qr_places enable row level security;
revoke all on public.qrandurid_qr_places from public, anon, authenticated;

create table if not exists public.qrandurid_qr_codes (
  token_hash text primary key check (token_hash ~ '^[0-9a-f]{64}$'),
  batch text not null,
  label text not null,
  redeemed_at timestamptz,
  redeemed_by uuid references auth.users(id) on delete set null,
  places text[] check (places is null or cardinality(places) = 5),
  check ((redeemed_at is null and places is null) or (redeemed_at is not null and places is not null))
);
alter table public.qrandurid_qr_codes enable row level security;
revoke all on public.qrandurid_qr_codes from public, anon, authenticated;

create or replace function public.qrandurid_redeem_qr(token text)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  player uuid := auth.uid();
  code public.qrandurid_qr_codes%rowtype;
  saved public.qrandurid_progress%rowtype;
  selected text[];
  scanned jsonb;
  replayed boolean := false;
begin
  if player is null then raise exception 'QR_LOGIN_REQUIRED' using errcode = 'P0001'; end if;
  if token is null or token !~ '^[0-9a-f]{64}$' then
    raise exception 'QR_INVALID' using errcode = 'P0001';
  end if;
  -- This lock serializes all redeemers of this exact code. The spend and save
  -- commit together, so neither a race nor a lost response can grant it twice.
  select * into code from public.qrandurid_qr_codes
    where token_hash = pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to(token, 'UTF8')), 'hex')
    for update;
  if not found then raise exception 'QR_INVALID' using errcode = 'P0001'; end if;
  if code.redeemed_at is not null then
    if code.redeemed_by is distinct from player then
      raise exception 'QR_ALREADY_USED' using errcode = 'P0001';
    end if;
    -- Same owner may recover the original receipt after a lost connection.
    -- No new choices, XP, version increment or grants on a replay.
    select * into saved from public.qrandurid_progress where user_id = player;
    return jsonb_build_object('places', code.places, 'progress', saved.progress, 'replayed', true);
  end if;
  insert into public.qrandurid_progress(user_id, progress)
    values (player, '{"scanned":[]}'::jsonb) on conflict (user_id) do nothing;
  select * into saved from public.qrandurid_progress where user_id = player for update;
  scanned := case when jsonb_typeof(saved.progress->'scanned') = 'array'
    then saved.progress->'scanned' else '[]'::jsonb end;
  select array_agg(chosen.id) into selected from (
    select p.id from public.qrandurid_qr_places p
    order by (scanned ? p.id) asc, random() limit 5
  ) chosen;
  if coalesce(cardinality(selected), 0) <> 5 then
    raise exception 'QR_CATALOG_NOT_READY' using errcode = 'P0001';
  end if;
  update public.qrandurid_progress
    set progress = jsonb_set(saved.progress, '{scanned}',
      (select jsonb_agg(distinct item) from (
        select jsonb_array_elements_text(scanned) as item
        union select unnest(selected)
      ) unlocked)), version = version + 1
    where user_id = player returning * into saved;
  update public.qrandurid_qr_codes set redeemed_at = now(), redeemed_by = player, places = selected
    where token_hash = code.token_hash;
  return jsonb_build_object('places', selected, 'progress', saved.progress, 'replayed', replayed);
end;
$$;
revoke all on function public.qrandurid_redeem_qr(text) from public, anon;
grant execute on function public.qrandurid_redeem_qr(text) to authenticated;

-- Deliberately exposes only gameplay profile fields, never email or sessions.
-- Existing progress is client-reported; this is not an anti-cheat score service.
create or replace function public.qrandurid_leaderboard()
returns table(user_id uuid, username text, total_xp bigint, cards bigint,
              skin text, frame text, song text)
language sql stable security definer set search_path = '' as $$
  select p.user_id,
    left(coalesce(nullif(btrim(p.progress->>'username'), ''), 'Mängija'), 20),
    case when jsonb_typeof(p.progress->'totalXp') = 'number'
      then least(1000000000::numeric, greatest(0::numeric, (p.progress->>'totalXp')::numeric))::bigint
      else 0::bigint end as total_xp,
    (select count(*) from public.qrandurid_qr_places c where (p.progress->'scanned') ? c.id),
    p.progress->>'equippedSkin', p.progress->>'equippedFrame', p.progress->>'equippedSong'
  from public.qrandurid_progress p
  join auth.users u on u.id = p.user_id
  order by total_xp desc, p.updated_at asc, p.user_id asc limit 30;
$$;
revoke all on function public.qrandurid_leaderboard() from public;
grant execute on function public.qrandurid_leaderboard() to anon, authenticated;
insert into public.qrandurid_qr_places(id) values
('oldtown'),
('pirita'),
('viru'),
('kadriorg'),
('telliskivi'),
('linnahall'),
('noblessner'),
('lennusadam'),
('kohtuotsa'),
('patkuli'),
('russalka'),
('lauluvaljak'),
('glehn'),
('stroomi'),
('paljassaare'),
('vabaduse'),
('baltijaam'),
('rotermann'),
('solaris'),
('tammsaare'),
('ulemiste'),
('kristiine'),
('rocca'),
('nautica'),
('reidi'),
('hirvepark'),
('toompark'),
('paepark'),
('politseipark'),
('teletorn'),
('kumu'),
('kadrioruloss'),
('kadriorustaadion'),
('kalamajapark'),
('kalarand'),
('krulli'),
('arsenal'),
('depoo'),
('viruvaravad'),
('niguliste'),
('piiskopiaed'),
('piritaklooster'),
('piritasport'),
('botaanikaaed'),
('jarvemets'),
('nommeturg'),
('hiiustaadion'),
('tondirabapark'),
('kakumaesadam'),
('pikakari')
on conflict do nothing;
commit;
