"""Opt-in GPS arrival submits the existing authoritative visit RPC."""
import copy
import unittest
import test_cosmetics as browser_support
import browser_game_support as game


class AutoArrivalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        browser_support.CosmeticsTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        browser_support.CosmeticsTests.tearDownClass.__func__(cls)

    def setUp(self):
        self.context = self.browser.new_context(viewport={'width': 390, 'height': 844}, permissions=['geolocation'])
        self.context.route('https://**', lambda route: route.abort())
        self.page = self.context.new_page()
        self.errors = []
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.page.goto(self.url, wait_until='networkidle')
        self.page.wait_for_function('!Accounts.initializing')
        self.progress = self.page.evaluate('structuredClone(defaults)')
        self.progress['scanned'] = ['oldtown', 'viru']
        self.point = self.page.evaluate('places.oldtown')

    def tearDown(self):
        self.context.close()
        self.assertEqual(self.errors, [])

    def player(self):
        game.player(self.page, self.progress)

    def controlled_tracking(self):
        self.page.evaluate('''() => {
          navigator.geolocation.watchPosition = (ok) => { window.deliverAutoFix = ok; return 123; };
          navigator.geolocation.getCurrentPosition = () => { throw new Error('Unexpected second GPS request'); };
          navigator.geolocation.clearWatch = () => {};
        }''')
        self.page.locator('#locateMeBtn').click()
        self.assertEqual(self.page.evaluate('myLocationWatch'), 123)

    def fix(self, accuracy=5, point=None):
        point = point or self.point
        self.page.evaluate('''(p) => window.deliverAutoFix({coords:{
          latitude:p.lat, longitude:p.lng, accuracy:p.accuracy
        }})''', dict(lat=point['lat'], lng=point['lng'], accuracy=accuracy))

    def test_native_tracking_arrival_awards_server_xp_and_reward_once(self):
        self.player()
        page = self.page
        # Selected destination is elsewhere: arrival must choose the nearby card.
        page.evaluate("focusPlace('viru')")
        awarded = copy.deepcopy(self.progress)
        awarded['claimed'] = ['oldtown']
        awarded['totalXp'] = self.point['xp']
        awarded['songs'].append('m2')
        game.reply(page, progress=awarded,
                   reward=dict(type='song', id='m2', duplicate=False, bonus=0))
        self.context.set_geolocation({'latitude': 59.0, 'longitude': 24.0, 'accuracy': 5})
        page.evaluate("() => { navigator.geolocation.getCurrentPosition = () => { throw new Error('Unexpected second GPS request'); }; }")
        page.locator('#locateMeBtn').click()
        page.wait_for_function('!!myLocationMarker')
        self.assertEqual(page.evaluate('visitCalls.length'), 0)
        self.context.set_geolocation({'latitude': self.point['lat'], 'longitude': self.point['lng'], 'accuracy': 5})
        page.wait_for_function("state.claimed.includes('oldtown')")
        self.assertEqual(page.evaluate('state.totalXp'), self.point['xp'])
        self.assertTrue(page.evaluate("state.songs.includes('m2')"))
        self.assertEqual(page.evaluate('visitCalls.length'), 1)
        self.assertEqual(page.evaluate('visitCalls[0].parameters.place_id'), 'oldtown')
        self.assertIn('Blinding Lights', page.locator('#sheetContent .visitReward').inner_text())
        # Repeated GPS fixes may redraw the marker but cannot replay the reward.
        page.evaluate('(p)=>updateMyLocation({coords:{latitude:p.lat,longitude:p.lng,accuracy:5}})', self.point)
        self.assertEqual(page.evaluate('visitCalls.length'), 1)

    def test_tracking_guest_far_inaccurate_locked_or_stopped_never_claims(self):
        page = self.page
        self.controlled_tracking()
        self.fix()
        self.assertEqual(page.evaluate('state.totalXp'), 0)
        self.player()
        self.fix(accuracy=51)
        self.fix(point={'lat': 0, 'lng': 0})
        page.evaluate("state.scanned=['viru']")
        self.fix()
        self.assertEqual(page.evaluate('visitCalls.length'), 0)
        page.evaluate("state.scanned=['oldtown']")
        page.locator('#locateMeBtn').click()
        page.evaluate('(p)=>updateMyLocation({coords:{latitude:p.lat,longitude:p.lng,accuracy:5}})', self.point)
        self.assertEqual(page.evaluate('visitCalls.length'), 0)

    def test_loading_busy_sync_and_open_dialogs_defer_automatic_claim(self):
        self.player()
        self.controlled_tracking()
        page = self.page
        for field in ('initializing', 'loading', 'syncing', 'busy'):
            with self.subTest(field=field):
                page.evaluate('(field)=>{Accounts[field]=true}', field)
                self.fix()
                self.assertEqual(page.evaluate('visitCalls.length'), 0)
                page.evaluate('(field)=>{Accounts[field]=false}', field)
        page.evaluate("openSheet('<p>Another dialog</p>')")
        self.fix()
        self.assertEqual(page.evaluate('visitCalls.length'), 0)
        page.evaluate('closeSheet()')
        page.evaluate("document.getElementById('scannerOverlay').style.display='flex'")
        self.fix()
        self.assertEqual(page.evaluate('visitCalls.length'), 0)
        page.evaluate("document.getElementById('scannerOverlay').style.display='none'")
        page.evaluate('locationPending=true')
        self.fix()
        self.assertEqual(page.evaluate('visitCalls.length'), 0)
        page.evaluate('locationPending=false')
        # It must still work when the map CDN/map instance is unavailable.
        game.reply(page, error={'message': 'Temporary test error'})
        page.evaluate('map=undefined')
        self.fix()
        page.wait_for_function('!locationPending')
        self.assertEqual(page.evaluate('visitCalls.length'), 1)

    def test_failed_visit_has_thirty_second_account_and_place_cooldown(self):
        self.player()
        self.controlled_tracking()
        page = self.page
        page.clock.install(time=1800000000000)
        page.clock.pause_at(1800000001000)
        game.reply(page, error={'message': 'Temporary service failure'})
        self.fix()
        page.wait_for_function('!locationPending')
        self.assertEqual(page.evaluate('visitCalls.length'), 1)
        for _ in range(5):
            self.fix()
        self.assertEqual(page.evaluate('visitCalls.length'), 1)
        self.assertEqual(page.evaluate('state.claimed'), [])
        self.assertEqual(page.evaluate('state.totalXp'), 0)
        page.clock.fast_forward(29999)
        self.fix()
        self.assertEqual(page.evaluate('visitCalls.length'), 1)
        page.clock.fast_forward(2)
        self.fix()
        page.wait_for_function('!locationPending')
        self.assertEqual(page.evaluate('visitCalls.length'), 2)


    def test_failed_arrival_cooldown_is_scoped_to_account(self):
        self.player()
        self.controlled_tracking()
        page = self.page
        game.reply(page, error={'message': 'Temporary service failure'})
        self.fix()
        page.wait_for_function('!locationPending')
        self.assertEqual(page.evaluate('visitCalls.length'), 1)
        page.evaluate("Accounts.user={id:'another-player',email:'other@example.test'};Accounts.generation++")
        self.fix()
        page.wait_for_function('!locationPending')
        self.assertEqual(page.evaluate('visitCalls.length'), 2)
        page.evaluate("Accounts.user={id:'browser-player',email:'player@example.test'};Accounts.generation++")
        self.fix()
        self.assertEqual(page.evaluate('visitCalls.length'), 2)
