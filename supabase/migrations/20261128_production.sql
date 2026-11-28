-- Apply after the community QR migration, as the database owner.
-- Additive and repeatable: existing accounts, progress and spent vouchers stay intact.
begin;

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

alter table public.qrandurid_qr_places add column if not exists latitude double precision;
alter table public.qrandurid_qr_places add column if not exists longitude double precision;
alter table public.qrandurid_qr_places add column if not exists xp integer;

create table if not exists public.qrandurid_cosmetic_catalog (
  type text not null check (type in ('skin','song','frame')),
  id text not null,
  rarity text not null check (rarity in ('COMMON','RARE','EPIC','LEGENDARY','SECRET')),
  unlock_visits integer check (unlock_visits > 0),
  unlock_place text references public.qrandurid_qr_places(id),
  primary key(type,id)
);
alter table public.qrandurid_cosmetic_catalog enable row level security;
revoke all on public.qrandurid_cosmetic_catalog from public, anon, authenticated;

insert into public.qrandurid_qr_places(id,latitude,longitude,xp) values
('oldtown',59.437,24.7453,100),
('pirita',59.4695,24.8327,250),
('viru',59.435,24.7536,500),
('kadriorg',59.4382,24.7915,180),
('telliskivi',59.4401,24.7292,200),
('linnahall',59.4468,24.7536,220),
('noblessner',59.4505,24.7352,300),
('lennusadam',59.4511,24.7385,280),
('kohtuotsa',59.4374,24.7394,240),
('patkuli',59.4382,24.739,220),
('russalka',59.4433,24.793,200),
('lauluvaljak',59.4447,24.8057,350),
('glehn',59.3872,24.658,320),
('stroomi',59.4465,24.6868,200),
('paljassaare',59.473,24.7315,450),
('vabaduse',59.433,24.7445,150),
('baltijaam',59.4411,24.7356,180),
('rotermann',59.4391,24.7555,200),
('solaris',59.4321,24.7508,150),
('tammsaare',59.4352,24.7509,120),
('ulemiste',59.423,24.7939,200),
('kristiine',59.4263,24.7236,180),
('rocca',59.4269,24.6508,220),
('nautica',59.4434,24.7615,160),
('reidi',59.4465,24.7807,200),
('hirvepark',59.4337,24.7365,160),
('toompark',59.4375,24.7337,180),
('paepark',59.4312,24.8143,200),
('politseipark',59.4331,24.7664,140),
('teletorn',59.4712,24.8871,350),
('kumu',59.4362,24.7966,300),
('kadrioruloss',59.4386,24.7905,320),
('kadriorustaadion',59.4327,24.7917,130),
('kalamajapark',59.4502,24.7302,190),
('kalarand',59.4483,24.7505,210),
('krulli',59.4474,24.7212,200),
('arsenal',59.4517,24.7095,140),
('depoo',59.4415,24.731,150),
('viruvaravad',59.4366,24.75,150),
('niguliste',59.4363,24.7413,150),
('piiskopiaed',59.4372,24.7363,280),
('piritaklooster',59.4669,24.8357,450),
('piritasport',59.4632,24.8509,220),
('botaanikaaed',59.471,24.8782,300),
('jarvemets',59.3976,24.7246,140),
('nommeturg',59.3869,24.6849,150),
('hiiustaadion',59.384,24.6629,140),
('tondirabapark',59.4418,24.8485,200),
('kakumaesadam',59.4508,24.6093,320),
('pikakari',59.4617,24.7323,220)
on conflict(id) do update set latitude=excluded.latitude,longitude=excluded.longitude,xp=excluded.xp;

insert into public.qrandurid_cosmetic_catalog(type,id,rarity,unlock_visits,unlock_place) values
('skin','s1','COMMON',null,null),
('skin','s2','COMMON',null,null),
('skin','s3','COMMON',null,null),
('skin','s4','COMMON',null,null),
('skin','s5','RARE',null,null),
('skin','s6','RARE',null,null),
('skin','s7','RARE',null,null),
('skin','s8','EPIC',null,null),
('skin','s9','EPIC',null,null),
('skin','s10','LEGENDARY',null,null),
('skin','s11','COMMON',null,null),
('skin','s12','COMMON',null,null),
('skin','s13','COMMON',null,null),
('skin','s14','RARE',null,null),
('skin','s15','RARE',null,null),
('skin','s16','RARE',null,null),
('skin','s17','RARE',null,null),
('skin','s18','EPIC',null,null),
('skin','s19','EPIC',null,null),
('skin','s20','EPIC',null,null),
('skin','s21','EPIC',null,null),
('skin','s22','LEGENDARY',null,null),
('skin','s23','LEGENDARY',null,null),
('skin','s24','LEGENDARY',null,null),
('skin','s25','RARE',3,null),
('skin','s26','RARE',null,null),
('skin','s27','EPIC',5,null),
('skin','s28','EPIC',null,null),
('skin','s29','EPIC',10,null),
('skin','s30','LEGENDARY',null,null),
('skin','s31','SECRET',null,'tammsaare'),
('skin','s32','LEGENDARY',25,null),
('frame','f1','COMMON',null,null),
('frame','f2','COMMON',null,null),
('frame','f3','COMMON',null,null),
('frame','f4','RARE',null,null),
('frame','f5','RARE',null,null),
('frame','f6','RARE',null,null),
('frame','f7','EPIC',null,null),
('frame','f8','EPIC',null,null),
('frame','f9','EPIC',null,null),
('frame','f10','LEGENDARY',null,null),
('frame','f11','LEGENDARY',null,null),
('frame','f12','LEGENDARY',null,null),
('frame','f13','RARE',3,null),
('frame','f14','COMMON',1,null),
('frame','f15','RARE',null,null),
('frame','f16','EPIC',null,null),
('frame','f17','RARE',null,null),
('frame','f18','EPIC',5,null),
('frame','f19','LEGENDARY',10,null),
('frame','f20','COMMON',null,null),
('frame','f21','EPIC',null,null),
('frame','f22','RARE',null,null),
('frame','f23','LEGENDARY',25,null),
('frame','f24','SECRET',null,'tammsaare'),
('song','m1','COMMON',null,null),
('song','m2','COMMON',null,null),
('song','m3','COMMON',null,null),
('song','m4','COMMON',null,null),
('song','m5','COMMON',null,null),
('song','m6','COMMON',null,null),
('song','m7','COMMON',null,null),
('song','m8','COMMON',null,null),
('song','m9','COMMON',null,null),
('song','m10','COMMON',null,null),
('song','m11','COMMON',null,null),
('song','m12','COMMON',null,null),
('song','m13','RARE',null,null),
('song','m14','RARE',null,null),
('song','m15','RARE',null,null),
('song','m16','RARE',null,null),
('song','m17','RARE',null,null),
('song','m18','RARE',null,null),
('song','m19','RARE',null,null),
('song','m20','EPIC',null,null),
('song','m21','EPIC',null,null),
('song','m22','EPIC',null,null),
('song','m23','EPIC',null,null),
('song','m24','LEGENDARY',null,null),
('song','m25','LEGENDARY',null,null),
('song','m26','RARE',null,null),
('song','m27','EPIC',null,null),
('song','m28','EPIC',null,null),
('song','m29','RARE',null,null),
('song','m30','RARE',null,null),
('song','m31','EPIC',null,null),
('song','m32','RARE',null,null),
('song','m33','EPIC',null,null),
('song','m34','LEGENDARY',null,null),
('song','m35','RARE',null,null),
('song','m36','RARE',null,null),
('song','m37','COMMON',null,null),
('song','m38','COMMON',null,null),
('song','m39','COMMON',null,null),
('song','m40','RARE',null,null),
('song','m41','EPIC',null,null),
('song','m42','EPIC',null,null),
('song','m43','LEGENDARY',null,null),
('song','m44','EPIC',null,null),
('song','m45','RARE',null,null)
on conflict(type,id) do update set rarity=excluded.rarity,unlock_visits=excluded.unlock_visits,unlock_place=excluded.unlock_place;

create or replace function public.qrandurid_claim_visit(place_id text, latitude double precision, longitude double precision)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  player uuid := auth.uid();
  destination public.qrandurid_qr_places%rowtype;
  saved public.qrandurid_progress%rowtype;
  next_progress jsonb;
  claimed jsonb;
  distance_m double precision;
  roll double precision;
  reward_rarity text;
  reward_type text;
  reward public.qrandurid_cosmetic_catalog%rowtype;
  item public.qrandurid_cosmetic_catalog%rowtype;
  owned_key text;
  duplicate boolean := false;
  bonus integer := 0;
  unlocked jsonb := '[]'::jsonb;
  reward_result jsonb;
begin
  if player is null then raise exception 'VISIT_LOGIN_REQUIRED' using errcode = 'P0001'; end if;
  if not exists(select 1 from auth.users where id = player) then
    raise exception 'ACCOUNT_NOT_FOUND' using errcode = 'P0001';
  end if;
  if latitude is null or longitude is null or not (latitude between -90 and 90) or not (longitude between -180 and 180) then
    raise exception 'VISIT_INVALID_COORDINATES' using errcode = 'P0001';
  end if;
  select * into destination from public.qrandurid_qr_places where id = place_id;
  if not found or destination.latitude is null or destination.longitude is null or destination.xp is null then
    raise exception 'VISIT_PLACE_UNKNOWN' using errcode = 'P0001';
  end if;
  select * into saved from public.qrandurid_progress where user_id = player for update;
  if not found or not coalesce((saved.progress->'scanned') ? place_id, false) then
    raise exception 'VISIT_PLACE_LOCKED' using errcode = 'P0001';
  end if;
  if coalesce((saved.progress->'claimed') ? place_id, false) then
    return jsonb_build_object('progress', saved.progress, 'replayed', true, 'xp_gained', 0, 'reward', null, 'unlocked', '[]'::jsonb);
  end if;
  distance_m := 6371000 * 2 * asin(sqrt(least(1.0,
    power(sin(radians(latitude - destination.latitude) / 2), 2) +
    cos(radians(latitude)) * cos(radians(destination.latitude)) *
    power(sin(radians(longitude - destination.longitude) / 2), 2))));
  if distance_m > 50 then raise exception 'VISIT_TOO_FAR' using errcode = 'P0001'; end if;
  next_progress := public.qrandurid_initial_progress() || saved.progress;
  claimed := case when jsonb_typeof(next_progress->'claimed') = 'array' then next_progress->'claimed' else '[]'::jsonb end;
  claimed := claimed || to_jsonb(place_id);
  next_progress := jsonb_set(next_progress, '{claimed}', claimed);
  next_progress := jsonb_set(next_progress, '{totalXp}', to_jsonb(least(1000000000::numeric, greatest(0::numeric, case when jsonb_typeof(next_progress->'totalXp') = 'number' then (next_progress->>'totalXp')::numeric else 0::numeric end) + destination.xp)));
  -- Weekly totals are deliberately not advertised; the leaderboard ranks total XP.
  next_progress := jsonb_set(next_progress, '{weeklyXp}', '0'::jsonb);

  -- Guaranteed visit milestones, including the special Tammsaare collection.
  for item in select * from public.qrandurid_cosmetic_catalog c
    where (c.unlock_visits is not null and c.unlock_visits <= jsonb_array_length(claimed))
       or (c.unlock_place is not null and claimed ? c.unlock_place)
    order by c.type,c.id
  loop
    owned_key := case item.type when 'skin' then 'skins' when 'song' then 'songs' else 'frames' end;
    if not coalesce((next_progress->owned_key) ? item.id, false) then
      next_progress := jsonb_set(next_progress, array[owned_key], coalesce(next_progress->owned_key, '[]'::jsonb) || to_jsonb(item.id));
      unlocked := unlocked || jsonb_build_array(jsonb_build_object('type',item.type,'id',item.id));
    end if;
  end loop;

  -- One ordinary collectible per first visit. Duplicates give a bounded XP bonus.
  roll := random()*100;
  reward_rarity := case when roll < 50 then 'COMMON' when roll < 80 then 'RARE' when roll < 95 then 'EPIC' else 'LEGENDARY' end;
  reward_type := (array['skin','song','frame'])[1 + floor(random()*3)::integer];
  select * into reward from public.qrandurid_cosmetic_catalog c
    where c.type = reward_type and c.rarity = reward_rarity and c.unlock_visits is null and c.unlock_place is null
    order by random() limit 1;
  if found then
    owned_key := case reward.type when 'skin' then 'skins' when 'song' then 'songs' else 'frames' end;
    duplicate := coalesce((next_progress->owned_key) ? reward.id, false);
    if duplicate then
      bonus := case reward.rarity when 'COMMON' then 25 when 'RARE' then 50 when 'EPIC' then 100 else 200 end;
      next_progress := jsonb_set(next_progress, '{totalXp}', to_jsonb(least(1000000000::numeric, (next_progress->>'totalXp')::numeric + bonus)));
    else
      next_progress := jsonb_set(next_progress, array[owned_key], coalesce(next_progress->owned_key, '[]'::jsonb) || to_jsonb(reward.id));
    end if;
    reward_result := jsonb_build_object('type',reward.type,'id',reward.id,'duplicate',duplicate,'bonus',bonus);
  end if;
  update public.qrandurid_progress set progress = next_progress, version = version + 1
    where user_id = player returning * into saved;
  return jsonb_build_object('progress',saved.progress,'replayed',false,'xp_gained',destination.xp + bonus,'reward',reward_result,'unlocked',unlocked);
end;
$$;
revoke all on function public.qrandurid_claim_visit(text,double precision,double precision) from public, anon;
grant execute on function public.qrandurid_claim_visit(text,double precision,double precision) to authenticated;

-- A valid signed-in account may delete only itself. Deleting auth.users invokes
-- Supabase's auth-session/identity FKs plus the app's progress cascade. Vouchers
-- retain redeemed_at and lose their account link, so deletion cannot reset them.
create or replace function public.qrandurid_delete_account()
returns jsonb language plpgsql security definer set search_path = '' as $$
declare player uuid := auth.uid();
begin
  if player is null then raise exception 'ACCOUNT_LOGIN_REQUIRED' using errcode = 'P0001'; end if;
  delete from auth.users where id = player;
  return jsonb_build_object('deleted',true);
end;
$$;
revoke all on function public.qrandurid_delete_account() from public, anon;
grant execute on function public.qrandurid_delete_account() to authenticated;

commit;
