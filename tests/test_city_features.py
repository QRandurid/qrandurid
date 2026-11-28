"""Music destinations, local Leaflet and opt-in device location."""
import unittest
from urllib.parse import urlparse, parse_qs, unquote
import test_cosmetics as browser_support


class CityFeaturesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        browser_support.CosmeticsTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        browser_support.CosmeticsTests.tearDownClass.__func__(cls)

    def setUp(self):
        self.context = self.browser.new_context(viewport={'width': 390, 'height': 844})
        self.context.route('https://**', lambda route: route.abort())
        self.page = self.context.new_page()
        self.errors = []
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.page.goto(self.url, wait_until='networkidle')

    def tearDown(self):
        self.context.close()
        self.assertEqual(self.errors, [])

    def test_every_song_has_three_encoded_destinations_in_catalog_profile_and_reward(self):
        page = self.page
        page.locator('.nav button').nth(4).click()
        songs = page.evaluate('songs')
        cards = page.locator('#musicGrid .musicCard')
        self.assertEqual(cards.count(), len(songs))
        for index, song in enumerate(songs):
            links = cards.nth(index).locator('.musicServices a')
            self.assertEqual(links.count(), 3)
            urls = [urlparse(link) for link in links.evaluate_all('(links)=>links.map(a=>a.href)')]
            self.assertEqual([u.netloc for u in urls], ['open.spotify.com', 'music.apple.com', 'soundcloud.com'])
            query = song['title']+' '+song['artist']
            self.assertEqual(parse_qs(urls[1].query)['term'], [query])
            self.assertEqual(parse_qs(urls[2].query)['q'], [query])
            if not song['spotifyId']:
                self.assertIn(query, unquote(urls[0].path))
        self.assertEqual(page.locator('#myProfile .musicServices a').count(), 3)
        page.evaluate("showRewards([{type:'song',item:songs[25],duplicate:false}])")
        self.assertEqual(page.locator('#sheetContent .musicServices a').count(), 3)
        for width in (320, 390, 1280):
            page.set_viewport_size({'width': width, 'height': 900})
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))

    def test_location_marker_tracks_device_and_can_be_stopped_without_awarding_xp(self):
        page = self.page
        self.assertTrue(page.evaluate("!!map && myLocationWatch===null && myLocationMarker===null"))
        self.context.grant_permissions(['geolocation'])
        self.context.set_geolocation({'latitude': 59.437, 'longitude': 24.75, 'accuracy': 12})
        before = page.evaluate('[state.totalXp,state.claimed.length]')
        page.locator('#locateMeBtn').click()
        page.wait_for_function('myLocationMarker?.getLatLng().lat===59.437')
        self.assertEqual(page.evaluate('myAccuracyCircle.getRadius()'), 12)
        self.context.set_geolocation({'latitude': 59.438, 'longitude': 24.751, 'accuracy': 20})
        page.wait_for_function('myLocationMarker?.getLatLng().lat===59.438')
        self.assertEqual(page.evaluate('[state.totalXp,state.claimed.length]'), before)
        page.locator('#locateMeBtn').click()
        self.assertTrue(page.evaluate('myLocationWatch===null && myLocationMarker===null && myAccuracyCircle===null'))
        self.assertIn('peatatud', page.locator('#myLocationStatus').inner_text())

    def test_directions_follow_selected_place_and_denied_location_does_not_block_them(self):
        page = self.page
        page.evaluate("scanPlace('rotermann');closeSheet()")
        place = page.evaluate('places.rotermann')
        links = page.locator('#mapDirections a').evaluate_all('(els)=>els.map(a=>a.href)')
        self.assertEqual(parse_qs(urlparse(links[0]).query)['destination'], [f"{place['lat']},{place['lng']}"])
        self.assertEqual(parse_qs(urlparse(links[1]).query)['daddr'], [f"{place['lat']},{place['lng']}"])
        page.evaluate("() => { navigator.geolocation.watchPosition=(_,onError)=>{setTimeout(()=>onError({code:1}),0);return 42}; }")
        page.locator('#locateMeBtn').click()
        page.wait_for_function("document.getElementById('myLocationStatus').textContent.includes('luba puudub')")
        self.assertEqual(page.locator('#mapDirections a').count(), 2)
        self.assertTrue(page.evaluate('myLocationWatch===null'))
