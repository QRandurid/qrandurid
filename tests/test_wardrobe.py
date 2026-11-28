"""Tallinn poster sheets, theme filters and deterministic visit rewards."""
import unittest
import test_cosmetics as browser_support
import browser_game_support as game


class WardrobeTests(unittest.TestCase):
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
        self.page.locator('.nav button').nth(3).click()

    def tearDown(self):
        self.context.close()
        self.assertEqual(self.errors, [])

    def test_poster_sheets_themes_and_owned_filters(self):
        page = self.page
        self.assertEqual(page.evaluate('[skins.length,frames.length]'), [32, 24])
        self.assertEqual(page.locator('#skinsGrid .posterSprite').count(), 32)
        dimensions = page.evaluate("""async () => {const image=new Image();image.src='art/tallinn-posters-1.png';await image.decode();return [image.naturalWidth,image.naturalHeight]}""")
        self.assertEqual(dimensions[0], dimensions[1])
        self.assertGreaterEqual(dimensions[0], 1024)
        self.assertEqual(len(set(page.locator('#skinsGrid .posterSprite').evaluate_all('(els)=>els.map(e=>getComputedStyle(e).backgroundImage+e.style.backgroundPosition)'))), 32)
        page.locator('[data-collection=cyber]').click()
        self.assertTrue(page.locator('#skinsGrid button').count() > 0)
        self.assertTrue(all(t == 'Tulevik' for t in page.locator('#skinsGrid .collectionLabel').all_text_contents()))
        page.locator('.ownedToggle input').check()
        self.assertEqual(page.locator('#skinsGrid button').count(), 1)  # Owned Tallinn tram.
        page.locator('#frameTab').click()
        self.assertEqual(page.locator('#framesGrid button').count(), 0)  # Default frames are street/fantasy.
        self.assertTrue(page.locator('#framesGrid .emptyState').is_visible())
        page.locator('[data-collection=all]').click()
        self.assertEqual(page.locator('#framesGrid button').count(), 2)
        self.assertTrue(page.locator('.hero').is_hidden())
        page.locator('.nav button').first.click()
        self.assertTrue(page.locator('.hero').is_visible())

    def test_server_visit_response_unlocks_and_equips_milestone_rewards(self):
        page = self.page
        progress = page.evaluate("({...structuredClone(defaults),scanned:['oldtown','viru','telliskivi'],claimed:['oldtown','viru']})")
        game.player(page, progress)
        self.assertFalse(page.evaluate("state.frames.includes('f13')||state.skins.includes('s25')"))
        point = page.evaluate('places.telliskivi')
        progress['claimed'].append('telliskivi')
        progress['totalXp'] = sum(page.evaluate('(id)=>places[id].xp', place) for place in progress['claimed'])
        progress['frames'] += ['f14', 'f13']
        progress['skins'] += ['s25']
        game.reply(page, progress=progress)
        self.context.set_geolocation({'latitude': point['lat'], 'longitude': point['lng']})
        page.locator('.nav button').first.click()
        page.evaluate("focusPlace('telliskivi')")
        page.locator('#locationBtn').click()
        page.wait_for_function("state.claimed.includes('telliskivi')")
        self.assertTrue(page.evaluate("state.frames.includes('f14')&&state.frames.includes('f13')&&state.skins.includes('s25')"))
        self.assertEqual(page.locator('#styleGoalCount').inner_text(), '2 / 6')
        page.keyboard.press('Escape')
        page.evaluate("equipSkin('s25');equipFrame('f13')")
        self.assertEqual(page.evaluate('[state.equippedSkin,state.equippedFrame]'), ['s25', 'f13'])
        self.assertEqual(page.evaluate("Accounts.read(Accounts.storageKey()).equippedFrame"), 'f13')

    def test_server_owned_secret_and_visit_milestones_display_without_client_backfill(self):
        page = self.page
        progress = page.evaluate("({...structuredClone(defaults),claimed:Object.keys(places).filter(id=>id!=='tammsaare').slice(0,25)})")
        progress['scanned'] = progress['claimed'][:]
        # Receipt fields are supplied by the server; rendering must not invent them.
        progress['frames'] += ['f13','f14','f18','f19','f23']
        progress['skins'] += ['s25','s27','s29','s32']
        game.player(page, progress)
        self.assertFalse(page.evaluate("state.skins.includes('s31')||state.frames.includes('f24')"))
        self.assertEqual(page.locator('#styleGoalCount').inner_text(), '5 / 6')
        progress['claimed'].append('tammsaare')
        progress['scanned'].append('tammsaare')
        progress['skins'].append('s31')
        progress['frames'].append('f24')
        page.evaluate('(progress)=>Accounts.apply(progress)', progress)
        self.assertEqual(page.locator('#styleGoalCount').inner_text(), '6 / 6')
        page.locator('#skinRarity').select_option('SECRET')
        self.assertEqual(page.locator('#skinsGrid button').count(), 1)
        self.assertIn('Eesti vöökiri', page.locator('#skinsGrid').inner_text())
        page.locator('#frameTab').click()
        page.locator('#frameRarity').select_option('SECRET')
        self.assertEqual(page.locator('#framesGrid button').count(), 1)
        page.locator('#framesGrid button').click()
        page.locator('#sheetContent .btn').click()
        self.assertEqual(page.evaluate('state.equippedFrame'), 'f24')

    def test_new_frames_and_portraits_render_offline_at_mobile_sizes(self):
        page = self.page
        page.evaluate('navigator.serviceWorker.ready')
        page.wait_for_function('!!navigator.serviceWorker.controller')
        self.context.set_offline(True)
        page.reload(wait_until='load')
        page.locator('.nav button').nth(3).click()
        self.assertEqual(page.locator('#skinsGrid .posterSprite').count(), 32)
        for sheet in (1, 2):
            self.assertTrue(page.evaluate("async(sheet)=>{const image=new Image();image.src='art/tallinn-posters-'+sheet+'.png';await image.decode();return image.naturalWidth>0}", sheet))
        page.locator('#frameTab').click()
        page.wait_for_function("[...document.querySelectorAll('#framesGrid img')].every(i=>i.complete&&i.naturalWidth>0)")
        self.assertEqual(page.locator('#framesGrid button').count(), 24)
        for width in (320, 390, 1280):
            page.set_viewport_size({'width': width, 'height': 900})
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))


if __name__ == '__main__':
    unittest.main()
