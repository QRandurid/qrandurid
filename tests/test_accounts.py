"""Supabase SDK/HTTP contract tests. No real accounts or emails are created.

The controlled provider below is a test fixture, not an authentication server.
Real hosted Auth and database RLS require the checks in docs/accounts.md.
"""
import base64
import copy
import json
import time
import unittest
from urllib.parse import parse_qs, urlparse, urlencode

import test_cosmetics as browser_support


class ProviderFixture:
    def __init__(self):
        self.users = {
            'one@example.test': ('00000000-0000-4000-8000-000000000001', 'test-password-123'),
            'two@example.test': ('00000000-0000-4000-8000-000000000002', 'test-password-456'),
        }
        self.rows = {}
        self.tokens = {}
        self.recoveries = []
        self.fail_writes = False
        self.conflict_once = False
        self.confirmation_required = False
        self.fail_reads = False
        self.fail_refresh = False
        self.fail_delete = False
        self.refreshes = 0
        self.password_signins = 0
        self.deletions = 0

    @staticmethod
    def user(email, user_id):
        return dict(id=user_id, email=email, aud='authenticated', role='authenticated',
                    app_metadata={'provider': 'email', 'providers': ['email']},
                    user_metadata={}, created_at='2026-01-01T00:00:00Z', identities=[])

    def session(self, email):
        user_id = self.users[email][0]
        claims = dict(sub=user_id, exp=int(time.time()) + 3600, auth_time=int(time.time()), aud='authenticated', role='authenticated')
        def part(value):
            return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip('=')
        token = part({'alg': 'HS256', 'typ': 'JWT'}) + '.' + part(claims) + '.test-signature'
        self.tokens[token] = user_id
        return dict(access_token=token, refresh_token='test-refresh-' + user_id,
                    token_type='bearer', expires_in=3600, expires_at=claims['exp'],
                    user=self.user(email, user_id))

    def handle(self, route):
        request = route.request
        url = urlparse(request.url)
        body = request.post_data_json if request.post_data else {}
        headers = {'access-control-allow-origin': '*',
                   'access-control-allow-headers': '*', 'access-control-expose-headers': '*'}
        def respond(value=None, status=200):
            route.fulfill(status=status, content_type='application/json',
                          headers=headers, body='' if status == 204 else json.dumps(value))
        if request.method == 'OPTIONS':
            respond({}, 200)
        elif url.path.endswith('/token'):
            if parse_qs(url.query).get('grant_type') == ['refresh_token']:
                self.refreshes += 1
                if self.fail_refresh:
                    route.abort(); return
                email = next((email for email, data in self.users.items()
                              if body.get('refresh_token') == 'test-refresh-' + data[0]), None)
                respond(self.session(email) if email else {'error_code': 'refresh_token_not_found'}, 200 if email else 400)
                return
            self.password_signins += 1
            if body.get('email') in self.users and self.users[body['email']][1] == body.get('password'):
                respond(self.session(body['email']))
            else:
                respond({'error_code': 'invalid_credentials', 'msg': 'Invalid credentials'}, 400)
        elif url.path.endswith('/signup'):
            email = body['email']
            self.users[email] = ('00000000-0000-4000-8000-000000000003', body['password'])
            respond(self.user(email, self.users[email][0]) if self.confirmation_required else self.session(email))
        elif url.path.endswith('/recover'):
            self.recoveries.append(body['email'])
            respond({})
        elif url.path.endswith('/logout'):
            respond(status=204)
        elif url.path.endswith('/user'):
            token = request.headers.get('authorization', '').removeprefix('Bearer ')
            user_id = self.tokens.get(token)
            email = next((email for email, data in self.users.items() if data[0] == user_id), None)
            if not email:
                respond({'msg': 'Unauthorized'}, 401)
            elif request.method == 'PUT':
                self.users[email] = (user_id, body['password'])
                respond(self.user(email, user_id))
            else:
                respond(self.user(email, user_id))
        elif url.path.endswith('/rpc/qrandurid_delete_account'):
            token = request.headers.get('authorization', '').removeprefix('Bearer ')
            user_id = self.tokens.get(token)
            if self.fail_delete:
                respond({'message': 'delete_failed'}, 500); return
            if not user_id:
                respond({'message': 'authentication_required'}, 401); return
            self.deletions += 1
            self.rows.pop(user_id, None)
            self.users = {email: data for email, data in self.users.items() if data[0] != user_id}
            self.tokens = {token: owner for token, owner in self.tokens.items() if owner != user_id}
            respond({'deleted': True})
        elif url.path.endswith('/qrandurid_progress'):
            token = request.headers.get('authorization', '').removeprefix('Bearer ')
            user_id = self.tokens.get(token)
            query = parse_qs(url.query)
            selected_id = query.get('user_id', ['eq.' + str(body.get('user_id'))])[0].removeprefix('eq.')
            if not user_id or user_id != selected_id:
                respond({'code': '42501'}, 403)
                return
            if request.method == 'GET':
                if self.fail_reads:
                    respond({'message': 'offline'}, 503); return
                respond([self.rows[user_id]] if user_id in self.rows else [])
                return
            if self.fail_writes:
                respond({'code': 'unavailable'}, 503)
                return
            if request.method == 'POST' and user_id in self.rows:
                respond({'code': '23505'}, 409)
                return
            if request.method == 'PATCH':
                if self.conflict_once:
                    self.conflict_once = False
                    self.rows[user_id]['version'] += 1
                    self.rows[user_id]['progress']['skins'].append('s9')
                    respond(None)
                    return
                if int(query['version'][0].removeprefix('eq.')) != self.rows[user_id]['version']:
                    respond(None)
                    return
            incoming = copy.deepcopy(body['progress'])
            if user_id in self.rows:
                incoming = copy.deepcopy(self.rows[user_id]['progress'])
                for key in ('username', 'equippedSkin', 'equippedFrame', 'equippedSong', 'musicMuted'):
                    if key in body['progress']: incoming[key] = copy.deepcopy(body['progress'][key])
            self.rows[user_id] = dict(progress=incoming, version=body['version'])
            value = self.rows[user_id]
            respond(value if 'vnd.pgrst.object' in request.headers.get('accept', '') else [value])
        else:
            respond({'message': 'Unexpected test endpoint'}, 404)


class AccountsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        browser_support.CosmeticsTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        browser_support.CosmeticsTests.tearDownClass.__func__(cls)

    def setUp(self):
        self.provider = ProviderFixture()
        self.contexts = []
        self.errors = []
        self.context, self.page = self.device()

    def tearDown(self):
        for context in self.contexts:
            context.close()
        self.assertEqual(self.errors, [])

    def device(self, fragment=''):
        context = self.browser.new_context(viewport={'width': 390, 'height': 844})
        self.contexts.append(context)
        context.route('https://**', lambda route: route.abort())
        context.route('https://project.test/**', self.provider.handle)
        context.route('**/account-config.js', lambda route: route.fulfill(
            content_type='application/javascript', body="window.QRANDURID_ACCOUNT_CONFIG={supabaseUrl:'https://project.test',publishableKey:'sb_publishable_test_fixture'}"))
        page = context.new_page()
        page.on('pageerror', lambda error: self.errors.append(str(error)))
        page.goto(self.url + fragment, wait_until='networkidle')
        page.locator('.nav button').nth(5).click()
        page.wait_for_selector('#accountForm')
        return context, page

    def seed_progress(self, email='one@example.test', **values):
        user_id = self.provider.users[email][0]
        progress = copy.deepcopy(self.provider.rows[user_id]['progress'])
        progress.update(values)
        self.provider.rows[user_id]['progress'] = progress
        self.provider.rows[user_id]['version'] += 1

    def login(self, page, email='one@example.test', password='test-password-123'):
        page.locator('[name=email]').fill(email)
        page.locator('[name=password]').fill(password)
        page.locator('#accountForm [type=submit]').click()
        page.wait_for_function('!!Accounts.user && !Accounts.loading && !Accounts.syncing')
        self.assertIn('Pilve salvestatud', page.locator('#saveStatus').inner_text())

    def test_login_restores_progress_on_a_second_device_and_isolates_guest(self):
        page = self.page
        page.evaluate("state.username='Külaline';state.totalXp=9999;save()")
        self.login(page)
        self.assertEqual(page.evaluate('state.totalXp'), page.evaluate('defaults.totalXp'))  # Guest is not silently imported.
        self.seed_progress(scanned=['rotermann'])
        page.evaluate("Accounts.sync()")
        page.evaluate("state.username='Kontomängija';save();equipFrame('f2')")
        page.locator('#accountPanel button').first.click()
        page.wait_for_function("Accounts.status==='Pilve salvestatud ✓' && !Accounts.syncing")
        _, second = self.device()
        self.login(second)
        self.assertEqual(second.evaluate('state.username'), 'Kontomängija')
        self.assertTrue(second.evaluate("state.scanned.includes('rotermann')"))
        self.assertEqual(second.evaluate('state.equippedFrame'), 'f2')
        page.locator('#logoutAccountBtn').click()
        page.wait_for_selector('#accountForm')
        self.assertEqual(page.evaluate('[state.username,state.totalXp]'), ['Külaline', page.evaluate('defaults.totalXp')])
        self.login(page, 'two@example.test', 'test-password-456')
        self.assertFalse(page.evaluate("state.scanned.includes('rotermann')"))
        self.assertNotEqual(page.evaluate('state.username'), 'Kontomängija')

    def test_failed_login_and_registration_confirmation_do_not_save_passwords(self):
        page = self.page
        page.locator('[name=email]').fill('one@example.test')
        page.locator('[name=password]').fill('wrong-password')
        page.locator('#accountForm [type=submit]').click()
        page.wait_for_function("Accounts.message.includes('Sisselogimine ei õnnestunud')")
        self.assertIsNone(page.evaluate('Accounts.user'))
        self.assertEqual(page.locator('[name=password]').input_value(), '')
        self.provider.confirmation_required = True
        page.evaluate("Accounts.setMode('signup')")
        page.locator('[name=email]').fill('new@example.test')
        page.locator('[name=password]').fill('new-test-password-987')
        page.locator('#accountForm [type=submit]').click()
        page.wait_for_function("Accounts.message.includes('kinnita konto')")
        self.assertIsNone(page.evaluate('Accounts.user'))
        storage = page.evaluate('JSON.stringify({...localStorage})')
        self.assertNotIn('wrong-password', storage)
        self.assertNotIn('new-test-password-987', storage)

    def test_signup_errors_explain_provider_failure_without_exposing_response(self):
        page = self.page
        cases = [
            ('email_address_not_authorized', 403, 'SMTP-teenuse'),
            ('over_email_send_rate_limit', 429, 'limiit on täis'),
            ('signup_disabled', 403, 'välja lülitatud'),
            ('weak_password', 422, 'tugevam parool'),
            ('unexpected_failure', 500, 'Auth logisid'),
            ('new_provider_error', 400, 'Veakood: new_provider_error'),
        ]
        for code, status, expected in cases:
            with self.subTest(code=code):
                page.evaluate("Accounts.setMode('signup')")
                self.context.route('https://project.test/auth/v1/signup*',
                    lambda route, request, code=code, status=status: route.fulfill(
                        status=status, content_type='application/json',
                        headers={'access-control-allow-origin': '*',
                                 'access-control-expose-headers': 'x-supabase-api-version',
                                 'x-supabase-api-version': '2024-01-01'},
                        body=json.dumps({'code': code, 'msg': 'private-provider-detail'})))
                page.locator('[name=email]').fill('new@example.test')
                page.locator('[name=password]').fill('new-test-password-987')
                page.locator('#accountForm [type=submit]').click()
                page.wait_for_function('!Accounts.busy && !!Accounts.message')
                self.assertIn(expected, page.locator('#accountMessage').inner_text())
                self.assertNotIn('private-provider-detail', page.locator('#accountMessage').inner_text())
                self.assertEqual(page.locator('[name=password]').input_value(), '')
                self.assertIsNone(page.evaluate('Accounts.user'))
                self.context.unroute('https://project.test/auth/v1/signup*')

    def test_guest_import_is_unavailable_and_failed_preference_save_can_retry(self):
        page = self.page
        self.login(page)
        self.assertEqual(page.locator('#importGuestBtn').count(), 0)
        self.assertTrue(page.evaluate('typeof Accounts.importGuest === "undefined"'))
        self.provider.fail_writes = True
        page.evaluate("state.username='Võrguta mängija';save();Accounts.sync()")
        page.wait_for_function("Accounts.status.includes('ebaõnnestus')")
        self.assertTrue(page.evaluate("Accounts.read(Accounts.storageKey()+':pending')"))
        self.provider.fail_writes = False
        page.locator('#retrySync').click()
        page.wait_for_function("Accounts.status==='Pilve salvestatud ✓'")
        self.assertEqual(self.provider.rows[self.provider.users['one@example.test'][0]]['progress']['username'], 'Võrguta mängija')

    def test_version_conflict_retries_without_losing_either_collection(self):
        self.login(self.page)
        self.provider.conflict_once = True
        self.page.evaluate("state.skins.push('s10');save();Accounts.sync()")
        self.page.wait_for_function("Accounts.status==='Pilve salvestatud ✓'&&!Accounts.syncing")
        self.assertTrue(self.page.evaluate("state.skins.includes('s9')&&!state.skins.includes('s10')"))
        self.assertGreaterEqual(self.provider.rows[self.provider.users['one@example.test'][0]]['version'], 3)

    def test_password_reset_and_pending_offline_progress(self):
        page = self.page
        page.evaluate("Accounts.setMode('recover')")
        page.locator('[name=email]').fill('one@example.test')
        page.locator('#accountForm [type=submit]').click()
        page.wait_for_function("Accounts.message.includes('taastamise')||Accounts.message.includes('muutmise link')")
        self.assertEqual(self.provider.recoveries, ['one@example.test'])
        page.evaluate("Accounts.setMode('signin')")
        self.login(page)
        page.evaluate('navigator.serviceWorker.ready')
        page.wait_for_function('!!navigator.serviceWorker.controller')
        self.context.set_offline(True)
        page.evaluate("state.username='Võrguta';save()")
        self.assertTrue(page.evaluate("Accounts.read(Accounts.storageKey()+':pending')"))
        self.assertIn('Võrguühenduseta', page.locator('#saveStatus').inner_text())
        page.reload(wait_until='load')
        page.wait_for_function("!!Accounts.user && state.username==='Võrguta'")
        self.assertTrue(page.evaluate("Accounts.read(Accounts.storageKey()+':pending')"))
        self.context.set_offline(False)
        page.evaluate('Accounts.sync()')
        page.wait_for_function("Accounts.status==='Pilve salvestatud ✓'&&!Accounts.syncing")
        self.assertEqual(self.provider.rows[self.provider.users['one@example.test'][0]]['progress']['username'], 'Võrguta')

    def test_guest_cannot_request_a_location_reward(self):
        page = self.page
        page.evaluate("navigator.geolocation.getCurrentPosition=()=>window.locationRequested=true;checkLocation()")
        self.assertFalse(page.evaluate('!!window.locationRequested'))
        self.login(page)
        self.assertEqual(page.evaluate('state.totalXp'), page.evaluate('defaults.totalXp'))
        self.assertEqual(page.evaluate('state.claimed.length'), 0)

    def test_recovery_link_sets_a_new_password_through_the_sdk(self):
        session = self.provider.session('one@example.test')
        fragment = '/#' + urlencode({key: value for key, value in session.items() if key != 'user'} | {'type': 'recovery'})
        _, page = self.device(fragment)
        page.wait_for_function('Accounts.recovering')
        self.assertEqual(page.locator('[name=email]').count(), 0)
        page.locator('[name=password]').fill('replacement-password-789')
        page.locator('#accountForm [type=submit]').click()
        page.wait_for_function("!Accounts.recovering && Accounts.message.includes('Uus parool')")
        self.assertEqual(self.provider.users['one@example.test'][1], 'replacement-password-789')
        self.assertNotIn('replacement-password-789', page.evaluate('JSON.stringify({...localStorage})'))

    def test_server_owned_locations_are_restored_without_duplicate_sync_rewards(self):
        self.login(self.page)
        self.seed_progress(scanned=['oldtown'], totalXp=200)
        self.page.evaluate('Accounts.sync()')
        self.page.evaluate('Accounts.sync()')
        saved = self.provider.rows[self.provider.users['one@example.test'][0]]['progress']
        self.assertEqual(saved['totalXp'], 200)
        self.assertEqual(self.page.evaluate('state.totalXp'), 200)
        self.assertEqual(saved['scanned'], ['oldtown'])
        self.assertEqual(saved['claimed'], [])

    def test_earned_new_cosmetics_sync_to_a_second_device(self):
        self.login(self.page)
        self.seed_progress(claimed=['oldtown','viru','telliskivi'], scanned=['oldtown','viru','telliskivi'],
                           skins=self.page.evaluate('defaults.skins')+['s25'], frames=self.page.evaluate('defaults.frames')+['f13','f14'])
        self.page.evaluate("Accounts.sync()")
        self.page.evaluate("equipSkin('s25');equipFrame('f13');Accounts.sync()")
        self.page.wait_for_function("Accounts.status==='Pilve salvestatud ✓'&&!Accounts.syncing")
        _, second = self.device()
        self.login(second)
        self.assertEqual(second.evaluate('[state.equippedSkin,state.equippedFrame]'), ['s25', 'f13'])
        self.assertTrue(second.evaluate("state.frames.includes('f14')&&state.skins.includes('s25')"))

    def test_progress_merge_and_all_new_destinations(self):
        page = self.page
        self.assertEqual(page.evaluate('placeCount'), 50)
        page.evaluate("navTo('mapSec',document.querySelector('.nav button'))")
        page.locator('#placeSearch').fill('ülemiste')
        self.assertEqual(page.locator('#discoverGrid button').count(), 1)
        page.locator('#discoverGrid button').click()
        self.assertFalse(page.evaluate("state.scanned.includes('ulemiste')"))
        self.assertEqual(page.evaluate("activePlace"), "ulemiste")
        result = page.evaluate("""() => {const a=normalizeProgress(defaults),b=normalizeProgress(defaults);
          a.scanned.push('solaris');a.claimed.push('solaris');a.totalXp+=places.solaris.xp;
          b.scanned.push('rotermann');b.claimed.push('rotermann');b.totalXp+=places.rotermann.xp;
          return mergeProgress(a,b)}""")
        self.assertEqual(result['totalXp'], page.evaluate('defaults.totalXp') + 150)
        self.assertEqual(result['claimed'], ['solaris'])
        self.assertNotIn('rotermann', result['scanned'])
        self.assertEqual(page.evaluate('(value)=>mergeProgress(value,value).totalXp', result), result['totalXp'])

    def test_login_persists_on_reload_and_new_tab_without_password_entry(self):
        page = self.page
        self.login(page)
        user_id = self.provider.users['one@example.test'][0]
        page.evaluate("state.username='Püsiv mängija';save();Accounts.sync()")
        page.wait_for_function('!Accounts.syncing && !Accounts.read(Accounts.storageKey()+":pending")')
        self.assertEqual(self.provider.password_signins, 1)
        page.reload(wait_until='networkidle')
        page.wait_for_function('!!Accounts.user && !Accounts.initializing && !Accounts.loading')
        self.assertEqual(page.evaluate('Accounts.user.id'), user_id)
        self.assertEqual(page.evaluate('state.username'), 'Püsiv mängija')
        page.locator('.nav button').nth(5).click()
        self.assertEqual(page.locator('#accountForm').count(), 0)
        second_tab = self.context.new_page()
        second_tab.goto(self.url, wait_until='networkidle')
        second_tab.wait_for_function('!!Accounts.user && !Accounts.initializing && !Accounts.loading')
        self.assertEqual(second_tab.evaluate('Accounts.user.id'), user_id)
        self.assertEqual(self.provider.password_signins, 1)

    def test_expired_session_refreshes_on_reload_without_signing_in_again(self):
        page = self.page
        self.login(page)
        page.evaluate("() => {const s=JSON.parse(localStorage.getItem('qrandurid-auth-session'));s.expires_at=Math.floor(Date.now()/1000)-120;localStorage.setItem('qrandurid-auth-session',JSON.stringify(s))}")
        page.reload(wait_until='networkidle')
        page.wait_for_function('!!Accounts.user && !Accounts.initializing && !Accounts.loading')
        self.assertGreaterEqual(self.provider.refreshes, 1)
        self.assertEqual(self.provider.password_signins, 1)
        self.assertEqual(page.evaluate('Accounts.user.id'), self.provider.users['one@example.test'][0])
        self.assertTrue(page.evaluate("JSON.parse(localStorage.getItem('qrandurid-auth-session')).expires_at>Date.now()/1000"))

    def test_temporary_refresh_failure_preserves_session_for_retry(self):
        page = self.page
        self.login(page)
        self.provider.fail_refresh = True
        page.evaluate("() => {const s=JSON.parse(localStorage.getItem('qrandurid-auth-session'));s.expires_at=Math.floor(Date.now()/1000)-120;localStorage.setItem('qrandurid-auth-session',JSON.stringify(s))}")
        page.reload(wait_until='load')
        page.wait_for_function('!Accounts.initializing && Accounts.sessionError', timeout=45000)
        self.assertTrue(page.evaluate("!!JSON.parse(localStorage.getItem('qrandurid-auth-session')).refresh_token"))
        self.assertEqual(page.locator('#accountForm').count(), 0)
        self.assertEqual(self.provider.password_signins, 1)
        page.locator('.nav button').nth(1).click()
        self.assertEqual(page.locator('#leaderCreateAccount').count(), 0)
        self.assertTrue(page.get_by_role('button', name='TAASTA ÜHENDUS').is_visible())
        self.provider.fail_refresh = False
        page.get_by_role('button', name='TAASTA ÜHENDUS').click()
        page.wait_for_function('!!Accounts.user && !Accounts.initializing && !Accounts.loading')
        self.assertEqual(self.provider.password_signins, 1)
        self.assertFalse(page.evaluate('Accounts.sessionError'))

    def test_cloud_outage_does_not_discard_stored_login_or_account_cache(self):
        page = self.page
        self.login(page)
        page.evaluate("state.username='Salvestatud nimi';save();Accounts.sync()")
        page.wait_for_function('!Accounts.syncing && !Accounts.read(Accounts.storageKey()+":pending")')
        self.provider.fail_reads = True
        page.reload(wait_until='networkidle')
        page.wait_for_function('!!Accounts.user && !Accounts.initializing && !Accounts.loading')
        self.assertEqual(page.evaluate('state.username'), 'Salvestatud nimi')
        self.assertIn('ebaõnnestus', page.locator('#saveStatus').inner_text())
        self.assertTrue(page.evaluate("!!localStorage.getItem('qrandurid-auth-session')"))
        self.assertEqual(self.provider.password_signins, 1)

    def test_cancel_account_deletion_keeps_account_and_never_calls_rpc(self):
        self.login(self.page)
        self.page.once('dialog', lambda dialog: dialog.dismiss())
        self.page.locator('#deleteAccountBtn').click()
        self.assertEqual(self.provider.deletions, 0)
        self.assertIsNotNone(self.page.evaluate('Accounts.user'))
        self.assertIn('one@example.test', self.provider.users)

    def test_failed_account_deletion_keeps_local_session_and_progress(self):
        self.login(self.page)
        self.provider.fail_delete = True
        before = self.page.evaluate('JSON.stringify(state)')
        self.page.once('dialog', lambda dialog: dialog.accept())
        self.page.locator('#deleteAccountBtn').click()
        self.page.wait_for_function('!Accounts.busy && !!Accounts.message')
        self.assertIn('ei saanud kinnitada', self.page.locator('#accountMessage').inner_text())
        self.assertEqual(self.page.evaluate('JSON.stringify(state)'), before)
        self.assertIsNotNone(self.page.evaluate('Accounts.user'))
        self.assertTrue(self.page.evaluate("!!localStorage.getItem('qrandurid-auth-session')"))
        self.assertEqual(self.provider.deletions, 0)

    def test_confirmed_account_deletion_clears_only_deleted_account_data(self):
        page = self.page
        self.login(page)
        user_id = self.provider.users['one@example.test'][0]
        other_id = self.provider.users['two@example.test'][0]
        page.evaluate("(other)=>{localStorage.setItem(KEY+':account:'+other,JSON.stringify({username:'Teine'}));sessionStorage.setItem(Accounts.storageKey()+':temporary','private')}", other_id)
        page.once('dialog', lambda dialog: dialog.accept())
        page.locator('#deleteAccountBtn').click()
        page.wait_for_function('!Accounts.user && !Accounts.busy && !Accounts.deleting')
        self.assertEqual(self.provider.deletions, 1)
        self.assertNotIn('one@example.test', self.provider.users)
        self.assertNotIn(user_id, self.provider.rows)
        self.assertTrue(page.evaluate("(id)=>!Object.keys(localStorage).some(k=>k.startsWith(KEY+':account:'+id))", user_id))
        self.assertTrue(page.evaluate("(id)=>!Object.keys(sessionStorage).some(k=>k.startsWith(KEY+':account:'+id))", user_id))
        self.assertTrue(page.evaluate("(id)=>!!localStorage.getItem(KEY+':account:'+id)", other_id))
        self.assertFalse(page.evaluate("!!localStorage.getItem('qrandurid-auth-session')"))
        self.assertIn('kustutatud', page.locator('#accountMessage').inner_text())
        page.reload(wait_until='networkidle')
        page.wait_for_function('!Accounts.initializing')
        self.assertIsNone(page.evaluate('Accounts.user'))


if __name__ == '__main__':
    unittest.main()
