/* Public account profiles and atomic, server-redeemed QR vouchers. */
window.Community = {
  rows: [], status: 'loading', busy: false, pending: null, request: 0,
  async refresh() {
    const request = ++this.request;
    if (window.Accounts?.initializing) { this.status='initializing'; this.rows=[]; this.render(); return; }
    if (window.Accounts?.sessionError && !window.Accounts.user) { this.status='session-error'; this.rows=[]; this.render(); return; }
    if (!window.Accounts?.user) {
      this.status = 'guest'; this.rows = []; this.render(); return;
    }
    const client = window.Accounts?.client;
    if (!client) { this.status = 'unavailable'; this.rows = []; this.render(); return; }
    this.status = 'loading'; this.render();
    try {
      const { data, error } = await client.rpc('qrandurid_leaderboard');
      if (error || !Array.isArray(data)) throw error || new Error('invalid_response');
      if (request !== this.request) return;
      this.rows = data.slice(0, 30).map(row => ({
        id: String(row.user_id), name: String(row.username || 'Mängija').slice(0, 20),
        totalXp: Math.max(0, Math.min(1e9, Number(row.total_xp) || 0)),
        cards: Math.max(0, Math.min(placeCount, Number(row.cards) || 0)),
        skin: skins.find(s => s.id === row.skin) || skins[0],
        frame: frames.find(f => f.id === row.frame) || null,
        song: songs.find(s => s.id === row.song) || null
      }));
      this.status = 'ready';
    } catch (_) {
      if (request !== this.request) return;
      this.rows = []; this.status = 'error';
    }
    this.render();
  },
  render() {
    const list = document.getElementById('leaderList');
    if (!list) return;
    if(window.Accounts?.initializing){document.getElementById('leaderAccountDetails').hidden=true;list.innerHTML='<p class="notice" role="status">Taastan sisselogimist…</p>';return;}
    if(window.Accounts?.sessionError&&!window.Accounts.user){document.getElementById('leaderAccountDetails').hidden=true;list.innerHTML='<section class="leaderGate"><h3>Taastan sinu kontot</h3><p>Kontoteenuse ühendus katkes. Proovi sessiooni taastada, et jätkata oma kontoga.</p><button class="btn primary" onclick="Accounts.restoreSession()">TAASTA ÜHENDUS</button></section>';return;}
    const guest = !window.Accounts?.user;
    document.getElementById('leaderAccountDetails').hidden = guest;
    if (guest) {
      list.innerHTML = `<section class="leaderGate" aria-labelledby="leaderGateTitle"><span class="tag rare">LIITU MÄNGIJATEGA</span><h3 id="leaderGateTitle">Edetabeli nägemiseks loo konto</h3><p>Loo tasuta konto või logi sisse, et näha päris mängijate tulemusi ja lisada edetabelisse enda oma.</p><div class="miniActions"><button id="leaderCreateAccount" class="btn primary" onclick="Community.openAccount('signup')">LOO KONTO</button><button class="btn" onclick="Community.openAccount('signin')">MUL ON JUBA KONTO</button></div></section>`;
      return;
    }
    const messages = {
      loading: 'Laen mängijate edetabelit…',
      unavailable: 'Edetabel vajab ühendust kontoteenusega.',
      error: 'Edetabelit ei saanud laadida. Proovi uuesti. Kui viga kordub, peab haldaja kontrollima Supabase’i seadistust.'
    };
    if (this.status !== 'ready') {
      list.innerHTML = `<p class="notice" role="status">${messages[this.status] || messages.error}</p>`;
      return;
    }
    if (!this.rows.length) {
      list.innerHTML = '<p class="notice">Edetabelis pole veel mängijaid. Logi sisse ja salvesta oma mäng pilve.</p>';
      return;
    }
    list.innerHTML = this.rows.map((row, index) => {
      const p = { ...row, me: row.id === window.Accounts?.user?.id, level: Math.floor(row.totalXp / 500) + 1 };
      return `<div class="leaderRow ${p.me ? 'me' : ''}" role="button" tabindex="0" data-player="${index}"><div class="rank">#${index + 1}</div><div class="avatar">${avatarArt(p.skin, p.frame)}</div><div><div class="leaderName">${esc(p.name)}${p.me ? ' • SINA' : ''}</div><div class="leaderMeta">LEVEL ${p.level} • ${p.cards} KAARTI</div></div><div class="leaderXp">${p.totalXp}<div style="font-size:8px;color:var(--muted)">KOKKU XP</div></div></div>`;
    }).join('');
    for (const element of list.querySelectorAll('[data-player]')) {
      element.addEventListener('click', () => {
        const row = this.rows[Number(element.dataset.player)];
        if (row) showPlayer({ ...row, level: Math.floor(row.totalXp / 500) + 1 });
      });
    }
  },
  openAccount(mode) {
    closeSheet();
    navTo('profileSec', document.querySelector('.nav button:last-child'));
    window.Accounts?.setMode(mode === 'signup' ? 'signup' : 'signin');
    document.querySelector('#accountForm [name=email]')?.focus({ preventScroll: true });
  },
  tokenFromUrl(value) {
    try {
      const url = new URL(value);
      const current = new URL('.', location.href);
      const official = url.origin === 'https://qrandurid.github.io' && url.pathname.replace(/\/+$/, '') === '/qrandurid';
      const sameSite = location.protocol === 'https:' && url.origin === current.origin && url.pathname === current.pathname;
      const token = new URLSearchParams(url.hash.slice(1)).get('redeem');
      return url.protocol === 'https:' && (official || sameSite) && /^[a-f0-9]{64}$/.test(token || '') ? token : null;
    } catch (_) { return null; }
  },
  offer(token) {
    if (!/^[a-f0-9]{64}$/.test(token || '') || this.busy) return;
    this.pending = token;
    // Keep scanned vouchers through a reload/login, without sending them to HTTP logs.
    const url = new URL(location.href); url.hash = 'redeem=' + token;
    history.replaceState(null, '', url);
    this.prompt();
  },
  prompt() {
    if (!this.pending || this.busy) return;
    if(window.Accounts?.initializing)return;
    if(window.Accounts?.sessionError&&!window.Accounts.user){openSheet('<div class="cosmeticDetail"><h2>Taastan sinu kontot</h2><p>Enne koodi kasutamist taasta ühendus oma kontoga. Koodi pole veel kasutatud.</p><button class="btn primary" onclick="Accounts.restoreSession()">TAASTA ÜHENDUS</button></div>');return;}
    const loggedIn = !!window.Accounts?.user;
    openSheet(`<div class="cosmeticDetail"><span class="tag rare">ÜHEKORDNE QR-KOOD</span><h2>Viis juhuslikku sihtkohta</h2><p>Kood avab 5 erinevat juhuslikku kohta. Kui võimalik, valitakse seni avamata kohad. Kohapealse XP saad endiselt külastusega.</p><p>Koodi saab kasutada ainult üks mängija ühe korra.</p><p id="qrMessage" role="status">${loggedIn ? 'Vajuta allolevat nuppu, et kood oma kontol kasutada.' : 'Koodi kasutamiseks logi esmalt sisse. Koodi pole veel kasutatud.'}</p><button id="redeemQrBtn" class="btn primary" onclick="${loggedIn ? 'Community.redeem()' : 'Community.signIn()'}">${loggedIn ? 'AVA 5 KOHTA' : 'LOGI SISSE'}</button></div>`);
  },
  signIn() {
    closeSheet(); navTo('profileSec', document.querySelector('.nav button:last-child'));
  },
  clearVoucher() {
    this.pending = null;
    const url = new URL(location.href);
    if (new URLSearchParams(url.hash.slice(1)).has('redeem')) { url.hash = ''; history.replaceState(null, '', url); }
  },
  async redeem() {
    const accounts = window.Accounts;
    if (!this.pending || this.busy) return;
    if (!accounts?.user || !accounts.client) { this.prompt(); return; }
    const message = document.getElementById('qrMessage');
    if (accounts.loading || accounts.syncing) {
      if (message) message.textContent = 'Oota, kuni konto mäng on laetud, ja proovi uuesti.';
      return;
    }
    const generation = accounts.generation, token = this.pending;
    this.busy = true;
    const button = document.getElementById('redeemQrBtn'); if (button) button.disabled = true;
    if (message) message.textContent = 'Kontrollin koodi…';
    try {
      const { data, error } = await accounts.client.rpc('qrandurid_redeem_qr', { token });
      if (error) throw error;
      if (generation !== accounts.generation) return;
      if (!data || !Array.isArray(data.places) || data.places.length !== 5 || new Set(data.places).size !== 5 || data.places.some(id => !Object.hasOwn(places, id)) || !data.progress || typeof data.progress !== 'object' || Array.isArray(data.progress) || !Array.isArray(data.progress.scanned)) throw new Error('QR_INVALID_RESPONSE');
      // The receipt may list places from before a server reset. Only the current
      // server progress grants ownership; replaying a spent voucher grants nothing.
      const merged = mergeProgress(data.progress, state, true);
      accounts.apply(merged);
      accounts.changed();
      this.clearVoucher();
      openSheet(`<div class="cosmeticDetail"><span class="tag rare">${data.replayed ? 'KOOD ON JUBA SINU KONTOL KASUTATUD' : '5 JUHUSLIKKU KOHTA'}</span><h2>${data.replayed ? 'Koodi varasem tulemus' : 'Sinu järgmised peatused'}</h2><ul class="qrPlaces">${data.places.map(id => `<li>${esc(places[id].name)}</li>`).join('')}</ul><p>${data.replayed ? 'Kood on juba kasutatud. Uusi kohti ega preemiat ei lisatud.' : 'Kohad on sinu kontol salvestatud. See kood on nüüd kasutatud.'}</p></div>`);
      this.refresh();
    } catch (error) {
      if (generation !== accounts.generation) return;
      const used = String(error?.message || '').includes('QR_ALREADY_USED');
      const invalid = String(error?.message || '').includes('QR_INVALID');
      const target = document.getElementById('qrMessage');
      if (target) target.textContent = used ? 'See QR-kood on juba kasutatud.' : invalid ? 'See QR-kood ei kehti.' : 'Koodi ei saanud kontrollida. Kontrolli ühendust ja proovi uuesti. Kadunud vastuse korral saab sama konto algse tulemuse taastada.';
      if (used || invalid) { this.clearVoucher(); if (button) button.hidden = true; }
    } finally {
      this.busy = false; if (button) button.disabled = false;
    }
  },
  init() {
    const token = new URLSearchParams(location.hash.slice(1)).get('redeem');
    if (/^[a-f0-9]{64}$/.test(token || '')) this.pending = token;
    this.refresh();
    if (this.pending) this.prompt();
    window.addEventListener('accountchange', () => {
      this.render();
      if (this.pending) this.prompt();
      this.refresh();
    });
    window.addEventListener('hashchange', () => {
      const next = new URLSearchParams(location.hash.slice(1)).get('redeem');
      if (/^[a-f0-9]{64}$/.test(next || '')) this.offer(next);
    });
  }
};
Community.init();
