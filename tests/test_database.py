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
            grant usage on schema auth to anon, authenticated;
            grant execute on function auth.uid() to anon, authenticated;
        ''')
        root = Path(__file__).resolve().parents[1]
        cls.connection.execute((root / 'supabase/schema.sql').read_text())
        cls.migration = (root / 'supabase/migrations/20261128_community_qr.sql').read_text()
        cls.connection.execute(cls.migration)
        cls.connection.execute(cls.migration)  # A second apply must preserve state.

    @classmethod
    def tearDownClass(cls):
        cls.connection.close()

    def setUp(self):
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
