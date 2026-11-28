/* Official Apple/iTunes preview metadata, fetched only after an explicit click. */
window.MusicPreview = {
  cache: new Map(), inflight: new Map(), active: null, generation: 0, transport: 'fetch', serial: 0,
  text(value) { return String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); },
  normalize(value) {
    return String(value || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim().replace(/\s+/g, ' ');
  },
  title(value) {
    // Feature credits and a film reference do not identify a different recording.
    // Keep remix/live/acoustic/remaster/version qualifiers, so they cannot match originals.
    return this.normalize(String(value || '')
      .replace(/\s*[\[(](?:feat\.?|featuring|with)\s+[^\])]+[\])]/ig, '')
      .replace(/\s+(?:feat\.?|featuring)\s+.+$/ig, '')
      .replace(/\s*[\[(](?:from\s+|spider-man:)[^\])]+[\])]/ig, ''));
  },
  artist(value) {
    return this.normalize(String(value || '').split(/\s*,\s*|\s+(?:&|feat\.?|featuring|with|and|x)\s+/i)[0]);
  },
  officialUrl(value, audio = false) {
    try {
      const url = new URL(value);
      if (url.protocol !== 'https:' || url.username || url.password) return null;
      const host = url.hostname.toLowerCase();
      const trusted = audio ? (host === 'audio-ssl.itunes.apple.com' || host === 'mzstatic.com' || host.endsWith('.mzstatic.com'))
        : (host === 'music.apple.com' || host === 'itunes.apple.com');
      return trusted ? url.href : null;
    } catch (_) { return null; }
  },
  matchesTrack(song, track) {
    return track?.kind === 'song' && this.title(song.title) === this.title(track.trackName)
      && !!this.artist(song.artist) && this.artist(song.artist) === this.artist(track.artistName)
      && !!this.officialUrl(track.previewUrl, true) && !!this.officialUrl(track.trackViewUrl);
  },
  markup(song) {
    if (!song?.id || !song.title || !song.artist) return '';
    return `<div class="musicPreview" data-song-id="${this.text(song.id)}" data-preview-title="${this.text(song.title)}" data-preview-artist="${this.text(song.artist)}"><button type="button" class="btn blue musicPreviewButton" data-music-preview>KUULA KATKENDIT</button><p class="musicPreviewStatus" role="status" aria-live="polite">Kuula kuni 30 sekundit. Eelkuulamine sõltub loo saadavusest.</p><audio class="musicPreviewAudio" data-music-preview-audio controls preload="none" hidden aria-label="${this.text(song.title+' — '+song.artist+' eelkuulamine')}"></audio><a data-preview-attribution hidden target="_blank" rel="noopener noreferrer">Eelkuulamine Apple Musicust · ava lugu ↗</a></div>`;
  },
  async request(url) {
    if (this.transport === 'jsonp') return this.jsonp(url);
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 6000);
    try {
      const response = await fetch(url, { signal: controller.signal, credentials: 'omit', referrerPolicy: 'no-referrer' });
      if (!response.ok) {
        const error = new Error(response.status === 429 ? 'RATE_LIMIT' : 'PROVIDER_ERROR');
        error.providerResponse = true;
        throw error;
      }
      return await response.json();
    } catch (error) {
      if (error.providerResponse) throw error;
      // The official Search API also supports a callback when browser CORS is unavailable.
      const data = await this.jsonp(url);
      this.transport = 'jsonp';
      return data;
    } finally { clearTimeout(timer); }
  },
  jsonp(url) {
    return new Promise((resolve, reject) => {
      const callback = '__qranduridMusicPreview' + (++this.serial);
      const script = document.createElement('script');
      const target = new URL(url); target.searchParams.set('callback', callback);
      let timer;
      const cleanup = () => { clearTimeout(timer); script.remove(); delete window[callback]; };
      window[callback] = data => { cleanup(); resolve(data); };
      script.async = true; script.referrerPolicy = 'no-referrer'; script.src = target.href;
      script.onerror = () => { cleanup(); reject(new Error('PREVIEW_NETWORK')); };
      timer = setTimeout(() => { cleanup(); reject(new Error('PREVIEW_TIMEOUT')); }, 8000);
      document.head.appendChild(script);
    });
  },
  cacheKey(song) { return this.title(song.title) + '|' + this.normalize(song.artist); },
  async resolve(song) {
    const key = this.cacheKey(song);
    const cached = this.cache.get(key);
    if (cached && cached.expires > Date.now()) return cached.value;
    if (this.inflight.has(key)) return this.inflight.get(key);
    const promise = (async () => {
      for (const country of ['EE', 'US']) {
        const url = new URL('https://itunes.apple.com/search');
        url.search = new URLSearchParams({ term: `${song.title} ${song.artist}`, entity: 'song', media: 'music', limit: '25', country, lang: 'en_us' });
        const data = await this.request(url.href);
        if (!Array.isArray(data?.results)) throw new Error('INVALID_PREVIEW_RESPONSE');
        const track = data.results.slice(0, 100).find(item => this.matchesTrack(song, item));
        if (track) {
          const value = { url: this.officialUrl(track.previewUrl, true), link: this.officialUrl(track.trackViewUrl) };
          this.remember(key, value, 3600000);
          return value;
        }
      }
      this.remember(key, null, 120000);
      return null;
    })();
    this.inflight.set(key, promise);
    try { return await promise; }
    finally { this.inflight.delete(key); }
  },
  remember(key, value, ttl) {
    if (this.cache.size >= 90) this.cache.delete(this.cache.keys().next().value);
    this.cache.set(key, { value, expires: Date.now() + ttl });
  },
  stopAll(exceptNode = null) {
    if (this.active && !(exceptNode && exceptNode.contains(this.active.audio))) {
      this.generation++;
      this.active.audio.pause();
      try { this.active.audio.currentTime = 0; } catch (_) {}
      this.active.button.disabled = false;
      this.active.button.textContent = 'KUULA KATKENDIT';
      this.active = null;
    }
    for (const audio of document.querySelectorAll('[data-music-preview-audio]')) {
      if (exceptNode?.contains(audio)) continue;
      audio.pause();
      try { audio.currentTime = 0; } catch (_) {}
      const button = audio.closest('.musicPreview')?.querySelector('[data-music-preview]');
      if (button) { button.disabled = false; button.textContent = 'KUULA KATKENDIT'; }
    }
  },
  async play(button) {
    const block = button.closest('.musicPreview');
    const audio = block?.querySelector('audio');
    if (!block || !audio) return;
    if (this.active?.audio === audio && !audio.paused) { this.stopAll(); return; }
    this.stopAll();
    const generation = ++this.generation;
    const status = block.querySelector('.musicPreviewStatus');
    this.active = { block, audio, button };
    button.disabled = true; button.textContent = 'LAEN…';
    status.textContent = 'Otsin selle loo ametlikku eelkuulamist…';
    const song = { title: block.dataset.previewTitle, artist: block.dataset.previewArtist };
    try {
      const record = await this.resolve(song);
      if (generation !== this.generation || !block.isConnected) return;
      if (!record) {
        status.textContent = 'Selle loo eelkuulamine pole praegu saadaval. Ava lugu allolevas muusikateenuses.';
        return;
      }
      audio.src = record.url; audio.hidden = false;
      const attribution = block.querySelector('[data-preview-attribution]');
      attribution.href = record.link; attribution.hidden = false;
      audio.onplay = () => {
        if (!block.isConnected) { audio.pause(); return; }
        // Native controls may resume a retained player after navigation stopped it.
        // Re-register it and cancel a different player's pending metadata request.
        this.stopAll(block);
        this.active = { block, audio, button };
        button.textContent = 'PEATA KATKEND';
        status.textContent = 'Apple Musicu eelkuulamine · kuni 30 sekundit.';
      };
      audio.onpause = () => { button.textContent = 'KUULA KATKENDIT'; };
      audio.ontimeupdate = () => {
        if (audio.currentTime >= 30) { audio.pause(); audio.currentTime = 0; status.textContent = 'Eelkuulamine lõppes. Võid kuulata uuesti või avada terve loo.'; }
      };
      audio.onerror = () => {
        if (!block.isConnected) return;
        this.cache.delete(this.cacheKey(song));
        audio.pause(); status.textContent = 'Eelkuulamist ei saanud esitada. Proovi uuesti või ava lugu muusikateenuses.';
        button.disabled = false; button.textContent = 'PROOVI UUESTI';
      };
      try { await audio.play(); }
      catch (error) {
        if (generation !== this.generation || !block.isConnected) return;
        if (error?.name === 'NotAllowedError') status.textContent = 'Eelkuulamine on valmis. Vajuta mängija esitusnuppu.';
        else {
          this.cache.delete(this.cacheKey(song));
          status.textContent = 'Eelkuulamist ei saanud esitada. Proovi uuesti või ava lugu muusikateenuses.';
          button.textContent = 'PROOVI UUESTI';
        }
      }
    } catch (error) {
      if (generation !== this.generation || !block.isConnected) return;
      status.textContent = error?.message === 'RATE_LIMIT' ? 'Eelkuulamise teenuse päringulimiit on täis. Proovi veidi hiljem uuesti.' : 'Eelkuulamist ei saanud laadida. Kontrolli ühendust või ava lugu muusikateenuses.';
    } finally {
      if (generation === this.generation) { button.disabled = false; if (audio.paused && button.textContent !== 'PROOVI UUESTI') button.textContent = 'KUULA KATKENDIT'; }
    }
  },
  init() {
    document.addEventListener('click', event => {
      const button = event.target.closest('[data-music-preview]');
      if (button) this.play(button);
    });
    new MutationObserver(() => { if (this.active && !this.active.block.isConnected) this.stopAll(); })
      .observe(document.documentElement, { childList: true, subtree: true });
    document.addEventListener('visibilitychange', () => { if (document.hidden) this.stopAll(); });
    window.addEventListener('pagehide', () => this.stopAll());
  }
};
MusicPreview.init();
