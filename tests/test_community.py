"""Browser/SDK contracts; real PostgreSQL rules are tested separately."""
import copy
import json
from urllib.parse import urlparse
import unittest
import test_accounts as account_support


class CommunityTests(unittest.TestCase):
    setUpClass = classmethod(account_support.AccountsTests.setUpClass.__func__)
    tearDownClass = classmethod(account_support.AccountsTests.tearDownClass.__func__)
    device = account_support.AccountsTests.device
    login = account_support.AccountsTests.login
    tearDown = account_support.AccountsTests.tearDown

    def setUp(self):
        account_support.AccountsTests.setUp(self)
        self.token = 'd' * 64
        self.spent_by = None
        self.grants = 0
        self.rpc_calls = 0
        self.leaderboard_calls = 0
        self.leaderboard_override = None
        self.awards = self.page.evaluate("Object.keys(places).filter(id=>id!=='oldtown').slice(0,5)")
        self.context.route('https://project.test/rest/v1/rpc/**', self.rpc)

    def rpc(self, route):
        endpoint = urlparse(route.request.url).path.rsplit('/', 1)[-1]
        headers = {'access-control-allow-origin': '*', 'access-control-allow-headers': '*'}
        def respond(value, status=200):
            route.fulfill(status=status, content_type='application/json', headers=headers, body=json.dumps(value))
        if route.request.method == 'OPTIONS':
            respond({}); return
        token = route.request.headers.get('authorization', '').removeprefix('Bearer ')
        user = self.provider.tokens.get(token)
        if endpoint == 'qrandurid_leaderboard':
            self.leaderboard_calls += 1
            if self.leaderboard_override is not None:
                respond(self.leaderboard_override); return
            respond([dict(user_id=uid, username=row['progress']['username'], total_xp=row['progress']['totalXp'],
                          cards=len(row['progress']['scanned']), skin=row['progress']['equippedSkin'],
                          frame=row['progress']['equippedFrame'], song=row['progress']['equippedSong'])
                     for uid, row in self.provider.rows.items()])
        elif endpoint == 'qrandurid_redeem_qr':
            self.rpc_calls += 1
            if not user:
                respond({'message': 'QR_LOGIN_REQUIRED'}, 401); return
            if route.request.post_data_json.get('token') != self.token:
                respond({'message': 'QR_INVALID'}, 400); return
            if self.spent_by and self.spent_by != user:
                respond({'message': 'QR_ALREADY_USED'}, 400); return
            replayed = self.spent_by == user
            self.spent_by = user
            row = self.provider.rows[user]
            if not replayed:
                self.grants += 1
                row['progress']['scanned'] = list(dict.fromkeys(row['progress']['scanned'] + self.awards))
                row['version'] += 1
            respond(dict(places=self.awards, progress=copy.deepcopy(row['progress']), replayed=replayed))
        else:respond({}, 404)

    def test_leaderboard_uses_only_server_accounts_and_escapes_names(self):
        self.login(self.page)
        self.page.evaluate("state.username='<img src=x>';save()")
        self.page.wait_for_function('!Accounts.syncing && !Accounts.read(Accounts.storageKey()+":pending")')
        self.page.locator('.nav button').nth(1).click()
        self.page.wait_for_function("Community.status==='ready'")
        self.assertEqual(self.page.locator('.leaderRow').count(), 1)
        self.assertIn('<img src=x>', self.page.locator('.leaderName').inner_text())
        self.assertEqual(self.page.locator('.leaderName img').count(), 0)
        self.assertEqual(self.page.locator('.leaderRow.me').count(), 1)
        self.page.locator('.leaderRow').click()
        self.assertTrue(self.page.locator('#sheetContent .frameArt').get_attribute('src').endswith('f1.svg'))

    def test_empty_or_failed_leaderboard_never_fills_with_bots(self):
        page = self.page
        self.leaderboard_override = []
        self.login(page)
        page.locator('.nav button').nth(1).click()
        page.wait_for_function("Community.status==='ready'")
        self.assertEqual(page.locator('.leaderRow').count(), 0)
        self.assertIn('pole veel mängijaid', page.locator('#leaderList').inner_text())
        self.context.route('**/rpc/qrandurid_leaderboard', lambda route: route.abort())
        page.evaluate('Community.refresh()')
        self.assertEqual(page.locator('.leaderRow').count(), 0)
        self.assertIn('ei saanud laadida', page.locator('#leaderList').inner_text())

    def test_guest_can_open_signup_directly_from_leaderboard(self):
        page = self.page
        before = page.evaluate('JSON.stringify(state)')
        page.locator('.nav button').nth(1).click()
        self.assertTrue(page.locator('#leaderGateTitle').is_visible())
        self.assertIn('loo konto', page.locator('#leaderGateTitle').inner_text())
        self.assertTrue(page.locator('#leaderAccountDetails').is_hidden())
        self.assertEqual(self.leaderboard_calls, 0)
        self.assertEqual(page.locator('.leaderRow').count(), 0)
        for width in (320, 390, 1280):
            page.set_viewport_size({'width': width, 'height': 900})
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
        page.locator('#leaderCreateAccount').click()
        self.assertTrue(page.locator('#profileSec').is_visible())
        self.assertEqual(page.locator('#accountForm [type=submit]').inner_text(), 'LOO KONTO')
        self.assertEqual(page.locator('#accountForm [name=password]').get_attribute('autocomplete'), 'new-password')
        self.assertTrue(page.locator('#accountForm [name=email]').evaluate('(el)=>el===document.activeElement'))
        self.assertEqual(page.evaluate('JSON.stringify(state)'), before)

    def test_existing_account_link_and_logout_restore_guest_gate(self):
        page = self.page
        page.locator('.nav button').nth(1).click()
        page.get_by_role('button', name='MUL ON JUBA KONTO').click()
        self.assertEqual(page.locator('#accountForm [type=submit]').inner_text(), 'LOGI SISSE')
        self.login(page)
        page.locator('.nav button').nth(1).click()
        page.wait_for_function("Community.status==='ready'")
        self.assertEqual(page.locator('#leaderGateTitle').count(), 0)
        self.assertEqual(page.locator('.leaderRow').count(), 1)
        page.evaluate('Accounts.logout()')
        self.assertTrue(page.locator('#leaderGateTitle').is_visible())
        self.assertEqual(page.locator('.leaderRow').count(), 0)
        self.assertEqual(page.evaluate('Community.rows.length'), 0)

    def test_voucher_requires_login_then_grants_once_across_two_accounts(self):
        page = self.page
        page.evaluate('(token)=>Community.offer(token)', self.token)
        self.assertEqual(self.rpc_calls, 0)
        self.assertIn('LOGI SISSE', page.locator('#redeemQrBtn').inner_text())
        page.locator('#redeemQrBtn').click()
        self.login(page)
        page.wait_for_selector('#redeemQrBtn')
        page.locator('#redeemQrBtn').click()
        page.wait_for_function('Community.pending===null && !Community.busy')
        self.assertEqual(page.locator('.qrPlaces li').count(), 5)
        self.assertEqual(page.evaluate('state.claimed.length'), 0)
        self.assertEqual(page.evaluate('state.totalXp'), 0)
        self.assertTrue(page.evaluate('(ids)=>ids.every(id=>state.scanned.includes(id))', self.awards))
        page.evaluate('(token)=>Community.offer(token)', self.token)
        page.wait_for_function('!Accounts.syncing')
        page.locator('#redeemQrBtn').click()
        page.wait_for_function('Community.pending===null && !Community.busy')
        self.assertEqual(self.grants, 1)
        self.assertIn('Uusi kohti ega preemiat ei lisatud', page.locator('#sheetContent').inner_text())
        context, second = self.device()
        context.route('https://project.test/rest/v1/rpc/**', self.rpc)
        self.login(second, 'two@example.test', 'test-password-456')
        second.evaluate('(token)=>Community.offer(token)', self.token)
        second.locator('#redeemQrBtn').click()
        second.wait_for_function('!Community.busy')
        self.assertIn('juba kasutatud', second.locator('#qrMessage').inner_text())
        self.assertFalse(second.evaluate('(id)=>state.scanned.includes(id)', self.awards[0]))
        self.assertEqual(self.grants, 1)

    def test_spent_voucher_replay_after_server_reset_does_not_restore_old_progress(self):
        page = self.page
        self.login(page)
        page.evaluate('(token)=>Community.offer(token)', self.token)
        page.locator('#redeemQrBtn').click()
        page.wait_for_function('Community.pending===null && !Community.busy')
        page.wait_for_function('!Accounts.syncing && !Accounts.read(Accounts.storageKey()+":pending")')
        user_id = self.provider.users['one@example.test'][0]
        old = self.provider.rows[user_id]['progress']
        old.update(totalXp=999, claimed=self.awards[:1],
                   skins=old['skins']+['s31'], frames=old['frames']+['f24'],
                   equippedSkin='s31', equippedFrame='f24', username='Päris mängija', musicMuted=True)
        self.provider.rows[user_id]['version'] += 1
        page.evaluate('Accounts.sync()')
        self.assertEqual(page.evaluate('state.totalXp'), 999)
        self.assertTrue(page.evaluate("state.skins.includes('s31')"))
        # Simulate the owner's launch reset while this browser retains an old cache.
        reset = page.evaluate('normalizeProgress(defaults)')
        reset.update(username='Päris mängija', musicMuted=True)
        self.provider.rows[user_id]['progress'] = reset
        self.provider.rows[user_id]['version'] += 1
        page.evaluate('(token)=>Community.offer(token)', self.token)
        page.locator('#redeemQrBtn').click()
        page.wait_for_function('Community.pending===null && !Community.busy')
        self.assertEqual(page.locator('.qrPlaces li').count(), 5)  # Historical receipt only.
        self.assertIn('Koodi varasem tulemus', page.locator('#sheetContent').inner_text())
        self.assertIn('Uusi kohti ega preemiat ei lisatud', page.locator('#sheetContent').inner_text())
        self.assertEqual(page.evaluate('[state.totalXp,state.scanned.length,state.claimed.length]'), [0, 0, 0])
        self.assertFalse(page.evaluate("state.skins.includes('s31')||state.frames.includes('f24')"))
        self.assertEqual(page.evaluate('[state.username,state.musicMuted]'), ['Päris mängija', True])
        self.assertEqual(self.grants, 1)
        self.assertEqual(self.spent_by, user_id)
        page.wait_for_function('!Accounts.syncing && !Accounts.read(Accounts.storageKey()+":pending")')
        page.reload(wait_until='networkidle')
        page.wait_for_function('!!Accounts.user && !Accounts.initializing && !Accounts.loading')
        self.assertEqual(page.evaluate('[state.totalXp,state.scanned.length,state.claimed.length]'), [0, 0, 0])
        self.assertEqual(self.provider.rows[user_id]['progress']['scanned'], [])

    def test_scanner_rejects_foreign_old_or_malformed_codes(self):
        url = 'https://qrandurid.github.io/qrandurid/#redeem=' + self.token
        self.assertEqual(self.page.evaluate('(url)=>validGameQr(url)', url), self.token)
        for invalid in [url.replace('qrandurid.github.io', 'evil.test'),
                        url.replace('/qrandurid/', '/other/'),
                        url.replace('https:', 'http:'),
                        'https://qrandurid.github.io/qrandurid/?place=oldtown',
                        url[:-5]]:
            self.assertIsNone(self.page.evaluate('(url)=>validGameQr(url)', invalid))
