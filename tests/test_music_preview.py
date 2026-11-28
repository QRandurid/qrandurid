"""Preview UI contracts with controlled Apple metadata and mocked audio playback.

These tests do not prove the live availability of every catalog recording.
"""
import json
from urllib.parse import parse_qs, urlparse
import unittest
import test_cosmetics as browser_support


class MusicPreviewTests(unittest.TestCase):
    setUpClass = classmethod(browser_support.CosmeticsTests.setUpClass.__func__)
    tearDownClass = classmethod(browser_support.CosmeticsTests.tearDownClass.__func__)

    def setUp(self):
        self.context = self.browser.new_context(viewport={'width': 390, 'height': 844})
        self.context.route('https://**', lambda route: route.abort())
        self.context.add_init_script('''
          window.previewPlayCalls = 0; window.previewPauseCalls = 0;
          Object.defineProperty(HTMLMediaElement.prototype, 'play', {configurable:true,value:function(){
            window.previewPlayCalls++; this.testPlaying=true; this.dispatchEvent(new Event('play'));
            return Promise.resolve();
          }});
          Object.defineProperty(HTMLMediaElement.prototype, 'pause', {configurable:true,value:function(){
            window.previewPauseCalls++; this.testPlaying=false; this.dispatchEvent(new Event('pause'));
          }});
          Object.defineProperty(HTMLMediaElement.prototype, 'paused', {configurable:true,get:function(){return !this.testPlaying;}});
        ''')
        self.page = self.context.new_page()
        self.errors = []
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.requests = []
        self.jsonp_only = False
        self.delayed_route = None
        self.delay = False
        self.results = [self.track()]
        self.context.route('https://itunes.apple.com/search?**', self.provider)
        self.page.goto(self.url, wait_until='networkidle')
        self.page.wait_for_function('typeof MusicPreview!=="undefined"')

    def tearDown(self):
        self.context.close()
        self.assertEqual(self.errors, [])

    @staticmethod
    def track(**overrides):
        value = dict(kind='song', trackName='Midnight City', artistName='M83',
                     previewUrl='https://audio-ssl.itunes.apple.com/itunes-assets/AudioPreview/test-fixture.m4a',
                     trackViewUrl='https://music.apple.com/ee/album/test-fixture/123?i=456')
        value.update(overrides)
        return value

    def provider(self, route):
        query = parse_qs(urlparse(route.request.url).query)
        self.requests.append(query)
        if self.delay:
            self.delayed_route = route
            return
        if self.jsonp_only and 'callback' not in query:
            route.abort(); return
        self.respond(route)

    def respond(self, route):
        query = parse_qs(urlparse(route.request.url).query)
        body = json.dumps(dict(resultCount=len(self.results), results=self.results))
        if 'callback' in query:
            body = query['callback'][0] + '(' + body + ');'
        route.fulfill(status=200, content_type='application/javascript' if 'callback' in query else 'application/json',
                      headers={'access-control-allow-origin': '*'}, body=body)

    def profile(self, song=0):
        self.page.evaluate('(index)=>showPlayer({name:"Päris mängija",totalXp:100,cards:3,skin:skins[0],song:songs[index]})', song)
        return self.page.locator('#sheetContent .musicPreview')

    def test_all_catalog_songs_have_preview_controls_without_autoplay_or_queries(self):
        count = self.page.evaluate('songs.length')
        self.assertEqual(count, 45)
        for index in range(count):
            block = self.profile(index)
            self.assertEqual(block.locator('[data-music-preview]').count(), 1)
            self.assertTrue(block.locator('audio').is_hidden())
            self.assertEqual(self.page.locator('#sheetContent .musicServices a').count(), 3)
        self.assertEqual(self.requests, [])
        self.assertEqual(self.page.evaluate('previewPlayCalls'), 0)

    def test_explicit_click_plays_matching_official_preview_and_close_stops_it(self):
        block = self.profile()
        block.locator('button').click()
        self.page.wait_for_function('previewPlayCalls===1')
        self.assertTrue(block.locator('audio').is_visible())
        self.assertEqual(block.locator('audio').get_attribute('src'), self.results[0]['previewUrl'])
        self.assertEqual(block.locator('[data-preview-attribution]').get_attribute('href'), self.results[0]['trackViewUrl'])
        self.assertEqual(self.requests[0]['term'], ['Midnight City M83'])
        self.page.keyboard.press('Escape')
        self.assertTrue(self.page.evaluate('MusicPreview.active===null'))
        self.assertGreater(self.page.evaluate('previewPauseCalls'), 0)

    def test_wrong_artist_version_and_untrusted_media_never_play(self):
        self.results = [self.track(artistName='M83 Tribute Band'), self.track(trackName='Midnight City (Live)'),
                        self.track(trackName='Midnight City (Remix)'),
                        self.track(previewUrl='https://evil.test/audio.m4a')]
        block = self.profile()
        block.locator('button').click()
        self.page.wait_for_function('MusicPreview.inflight.size===0')
        self.assertEqual(self.page.evaluate('previewPlayCalls'), 0)
        self.assertTrue(block.locator('audio').is_hidden())
        self.assertIn('pole praegu saadaval', block.locator('.musicPreviewStatus').inner_text())
        self.assertEqual(len(self.requests), 2)  # Estonia, then US availability fallback.
        self.assertTrue(self.page.evaluate("MusicPreview.matchesTrack({title:'Heroes (we could be)',artist:'Alesso feat. Tove Lo'}, {kind:'song',trackName:'Heroes (we could be) [feat. Tove Lo]',artistName:'Alesso',previewUrl:'https://audio-ssl.itunes.apple.com/preview.m4a',trackViewUrl:'https://music.apple.com/album/123'})"))

    def test_cors_failure_uses_official_jsonp_and_cleans_callback(self):
        self.jsonp_only = True
        block = self.profile()
        block.locator('button').click()
        self.page.wait_for_function('previewPlayCalls===1')
        self.assertEqual(self.page.evaluate('MusicPreview.transport'), 'jsonp')
        self.assertEqual(len(self.requests), 2)
        self.assertIn('callback', self.requests[1])
        self.assertEqual(self.page.evaluate("Object.keys(window).filter(key=>key.startsWith('__qranduridMusicPreview')).length"), 0)
        self.assertEqual(self.page.locator('script[src*="callback=__qranduridMusicPreview"]').count(), 0)

    def test_closed_profile_cannot_start_audio_after_delayed_metadata(self):
        self.delay = True
        block = self.profile()
        block.locator('button').click()
        self.page.wait_for_function('MusicPreview.inflight.size===1')
        self.assertIsNotNone(self.delayed_route)
        self.page.keyboard.press('Escape')
        self.respond(self.delayed_route)
        self.page.wait_for_function('MusicPreview.inflight.size===0')
        self.assertEqual(self.page.evaluate('previewPlayCalls'), 0)
        self.assertTrue(self.page.evaluate('MusicPreview.active===null'))

    def test_failed_media_can_refresh_metadata_and_preview_stops_at_thirty_seconds(self):
        block = self.profile()
        block.locator('button').click()
        self.page.wait_for_function('previewPlayCalls===1')
        block.locator('audio').evaluate("audio=>audio.dispatchEvent(new Event('error'))")
        self.assertEqual(self.page.evaluate('MusicPreview.cache.size'), 0)
        self.assertIn('ei saanud esitada', block.locator('.musicPreviewStatus').inner_text())
        self.results = [self.track(previewUrl='https://audio-ssl.itunes.apple.com/itunes-assets/AudioPreview/fresh-test-fixture.m4a')]
        block.locator('button').click()
        self.page.wait_for_function('previewPlayCalls===2')
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(block.locator('audio').get_attribute('src'), self.results[0]['previewUrl'])
        block.locator('audio').evaluate("audio=>{audio.currentTime=31;audio.dispatchEvent(new Event('timeupdate'));}")
        self.assertTrue(block.locator('audio').evaluate('audio=>audio.paused'))
        self.assertEqual(block.locator('audio').evaluate('audio=>audio.currentTime'), 0)

    def test_same_song_profile_render_preserves_player_and_navigation_stops_audio(self):
        self.page.locator('.nav button').nth(5).click()
        block = self.page.locator('#myProfile .musicPreview')
        block.locator('button').click()
        self.page.wait_for_function('previewPlayCalls===1')
        self.page.evaluate("window.currentPreviewNode=document.querySelector('#myProfile .musicPreview');renderProfile()")
        self.assertTrue(self.page.evaluate("window.currentPreviewNode===document.querySelector('#myProfile .musicPreview')"))
        self.assertEqual(self.page.evaluate('previewPlayCalls'), 1)
        self.page.evaluate('Accounts.apply({...structuredClone(state),totalXp:state.totalXp+100})')
        self.assertTrue(self.page.evaluate("window.currentPreviewNode===document.querySelector('#myProfile .musicPreview')"))
        self.assertFalse(block.locator('audio').evaluate('(audio)=>audio.paused'))
        self.page.locator('.nav button').first.click()
        self.assertTrue(block.locator('audio').evaluate('(audio)=>audio.paused'))
        self.assertTrue(self.page.evaluate('MusicPreview.active===null'))

    def test_switching_equipped_song_stops_detached_audio_and_other_profile_has_its_song(self):
        self.page.locator('.nav button').nth(5).click()
        self.page.locator('#myProfile .musicPreview button').click()
        self.page.wait_for_function('previewPlayCalls===1')
        self.page.evaluate("window.previousPreviewAudio=document.querySelector('#myProfile .musicPreview audio');state.songs.push('m2');equipSong('m2')")
        self.page.wait_for_function('previousPreviewAudio.paused')
        self.assertEqual(self.page.locator('#myProfile .musicPreview').get_attribute('data-song-id'), 'm2')
        other = self.profile(25)
        self.assertEqual(other.get_attribute('data-song-id'), 'm26')
        self.assertEqual(other.get_attribute('data-preview-title'), 'Öölaps!')
        self.assertIn('Öölaps!', self.page.locator('#sheetContent .profileSong').inner_text())
        self.assertEqual(self.page.evaluate('previewPlayCalls'), 1)

    def test_native_controls_resume_after_navigation_then_removed_player_stops(self):
        self.page.locator('.nav button').nth(5).click()
        self.page.locator('#myProfile .musicPreview button').click()
        self.page.wait_for_function('previewPlayCalls===1')
        self.page.locator('.nav button').first.click()
        self.assertTrue(self.page.evaluate('MusicPreview.active===null'))
        self.page.locator('.nav button').nth(5).click()
        self.page.evaluate("window.nativePreviewAudio=document.querySelector('#myProfile .musicPreview audio');nativePreviewAudio.play()")
        self.assertTrue(self.page.evaluate('MusicPreview.active?.audio===nativePreviewAudio'))
        self.assertFalse(self.page.evaluate('nativePreviewAudio.paused'))
        self.page.evaluate("nativePreviewAudio.closest('.musicPreview').remove()")
        self.page.wait_for_function('nativePreviewAudio.paused')
        self.assertTrue(self.page.evaluate('MusicPreview.active===null'))
        self.assertEqual(len(self.requests), 1)

    def test_native_resume_cancels_another_players_pending_preview(self):
        self.page.locator('.nav button').nth(5).click()
        self.page.locator('#myProfile .musicPreview button').click()
        self.page.wait_for_function('previewPlayCalls===1')
        self.delay = True
        self.profile(1).locator('button').click()
        self.page.wait_for_function('MusicPreview.inflight.size===1')
        self.assertIsNotNone(self.delayed_route)
        self.page.evaluate("window.nativePreviewAudio=document.querySelector('#myProfile .musicPreview audio');nativePreviewAudio.play()")
        self.results = [self.track(trackName='Blinding Lights', artistName='The Weeknd')]
        self.respond(self.delayed_route)
        self.page.wait_for_function('MusicPreview.inflight.size===0')
        self.assertEqual(self.page.evaluate('previewPlayCalls'), 2)
        self.assertTrue(self.page.evaluate('MusicPreview.active?.audio===nativePreviewAudio'))
        self.assertFalse(self.page.evaluate('nativePreviewAudio.paused'))
