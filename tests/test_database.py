"""Run against a disposable PostgreSQL DB named qrandurid_test* only.

QRANDURID_TEST_DATABASE_URL=... python3 -m unittest discover -s tests -p test_database.py -v
Creates minimal local Supabase auth roles/functions; never contacts hosted Supabase.
"""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import unittest
import uuid

DSN = os.environ.get('QRANDURID_TEST_DATABASE_URL')


@unittest.skipUnless(DSN, 'Requires a disposable local PostgreSQL database')
class DatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        cls.psycopg = psycopg
        cls.connection = psycopg.connect(DSN, autocommit=True)
        if not cls.connection.info.dbname.startswith('qrandurid_test'):
            raise RuntimeError('Refusing to initialize a non-test database')
        cls.connection.execute('''
            create schema if not exists auth;
            do $$ begin
              if not exists(select 1 from pg_roles where rolname='anon') then create role anon; end if;
              if not exists(select 1 from pg_roles where rolname='authenticated') then create role authenticated; end if;
            end $$;
            create table if not exists auth.users(id uuid primary key, email text);
            create or replace function auth.uid() returns uuid language sql stable as
              $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
            create table if not exists auth.sessions(id uuid primary key, user_id uuid references auth.users(id) on delete cascade);
            create table if not exists auth.identities(id uuid primary key, user_id uuid references auth.users(id) on delete cascade);
            grant usage on schema auth to anon, authenticated;
            grant execute on function auth.uid() to anon, authenticated;
        ''')
        root = Path(__file__).resolve().parents[1]
        cls.connection.execute((root / 'supabase/schema.sql').read_text())
        cls.migration = (root / 'supabase/migrations/20261128_community_qr.sql').read_text()
        cls.connection.execute(cls.migration)
        cls.connection.execute(cls.migration)  # A second apply must preserve state.
        cls.release_migration = (root / 'supabase/migrations/20261128_production.sql').read_text()
        cls.connection.execute(cls.release_migration)
        cls.connection.execute(cls.release_migration)
        cls.reset_sql = (root / 'supabase/admin/reset-launch-20261129.sql').read_text()

    @classmethod
    def tearDownClass(cls):
        cls.connection.close()

    def setUp(self):
        if self.connection.execute("select to_regclass('qrandurid_admin.operations')").fetchone()[0]:
            self.connection.execute('truncate qrandurid_admin.progress_backups, qrandurid_admin.operations')
        self.connection.execute('truncate public.qrandurid_qr_codes, public.qrandurid_progress, auth.users cascade')
        self.one, self.two = uuid.uuid4(), uuid.uuid4()
        for user in [self.one, self.two]:
            self.connection.execute('insert into auth.users values (%s,%s)', (user, str(user)+'@private.test'))
        self.token = 'a' * 64
        self.connection.execute('insert into public.qrandurid_qr_codes(token_hash,batch,label) values (%s,%s,%s)',
                                (hashlib.sha256(self.token.encode()).hexdigest(), 'test', '01'))

    def rpc(self, user, token=None):
        with self.psycopg.connect(DSN) as conn:
            conn.execute('set local role authenticated')
            conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(user) if user else '',))
            return conn.execute('select public.qrandurid_redeem_qr(%s)', (token or self.token,)).fetchone()[0]

    def test_atomic_redemption_persists_five_unique_places_and_replay_is_idempotent(self):
        first = self.rpc(self.one)
        self.assertFalse(first['replayed'])
        self.assertEqual(len(set(first['places'])), 5)
        self.assertEqual(set(first['places']), set(first['progress']['scanned']))
        version = self.connection.execute('select version from public.qrandurid_progress').fetchone()[0]
        again = self.rpc(self.one)
        self.assertTrue(again['replayed'])
        self.assertEqual(first['places'], again['places'])
        self.assertEqual(version, self.connection.execute('select version from public.qrandurid_progress').fetchone()[0])
        with self.assertRaisesRegex(self.psycopg.Error, 'QR_ALREADY_USED'):
            self.rpc(self.two)

    def test_two_concurrent_players_have_exactly_one_winner(self):
        def redeem(user):
            try:
                return self.rpc(user)
            except self.psycopg.Error as exc:
                return str(exc)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = list(pool.map(redeem, [self.one, self.two]))
        self.assertEqual(sum(isinstance(r, dict) for r in results), 1)
        self.assertEqual(sum(isinstance(r, str) and 'QR_ALREADY_USED' in r for r in results), 1)
        self.assertEqual(self.connection.execute('select count(*) from public.qrandurid_progress').fetchone()[0], 1)

    def test_invalid_and_unauthenticated_requests_do_not_spend_code(self):
        for user, token, error in [(None, self.token, 'QR_LOGIN_REQUIRED'),
                                   (self.one, 'b'*64, 'QR_INVALID'), (self.one, 'bad', 'QR_INVALID')]:
            with self.assertRaisesRegex(self.psycopg.Error, error):
                self.rpc(user, token)
        self.assertIsNone(self.connection.execute('select redeemed_at from public.qrandurid_qr_codes').fetchone()[0])

    def test_deleting_account_never_reactivates_spent_code(self):
        self.rpc(self.one)
        self.connection.execute('delete from auth.users where id=%s', (self.one,))
        with self.assertRaisesRegex(self.psycopg.Error, 'QR_ALREADY_USED'):
            self.rpc(self.two)

    def test_unseen_places_preferred_and_other_progress_kept(self):
        known = [r[0] for r in self.connection.execute('select id from public.qrandurid_qr_places order by id limit 45')]
        progress = dict(scanned=known, totalXp=1234, username='Päris mängija', skins=['s5'])
        self.connection.execute('insert into public.qrandurid_progress(user_id,progress) values (%s,%s::jsonb)',
                                (self.one, json.dumps(progress)))
        result = self.rpc(self.one)
        self.assertTrue(set(result['places']).isdisjoint(known))
        self.assertEqual(len(result['progress']['scanned']), 50)
        self.assertEqual(result['progress']['totalXp'], 1234)
        self.assertEqual(result['progress']['skins'], ['s5'])

    def test_public_leaderboard_has_only_saved_real_accounts_and_no_private_fields(self):
        for user, points, name in [(self.one, 12, 'Esimene'), (self.two, 999, 'Teine')]:
            self.connection.execute('insert into public.qrandurid_progress(user_id,progress) values (%s,%s::jsonb)',
                                    (user, json.dumps(dict(username=name, totalXp=points, scanned=['oldtown']))))
        with self.psycopg.connect(DSN) as conn:
            conn.execute('set local role anon')
            rows = conn.execute('select * from public.qrandurid_leaderboard()').fetchall()
            self.assertEqual([r[1] for r in rows], ['Teine', 'Esimene'])
            self.assertNotIn('@private.test', str(rows))
            self.assertEqual(len(rows[0]), 7)
        with self.psycopg.connect(DSN) as conn:
            conn.execute('set local role anon')
            with self.assertRaises(self.psycopg.Error):conn.execute('select * from public.qrandurid_progress')
        for table in ['qrandurid_qr_codes', 'qrandurid_qr_places']:
            with self.psycopg.connect(DSN) as conn:
                conn.execute('set local role authenticated')
                with self.assertRaises(self.psycopg.Error):conn.execute('select * from public.'+table)

    def test_catalog_failure_rolls_back_consumption_and_progress(self):
        with self.connection.transaction(force_rollback=True):
            self.connection.execute('delete from public.qrandurid_cosmetic_catalog')
            self.connection.execute('delete from public.qrandurid_qr_places')
            # Separate savepoint is necessary to inspect state after the exception.
            try:
                with self.connection.transaction():
                    self.connection.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(self.one),))
                    self.connection.execute('select public.qrandurid_redeem_qr(%s)', (self.token,))
            except self.psycopg.Error as exc:
                self.assertIn('QR_CATALOG_NOT_READY', str(exc))
            else:self.fail('Expected an incomplete-catalog error')
            self.assertIsNone(self.connection.execute('select redeemed_at from public.qrandurid_qr_codes').fetchone()[0])
            self.assertEqual(self.connection.execute('select count(*) from public.qrandurid_progress').fetchone()[0], 0)


    def claim(self, user, place='oldtown', latitude=None, longitude=None):
        if latitude is None and longitude is None:
            latitude, longitude = self.connection.execute(
                'select latitude,longitude from public.qrandurid_qr_places where id=%s', (place,)).fetchone()
        with self.psycopg.connect(DSN) as conn:
            conn.execute('set local role authenticated')
            conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(user) if user else '',))
            return conn.execute('select public.qrandurid_claim_visit(%s,%s,%s)', (place, latitude, longitude)).fetchone()[0]

    def seed_progress(self, user, scanned):
        self.connection.execute('insert into public.qrandurid_progress(user_id,progress) values (%s,%s::jsonb)',
                                (user, json.dumps(dict(scanned=scanned))))

    def test_direct_client_writes_cannot_forge_points_inventory_or_open_places(self):
        payload = dict(username='Test player', totalXp=999999, weeklyXp=9999, scanned=['oldtown'],
                       claimed=['oldtown'], skins=['s32'], songs=['m45'], frames=['f24'], equippedSkin='s32')
        with self.psycopg.connect(DSN) as conn:
            conn.execute('set local role authenticated')
            conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(self.one),))
            result = conn.execute('insert into public.qrandurid_progress(user_id,progress) values (%s,%s::jsonb) returning progress',
                                  (self.one, json.dumps(payload))).fetchone()[0]
            self.assertEqual(result['totalXp'], 0)
            self.assertEqual(result['weeklyXp'], 0)
            self.assertEqual(result['scanned'], [])
            self.assertEqual(result['claimed'], [])
            self.assertEqual(result['skins'], ['s1','s5'])
            self.assertEqual(result['songs'], ['m1'])
            self.assertEqual(result['equippedSkin'], 's1')
            self.assertEqual(result['username'], 'Test player')
            payload.update(username='Changed', equippedSkin='s5', equippedFrame=None, musicMuted=True)
            result = conn.execute('update public.qrandurid_progress set progress=%s::jsonb where user_id=%s returning progress',
                                  (json.dumps(payload), self.one)).fetchone()[0]
            self.assertEqual(result['totalXp'], 0)
            self.assertEqual(result['scanned'], [])
            self.assertEqual(result['equippedSkin'], 's5')
            self.assertIsNone(result['equippedFrame'])
            self.assertTrue(result['musicMuted'])
            self.assertEqual(result['username'], 'Changed')

    def test_qr_new_account_has_zero_score_and_canonical_starter_items(self):
        result = self.rpc(self.one)
        p = result['progress']
        self.assertEqual(p['totalXp'], 0)
        self.assertEqual(p['claimed'], [])
        self.assertEqual(p['skins'], ['s1','s5'])
        self.assertEqual(p['frames'], ['f1','f2'])
        self.assertEqual(p['songs'], ['m1'])
        self.assertEqual(p['equippedSkin'], 's1')

    def test_first_visit_awards_saved_xp_and_milestone_only_once(self):
        self.seed_progress(self.one, ['oldtown'])
        result = self.claim(self.one)
        self.assertFalse(result['replayed'])
        self.assertEqual(result['progress']['claimed'], ['oldtown'])
        self.assertIn('f14', result['progress']['frames'])
        self.assertIn(dict(type='frame',id='f14'), result['unlocked'])
        self.assertIn(result['reward']['type'], ['skin','song','frame'])
        self.assertEqual(result['progress']['totalXp'], 100 + result['reward']['bonus'])
        self.assertEqual(result['xp_gained'], 100 + result['reward']['bonus'])
        version = self.connection.execute('select version from public.qrandurid_progress where user_id=%s', (self.one,)).fetchone()[0]
        again = self.claim(self.one)
        self.assertTrue(again['replayed'])
        self.assertEqual(again['xp_gained'], 0)
        self.assertIsNone(again['reward'])
        self.assertEqual(again['progress'], result['progress'])
        self.assertEqual(version, self.connection.execute('select version from public.qrandurid_progress where user_id=%s', (self.one,)).fetchone()[0])

    def test_three_visits_grant_guaranteed_matching_catalog_rewards(self):
        self.seed_progress(self.one, ['oldtown','viru','telliskivi'])
        for place in ['oldtown','viru','telliskivi']:
            result = self.claim(self.one, place)
        self.assertIn('s25', result['progress']['skins'])
        self.assertIn('f13', result['progress']['frames'])
        self.assertIn('f14', result['progress']['frames'])
        self.assertEqual(len(result['progress']['claimed']), 3)

    def test_visit_rejects_unowned_far_invalid_or_anonymous_requests(self):
        self.seed_progress(self.one, ['oldtown'])
        checks = [(None, 'oldtown', 59.437, 24.7453, 'VISIT_LOGIN_REQUIRED'),
                  (self.one, 'pirita', 59.437,24.7453, 'VISIT_PLACE_LOCKED'),
                  (self.one, 'oldtown', 0,0,'VISIT_TOO_FAR'),
                  (self.one, 'oldtown', float('nan'),24.7453,'VISIT_INVALID_COORDINATES'),
                  (self.one, 'oldtown', float('inf'),24.7453,'VISIT_INVALID_COORDINATES'),
                  (self.one, 'oldtown', 59.437,float('-inf'),'VISIT_INVALID_COORDINATES'),
                  (self.one, 'missing', 59.437,24.7453,'VISIT_PLACE_UNKNOWN')]
        for user,place,latitude,longitude,message in checks:
            with self.subTest(error=message), self.assertRaisesRegex(self.psycopg.Error,message):
                self.claim(user,place,latitude,longitude)
        row = self.connection.execute('select progress from public.qrandurid_progress where user_id=%s', (self.one,)).fetchone()[0]
        self.assertEqual(row['totalXp'], 0)
        self.assertEqual(row['claimed'], [])

    def test_two_concurrent_visit_requests_grant_once(self):
        self.seed_progress(self.one, ['oldtown'])
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: self.claim(self.one), [1,2]))
        self.assertEqual(sum(not r['replayed'] for r in results), 1)
        first = next(r for r in results if not r['replayed'])
        stored = self.connection.execute('select progress,version from public.qrandurid_progress where user_id=%s', (self.one,)).fetchone()
        self.assertEqual(stored[0]['totalXp'], 100 + first['reward']['bonus'])
        self.assertEqual(stored[0]['claimed'], ['oldtown'])
        self.assertEqual(stored[1], 2)

    def test_delete_rpc_removes_own_auth_data_progress_and_public_entry(self):
        self.rpc(self.one)
        self.seed_progress(self.two, ['oldtown'])
        for table in ['sessions','identities']:
            self.connection.execute('insert into auth.'+table+' values (%s,%s)', (uuid.uuid4(),self.one))
        with self.psycopg.connect(DSN) as conn:
            conn.execute('set local role authenticated')
            conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(self.one),))
            self.assertEqual(conn.execute('select public.qrandurid_delete_account()').fetchone()[0], {'deleted':True})
        self.assertIsNone(self.connection.execute('select 1 from auth.users where id=%s', (self.one,)).fetchone())
        self.assertIsNone(self.connection.execute('select 1 from public.qrandurid_progress where user_id=%s', (self.one,)).fetchone())
        for table in ['sessions','identities']:
            self.assertEqual(self.connection.execute('select count(*) from auth.'+table+' where user_id=%s', (self.one,)).fetchone()[0], 0)
        self.assertIsNotNone(self.connection.execute('select 1 from auth.users where id=%s', (self.two,)).fetchone())
        code = self.connection.execute('select redeemed_at,redeemed_by from public.qrandurid_qr_codes').fetchone()
        self.assertIsNotNone(code[0]); self.assertIsNone(code[1])
        self.assertNotIn(str(self.one), str(self.connection.execute('select * from public.qrandurid_leaderboard()').fetchall()))
        with self.assertRaisesRegex(self.psycopg.Error,'QR_ALREADY_USED'):
            self.rpc(self.two)
        # An old JWT's subject cannot recreate a deleted auth account via progress.
        with self.psycopg.connect(DSN) as conn:
            conn.execute('set local role authenticated')
            conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(self.one),))
            with self.assertRaises(self.psycopg.errors.ForeignKeyViolation):
                conn.execute('insert into public.qrandurid_progress(user_id,progress) values (%s,%s::jsonb)', (self.one,'{}'))

    def test_delete_rpc_rejects_anonymous_and_cannot_target_another_account(self):
        with self.psycopg.connect(DSN) as conn:
            conn.execute('set local role authenticated')
            with self.assertRaisesRegex(self.psycopg.Error,'ACCOUNT_LOGIN_REQUIRED'):
                conn.execute('select public.qrandurid_delete_account()')
        with self.psycopg.connect(DSN) as conn:
            conn.execute('set local role anon')
            with self.assertRaises(self.psycopg.errors.InsufficientPrivilege):
                conn.execute('select public.qrandurid_delete_account()')
        with self.psycopg.connect(DSN) as conn:
            conn.execute('set local role authenticated')
            conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(self.one),))
            with self.assertRaises(self.psycopg.errors.UndefinedFunction):
                conn.execute('select public.qrandurid_delete_account(%s)', (self.two,))

    def test_release_reapply_preserves_existing_progress_and_spent_vouchers(self):
        self.rpc(self.one)
        before = self.connection.execute('select progress,version from public.qrandurid_progress where user_id=%s', (self.one,)).fetchone()
        self.connection.execute(self.release_migration)
        after = self.connection.execute('select progress,version from public.qrandurid_progress where user_id=%s', (self.one,)).fetchone()
        self.assertEqual(before, after)
        with self.assertRaisesRegex(self.psycopg.Error,'QR_ALREADY_USED'):
            self.rpc(self.two)


    def launch_reset(self):
        cursor = self.connection.execute(self.reset_sql)
        result = None
        while True:
            if cursor.description and [column.name for column in cursor.description] == ['players_reset','already_applied']:
                result = cursor.fetchone()
            if not cursor.nextset():
                break
        self.assertIsNotNone(result)
        return result

    def prepare_launch_reset(self):
        self.rpc(self.one)
        for user,name,muted in [(self.one,'Esimene mängija',True),(self.two,'Teine mängija',False)]:
            progress = dict(username=name, totalXp=4000, weeklyXp=800, scanned=['oldtown','viru'],
                            claimed=['oldtown'], skins=['s1','s5','s32'], frames=['f1','f2','f24'],
                            songs=['m1','m45'], equippedSkin='s32',equippedFrame='f24',equippedSong='m45',musicMuted=muted)
            self.connection.execute('insert into public.qrandurid_progress(user_id,progress) values (%s,%s::jsonb) '
                                    'on conflict(user_id) do update set progress=excluded.progress', (user,json.dumps(progress)))
            self.connection.execute('insert into auth.sessions(id,user_id) values (%s,%s)', (uuid.uuid4(),user))
        return dict(self.connection.execute('select user_id,progress from public.qrandurid_progress'))

    def test_launch_reset_preserves_accounts_sessions_preferences_and_spent_qr(self):
        before = self.prepare_launch_reset()
        accounts = self.connection.execute('select * from auth.users order by id').fetchall()
        sessions = self.connection.execute('select * from auth.sessions order by id').fetchall()
        codes = self.connection.execute('select * from public.qrandurid_qr_codes order by token_hash').fetchall()
        versions = dict(self.connection.execute('select user_id,version from public.qrandurid_progress'))
        self.assertEqual(self.launch_reset(), (2,False))
        for user,progress,version in self.connection.execute('select user_id,progress,version from public.qrandurid_progress'):
            expected = self.connection.execute('select public.qrandurid_initial_progress()').fetchone()[0]
            expected.update(username=before[user]['username'],musicMuted=before[user]['musicMuted'])
            self.assertEqual(progress,expected)
            self.assertEqual(version,versions[user]+1)
        self.assertEqual(accounts,self.connection.execute('select * from auth.users order by id').fetchall())
        self.assertEqual(sessions,self.connection.execute('select * from auth.sessions order by id').fetchall())
        self.assertEqual(codes,self.connection.execute('select * from public.qrandurid_qr_codes order by token_hash').fetchall())
        backup = dict(self.connection.execute("select user_id,progress from qrandurid_admin.progress_backups where operation_id='20261129_launch'"))
        self.assertEqual(backup,before)
        with self.assertRaisesRegex(self.psycopg.Error,'QR_ALREADY_USED'):
            self.rpc(self.two)

    def test_launch_reset_blocks_stale_clients_and_repairs_disabled_guard(self):
        before = self.prepare_launch_reset()
        old_version = self.connection.execute('select version from public.qrandurid_progress where user_id=%s',(self.one,)).fetchone()[0]
        self.connection.execute('alter table public.qrandurid_progress disable trigger qrandurid_guard_progress')
        self.assertEqual(self.launch_reset(),(2,False))
        with self.psycopg.connect(DSN) as conn:
            conn.execute('set local role authenticated')
            conn.execute("select set_config('request.jwt.claim.sub',%s,true)",(str(self.one),))
            stale = conn.execute('update public.qrandurid_progress set progress=%s::jsonb,version=%s where user_id=%s and version=%s',
                                 (json.dumps(before[self.one]),old_version+1,self.one,old_version))
            self.assertEqual(stale.rowcount,0)
            # Even a legacy client that sends its old full save with the new version
            # cannot restore points, opened/visited places, or earned collectibles.
            conn.execute('update public.qrandurid_progress set progress=%s::jsonb where user_id=%s',
                         (json.dumps(before[self.one]),self.one))
        progress = self.connection.execute('select progress from public.qrandurid_progress where user_id=%s',(self.one,)).fetchone()[0]
        self.assertEqual(progress['totalXp'],0)
        self.assertEqual(progress['scanned'],[])
        self.assertEqual(progress['claimed'],[])
        self.assertEqual(progress['skins'],['s1','s5'])
        self.assertEqual(progress['songs'],['m1'])
        self.assertEqual(progress['frames'],['f1','f2'])

    def test_launch_reset_rerun_keeps_new_legitimate_progress_and_original_backup(self):
        self.prepare_launch_reset()
        self.assertEqual(self.launch_reset(),(2,False))
        backup = self.connection.execute('select * from qrandurid_admin.progress_backups order by user_id').fetchall()
        new_token = 'b'*64
        self.connection.execute('insert into public.qrandurid_qr_codes(token_hash,batch,label) values (%s,%s,%s)',
                                (hashlib.sha256(new_token.encode()).hexdigest(),'test','02'))
        receipt = self.rpc(self.one,new_token)
        self.claim(self.one,receipt['places'][0])
        progress = self.connection.execute('select progress,version from public.qrandurid_progress where user_id=%s',(self.one,)).fetchone()
        self.assertGreater(progress[0]['totalXp'],0)
        self.assertEqual(self.launch_reset(),(2,True))
        self.assertEqual(progress,self.connection.execute('select progress,version from public.qrandurid_progress where user_id=%s',(self.one,)).fetchone())
        self.assertEqual(backup,self.connection.execute('select * from qrandurid_admin.progress_backups order by user_id').fetchall())

    def test_launch_backup_is_private_and_account_deletion_cascades_to_backup(self):
        self.prepare_launch_reset()
        self.launch_reset()
        for role in ('anon','authenticated'):
            with self.psycopg.connect(DSN) as conn:
                conn.execute('set local role '+role)
                with self.assertRaises(self.psycopg.errors.InsufficientPrivilege):
                    conn.execute('select * from qrandurid_admin.progress_backups')
        with self.psycopg.connect(DSN) as conn:
            conn.execute('set local role authenticated')
            conn.execute("select set_config('request.jwt.claim.sub',%s,true)",(str(self.one),))
            conn.execute('select public.qrandurid_delete_account()')
        self.assertEqual(self.connection.execute('select count(*) from qrandurid_admin.progress_backups where user_id=%s',(self.one,)).fetchone()[0],0)
        self.assertEqual(self.connection.execute('select count(*) from qrandurid_admin.progress_backups where user_id=%s',(self.two,)).fetchone()[0],1)
        self.assertEqual(self.connection.execute("select players_reset from qrandurid_admin.operations where operation_id='20261129_launch'").fetchone()[0],2)

    def test_launch_reset_refuses_missing_production_migration_without_side_effects(self):
        from psycopg.conninfo import make_conninfo
        name = 'qrandurid_test_no_production_'+uuid.uuid4().hex
        admin_dsn = make_conninfo(DSN,dbname='postgres')
        missing_dsn = make_conninfo(DSN,dbname=name)
        with self.psycopg.connect(admin_dsn,autocommit=True) as admin:
            admin.execute('create database '+name)
            try:
                with self.psycopg.connect(missing_dsn,autocommit=True) as conn:
                    with self.assertRaisesRegex(self.psycopg.Error,'APPLY_PRODUCTION_MIGRATION_FIRST'):
                        conn.execute(self.reset_sql)
                    conn.execute('rollback')
                    self.assertIsNone(conn.execute("select to_regnamespace('qrandurid_admin')").fetchone()[0])
            finally:
                admin.execute('drop database '+name)
