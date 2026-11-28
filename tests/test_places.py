"""Destination catalog and browser handling of server-confirmed visits."""
import unittest
import test_cosmetics as browser_support
import browser_game_support as game


class PlaceTests(unittest.TestCase):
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

    def tearDown(self):
        self.context.close()
        self.assertEqual(self.errors, [])

    def test_fifty_unique_locations_and_rebalanced_rarities(self):
        places = self.page.evaluate('Object.values(places)')
        self.assertEqual(len(places), 50)
        self.assertEqual(len({place['id'] for place in places}), 50)
        self.assertEqual(len({place['name'] for place in places}), 50)
        self.assertEqual([place['num'] for place in places], [f'{n:03}' for n in range(1, 51)])
        counts = {r: sum(place['rarity'] == r for place in places)
                  for r in ('COMMON', 'RARE', 'EPIC', 'LEGENDARY', 'SECRET')}
        self.assertEqual(counts, dict(COMMON=20, RARE=16, EPIC=10, LEGENDARY=3, SECRET=1))
        self.assertEqual([place['id'] for place in places if place['rarity'] == 'SECRET'], ['tammsaare'])
        for place in places:
            self.assertEqual(place['cls'], place['rarity'].lower())
            self.assertTrue(59.35 < place['lat'] < 59.55 and 24.5 < place['lng'] < 24.95)
        self.assertEqual(self.page.locator('#questFound').inner_text(), '0 / 50')
        self.assertEqual(self.page.locator('#questClaimed').inner_text(), '0 / 50')
        self.assertEqual(self.page.locator('#discoverGrid .placeCard').count(), 50)

    def test_secret_filter_and_preview_never_unlock_card_or_award_points(self):
        page = self.page
        page.locator('#placeRarity').select_option('SECRET')
        card = page.locator('#discoverGrid .rarity-secret')
        self.assertEqual(card.count(), 1)
        self.assertIn('TAMMSAARE PARK', card.inner_text())
        self.assertEqual(card.evaluate('(el)=>getComputedStyle(el).backgroundColor'), 'rgb(237, 237, 237)')
        self.assertTrue(card.locator('.lockIcon').is_visible())
        self.assertIn('LUKUS', card.locator('.tag').inner_text())
        self.assertEqual(card.evaluate('(el)=>getComputedStyle(el).animationName'), 'none')
        page.emulate_media(reduced_motion='reduce')
        self.assertEqual(card.evaluate('(el)=>getComputedStyle(el).animationName'), 'none')
        card.locator('button').click()
        self.assertEqual(page.evaluate('state.scanned'), [])
        self.assertEqual(page.evaluate('state.totalXp'), 0)
        self.assertEqual(page.evaluate('activePlace'), 'tammsaare')
        self.assertEqual(page.locator('#placeCards .rarity-secret').count(), 0)
        self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))

    def test_twenty_server_confirmed_visits_apply_exact_server_points_once(self):
        page = self.page
        progress = page.evaluate('structuredClone(defaults)')
        game.player(page, progress)
        locations = page.evaluate('Object.values(places).filter(p=>Number(p.num)>30)')
        self.assertEqual(len(locations), 20)
        for place in locations:
            with self.subTest(place=place['id']):
                # An earlier QR receipt has already opened this card on the server.
                progress['scanned'].append(place['id'])
                page.evaluate('(progress)=>Accounts.apply(progress)', progress)
                page.evaluate('(id)=>focusPlace(id)', place['id'])
                page.evaluate("(point)=>{navigator.geolocation.getCurrentPosition=(ok)=>setTimeout(()=>ok({coords:{latitude:point.lat,longitude:point.lng,accuracy:5}}),0)}", place)
                progress['claimed'].append(place['id'])
                progress['totalXp'] += place['xp']
                progress['weeklyXp'] += place['xp']
                game.reply(page, progress=progress)
                page.locator('#locationBtn').click()
                page.wait_for_function('(id)=>state.claimed.includes(id)', arg=place['id'])
                self.assertEqual(page.evaluate('state.totalXp'), progress['totalXp'])
                request = page.evaluate('visitCalls.at(-1)')
                self.assertEqual(request['name'], 'qrandurid_claim_visit')
                self.assertEqual(request['parameters']['place_id'], place['id'])
                self.assertAlmostEqual(request['parameters']['latitude'], place['lat'])
                self.assertAlmostEqual(request['parameters']['longitude'], place['lng'])
                page.keyboard.press('Escape')
                calls = page.evaluate('visitCalls.length')
                page.locator('#locationBtn').click()
                self.assertEqual(page.evaluate('state.totalXp'), progress['totalXp'])
                self.assertEqual(page.evaluate('visitCalls.length'), calls)
        self.assertEqual(page.locator('#questClaimed').inner_text(), '20 / 50')

    def test_rejected_visit_cannot_award_xp_then_server_can_confirm_secret(self):
        page = self.page
        progress = page.evaluate('structuredClone(defaults)')
        progress['scanned'] = ['tammsaare']
        game.player(page, progress)
        point = page.evaluate('places.tammsaare')
        page.evaluate("focusPlace('tammsaare')")
        self.context.set_geolocation({'latitude': point['lat'], 'longitude': point['lng']})
        game.reply(page, error={'message': 'VISIT_TOO_FAR'})
        page.locator('#locationBtn').click()
        page.wait_for_function('!locationPending')
        self.assertEqual(page.evaluate('[state.totalXp,state.claimed]'), [0, []])
        self.assertEqual(page.locator('#sheetContent .rewardCard').count(), 0)
        progress['claimed'] = ['tammsaare']
        progress['totalXp'] = point['xp']
        progress['weeklyXp'] = point['xp']
        game.reply(page, progress=progress)
        page.locator('#locationBtn').click()
        page.wait_for_function("state.claimed.includes('tammsaare')")
        self.assertEqual(page.evaluate('state.totalXp'), point['xp'])
        self.assertTrue(page.locator('#sheetContent .secretReward').is_visible())
        self.assertEqual(page.locator('.secretReward h2').evaluate('(el)=>getComputedStyle(el).color'), 'rgb(255, 255, 255)')


if __name__ == '__main__':
    unittest.main()
