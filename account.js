/* Supabase owns passwords, email verification and session refresh. This module
   isolates guest/account saves and synchronizes private progress with CAS retries. */
window.Accounts = {
  client: null, user: null, busy: false, mode: 'signin', recovering: false,
  message: '', status: 'Salvestatud selles seadmes', view: '', generation: 0,
  changes: 0, syncing: false, timer: null, loading: false, freshAccount: false,
  initializing: true, sessionError: false, storageAvailable: true, deleting: false,
  storageKey() { return this.user ? `${KEY}:account:${this.user.id}` : KEY; },
  read(key, fallback = null) {
    try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch (_) { return fallback; }
  },
  write(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); return true; }
    catch (_) { this.status = 'Brauseri salvestusruum pole saadaval'; return false; }
  },
  apply(progress) {
    state = normalizeProgress(progress);
    activePlace = state.scanned.includes(activePlace) ? activePlace : state.scanned[0] || null;
    this.write(this.storageKey(), state);
    renderAll();
  },
  changed() {
    if (this.deleting) return;
    if (!this.user) { this.status = 'Salvestatud selles seadmes'; this.render(); return; }
    this.changes++;
    this.write(`${this.storageKey()}:pending`, true);
    this.status = navigator.onLine ? 'Pilvesalvestus ootel…' : 'Võrguühenduseta · salvestatud seadmes';
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.sync(), 700);
    this.render();
  },
  async restore(session, recovery = false) {
    const next = session?.user || null;
    this.recovering = !!next && (recovery || this.recovering);
    const recoveredSession = !!next && this.sessionError;
    if (next) this.sessionError = false;
    if (next?.id === this.user?.id) {
      if (recoveredSession) this.initializing = false;
      this.render();
      if (recoveredSession) window.dispatchEvent(new Event('accountchange'));
      return;
    }
    const generation = ++this.generation;
    if (document.getElementById('scannerOverlay').style.display === 'flex') closeScanner();
    closeSheet();
    clearTimeout(this.timer);
    this.user = next;
    this.loading = !!next;
    this.changes = 0;
    this.message = '';
    this.view = '';
    this.status = next ? 'Laen kontole salvestatud mängu…' : 'Salvestatud selles seadmes';
    const cached = this.read(this.storageKey());
    this.freshAccount = !!next && cached === null;
    this.apply(next ? cached || defaults : mergeProgress(defaults, cached || defaults, true));
    if (next) {
      try { await this.sync(generation); }
      finally { if (generation === this.generation) { this.loading = false; this.render(); window.dispatchEvent(new Event('accountchange')); } }
    } else { window.dispatchEvent(new Event('accountchange')); }
  },
  async sync(generation = this.generation) {
    if (!this.user || !this.client || this.syncing || this.deleting) return;
    if (!navigator.onLine) { this.status = 'Võrguühenduseta · salvestatud seadmes'; this.render(); return; }
    const userId = this.user.id, key = this.storageKey();
    this.syncing = true;
    try {
      for (let attempt = 0; attempt < 4; attempt++) {
        const { data: row, error } = await this.client.from('qrandurid_progress')
          .select('progress,version').eq('user_id', userId).maybeSingle();
        if (generation !== this.generation) return;
        if (error) throw error;
        const pending = this.read(`${key}:pending`, false);
        const local = normalizeProgress(state);
        const next = row ? this.freshAccount && !pending ? normalizeProgress(row.progress) : mergeProgress(row.progress, local, pending) : local;
        const changeNumber = this.changes;
        const payload = { progress: next, version: row ? row.version + 1 : 1 };
        const query = row
          ? this.client.from('qrandurid_progress').update(payload).eq('user_id', userId).eq('version', row.version)
          : this.client.from('qrandurid_progress').insert({ user_id: userId, ...payload });
        const result = await query.select('progress,version').maybeSingle();
        if (generation !== this.generation) return;
        if (result.error?.code === '23505' || (!result.error && !result.data)) continue;
        if (result.error) throw result.error;
        if (this.changes !== changeNumber) continue;
        this.write(`${key}:pending`, false);
        this.freshAccount = false;
        this.status = 'Pilve salvestatud ✓';
        this.apply(result.data.progress);
        if (document.getElementById('leaderSec').classList.contains('active')) window.Community?.refresh();
        return;
      }
      throw new Error('concurrent_update');
    } catch (_) {
      if (generation === this.generation) {
        this.status = 'Pilveühendus ebaõnnestus · mäng on selles seadmes alles';
      }
    } finally {
      this.syncing = false;
      if (generation === this.generation) this.render();
      else if (this.user) this.sync();
    }
  },
  setMode(mode) { this.mode = mode; this.message = ''; this.view = ''; this.render(); },
  authErrorMessage(error, mode) {
    const messages = {
      over_email_send_rate_limit: 'Kinnituskirjade saatmise limiit on täis. Proovi hiljem uuesti.',
      over_request_rate_limit: 'Liiga palju katseid. Oota veidi ja proovi uuesti.',
      email_address_not_authorized: 'Kinnituskirja ei saa sellele aadressile saata. Saidi haldaja peab seadistama Supabase’is oma SMTP-teenuse.',
      signup_disabled: 'Uute kontode loomine on praegu välja lülitatud. Võta ühendust saidi haldajaga.',
      email_provider_disabled: 'E-postiga kontod pole praegu lubatud. Võta ühendust saidi haldajaga.',
      email_address_invalid: 'Kontrolli e-posti aadressi. See aadress ei ole lubatud.',
      weak_password: 'Vali tugevam parool: vähemalt 10 tähemärki ning eri tüüpi märgid.',
      captcha_failed: 'Turvakontroll ebaõnnestus. Proovi uuesti; korduva vea korral võta ühendust saidi haldajaga.',
      email_not_confirmed: 'Kinnita esmalt oma e-posti aadress. Vaata ka rämpsposti.'
    };
    if (messages[error?.code]) return messages[error.code];
    if (error?.status >= 500) return 'Kontoteenuses tekkis serveriviga. Proovi hiljem uuesti; korduva vea korral peab saidi haldaja kontrollima Supabase’i Auth logisid ja e-posti saatmise seadeid.';
    if (error?.name === 'AuthRetryableFetchError' || error?.name === 'TypeError' || error?.name === 'TimeoutError' || error?.name === 'AbortError') {
      return 'Kontoteenusega ei saadud ühendust. Kontrolli võrguühendust ja proovi uuesti.';
    }
    if (error?.status === 429) return messages.over_request_rate_limit;
    const fallback = mode === 'signin' ? 'Sisselogimine ei õnnestunud. Kontrolli e-posti, parooli ja konto kinnitust.'
      : 'Toiming ei õnnestunud. Kontrolli andmeid ja võrguühendust ning proovi uuesti.';
    // Show only a bounded provider code, never raw responses or submitted data.
    const code = typeof error?.code === 'string' && /^[a-z][a-z0-9_]{0,63}$/.test(error.code) ? error.code : null;
    return code ? `${fallback} Veakood: ${code}.` : fallback;
  },
  async submit(event) {
    event.preventDefault();
    if (this.busy || !this.client) return;
    const form = event.target;
    if (!form.reportValidity()) return;
    const email = form.elements.email?.value.trim();
    const password = form.elements.password?.value;
    const mode = this.recovering ? 'password' : this.mode;
    this.busy = true; this.message = ''; this.render();
    try {
      const redirectTo = new URL('.', location.href).href;
      let result;
      if (mode === 'signup') result = await this.client.auth.signUp({ email, password, options: { emailRedirectTo: redirectTo } });
      else if (mode === 'recover') result = await this.client.auth.resetPasswordForEmail(email, { redirectTo });
      else if (mode === 'password') result = await this.client.auth.updateUser({ password });
      else result = await this.client.auth.signInWithPassword({ email, password });
      if (result.error) throw result.error;
      if (mode === 'recover') this.message = 'Kui selle e-postiga konto on olemas, saabub parooli muutmise link. Vaata ka rämpsposti.';
      else if (mode === 'signup' && !result.data.session) this.message = 'Vaata oma e-posti ja kinnita konto. Seejärel logi sisse.';
      else if (mode === 'password') { this.recovering = false; this.view = ''; this.message = 'Uus parool on salvestatud.'; }
      else { await this.restore(result.data.session); }
    } catch (error) {
      this.message = this.authErrorMessage(error, mode);
    } finally {
      if (form.elements.password) form.elements.password.value = '';
      this.busy = false; this.render();
    }
  },
  async deleteAccount() {
    if (this.busy || this.deleting || !this.client || !this.user) return;
    if (!confirm('Kas kustutan sinu konto ja kogu kontole salvestatud mängu jäädavalt? Seda ei saa tagasi võtta. Kasutatud QR-koodid jäävad kasutatuks.')) return;
    const userId = this.user.id, key = this.storageKey(), generation = this.generation;
    this.busy = this.deleting = true; this.message = ''; clearTimeout(this.timer); this.render();
    try {
      const { data, error } = await this.client.rpc('qrandurid_delete_account');
      if (error) throw error;
      if (data?.deleted !== true) throw new Error('delete_not_confirmed');
      // Remove only this account's caches. Other accounts and guest progress stay separate.
      for (const storageName of ['localStorage', 'sessionStorage']) {
        try {
          const storage = window[storageName];
          for (const name of Object.keys(storage)) {
            if (name === key || name.startsWith(key + ':')) storage.removeItem(name);
          }
        } catch (_) { /* Storage may be blocked by the browser. */ }
      }
      if (this.user?.id !== userId || this.generation !== generation) return;
      ++this.generation; // Ignore an in-flight progress save for the deleted account.
      for (const storageName of ['localStorage', 'sessionStorage']) {
        try {
          const storage = window[storageName];
          for (const name of Object.keys(storage)) {
            if (name === 'qrandurid-auth-session' || name.startsWith('qrandurid-auth-session-')) storage.removeItem(name);
          }
        } catch (_) { /* Confirmed server deletion must still complete locally. */ }
      }
      // After removing this session, SDK local sign-out also clears its in-memory state.
      try { await this.client.auth.signOut({ scope: 'local' }); } catch (_) {}
      this.recovering = false; this.sessionError = false;
      window.Community?.clearVoucher();
      await this.restore(null);
      this.message = 'Sinu konto ja kontole salvestatud mäng on kustutatud.';
      window.Community?.refresh();
    } catch (error) {
      if (this.user?.id === userId) this.message = String(error?.message || '').includes('ACCOUNT_REAUTH_REQUIRED')
        ? 'Konto kustutamiseks logi turvalisuse huvides uuesti sisse ja proovi uuesti.'
        : 'Konto kustutamise tulemust ei saanud kinnitada. Kontrolli ühendust ja proovi uuesti. Selle seadme salvestus säilib kuni kustutamise kinnituseni.';
    } finally {
      this.busy = this.deleting = false; this.render();
    }
  },
  async logout() {
    if (this.busy || !this.client) return;
    this.busy = true; this.render();
    // Switch back to the guest only after the SDK confirms session removal.
    try { const { error } = await this.client.auth.signOut({ scope: 'local' }); if (error) throw error; await this.restore(null); }
    catch (_) { this.message = 'Väljalogimine ei õnnestunud. Proovi uuesti.'; }
    finally { this.busy = false; this.render(); }
  },
  render() {
    const panel = document.getElementById('accountPanel');
    if (!panel) return;
    const view = this.initializing ? 'initializing' : this.sessionError && !this.user ? 'session-error' : !this.client ? 'unconfigured' : this.recovering ? 'password' : this.user ? `user:${this.user.id}` : this.mode;
    document.getElementById('profileAccountLabel').textContent = this.user ? 'MINU KONTO' : 'KÜLALINE';
    document.getElementById('saveStatus').textContent = this.status;
    if (view !== this.view) {
      this.view = view;
      if (view === 'initializing') {
        panel.innerHTML = '<h3>Taastan sisselogimist…</h3><p>Ootan sinu konto sessiooni. Parooli pole vaja uuesti sisestada.</p>';
      } else if (view === 'session-error') {
        panel.innerHTML = '<h3>Taastan sinu kontot</h3><p>Kontoteenusega ei saadud ühendust. Ühenda Internetiga ja proovi sessiooni taastada.</p><button class="btn primary" onclick="Accounts.restoreSession()">TAASTA ÜHENDUS</button><p id="accountMessage" role="status"></p>';
      } else if (view === 'unconfigured') {
        panel.innerHTML = '<h3>Sinu mäng jääb alles</h3><p>Edenemine salvestub automaatselt selles brauseris. E-posti ja parooliga pilvesalvestus pole veel ühendatud.</p>';
      } else if (this.user && !this.recovering) {
        panel.innerHTML = `<h3>Minu konto</h3><p class="accountEmail">${esc(this.user.email || '')}</p><p>Kohad, XP, skinid, laulud ja raamid salvestatakse sinu kontole.</p><div class="miniActions"><button id="syncAccountBtn" class="btn primary" onclick="Accounts.sync()">SALVESTA PILVE</button><button id="logoutAccountBtn" class="btn" onclick="Accounts.logout()">LOGI VÄLJA</button></div><p id="accountMessage" role="status"></p><div class="accountDanger"><p>Konto kustutamine eemaldab jäädavalt konto ja kontole salvestatud mängu.</p><button id="deleteAccountBtn" class="btn dangerButton" onclick="Accounts.deleteAccount()">KUSTUTA KONTO JÄÄDAVALT</button></div>`;
      } else {
        const passwordOnly = view === 'password', recover = view === 'recover', signup = view === 'signup';
        panel.innerHTML = `<h3>${passwordOnly ? 'Vali uus parool' : recover ? 'Unustasid parooli?' : signup ? 'Loo oma konto' : 'Jätka oma seiklust'}</h3><p>${passwordOnly ? 'Uus parool peab sisaldama vähemalt 10 tähemärki.' : 'Logi sisse ja jätka sama mängu ka teises seadmes. Sinu edenemine salvestub kontole.'}</p><form id="accountForm" onsubmit="Accounts.submit(event)">${passwordOnly ? '' : '<label>E-post<input name="email" type="email" autocomplete="email" required maxlength="254" placeholder="sina@näide.ee"></label>'}${recover ? '' : `<label>Parool<input name="password" type="password" autocomplete="${signup || passwordOnly ? 'new-password' : 'current-password'}" required minlength="${signup || passwordOnly ? 10 : 1}" maxlength="128" ${signup || passwordOnly ? 'placeholder="Vähemalt 10 tähemärki"' : ''}></label>`}<button class="btn primary" type="submit">${passwordOnly ? 'SALVESTA UUS PAROOL' : recover ? 'SAADA TAASTAMISLINK' : signup ? 'LOO KONTO' : 'LOGI SISSE'}</button></form><div class="accountLinks">${passwordOnly ? '' : `<button onclick="Accounts.setMode('${signup || recover ? 'signin' : 'signup'}')">${signup || recover ? 'Tagasi sisselogimise juurde' : 'Loo uus konto'}</button>${recover ? '' : '<button onclick="Accounts.setMode(\'recover\')">Unustasin parooli</button>'}`}</div><p id="accountMessage" role="status"></p>`;
      }
    }
    const message = document.getElementById('accountMessage');
    if (message) message.textContent = this.message;
    for (const button of panel.querySelectorAll('button')) button.disabled = this.busy;
    const deleteButton = document.getElementById('deleteAccountBtn');
    if (deleteButton) deleteButton.disabled = this.busy || this.loading;
    if (!this.storageAvailable && !panel.querySelector('#accountStorageWarning')) {
      panel.insertAdjacentHTML('beforeend', '<p id="accountStorageWarning" role="status">Brauser ei luba püsivat salvestamist. Sisselogimise säilitamiseks luba selle saidi salvestusruum ja ava mäng tavalises brauseriaknas.</p>');
    }
    const retry = document.getElementById('retrySync');
    retry.hidden = !this.user;
    retry.disabled = this.syncing;
  },
  async restoreSession() {
    if (!this.client) return;
    this.initializing = true; this.sessionError = false; this.render();
    window.dispatchEvent(new Event('accountchange'));
    let timeout;
    try {
      const { data, error } = await Promise.race([
        this.client.auth.getSession(),
        new Promise((_, reject) => { timeout = setTimeout(() => reject(new Error('session_restore_timeout')), 15000); })
      ]);
      if (error) throw error;
      await this.restore(data.session);
    } catch (_) {
      // A temporary refresh/network failure is not a user-requested logout.
      this.sessionError = true;
      this.status = 'Kontoteenuse ühendus on ajutiselt katkenud';
    } finally {
      clearTimeout(timeout);
      this.initializing = false; this.render();
      window.dispatchEvent(new Event('accountchange'));
    }
  },
  async init() {
    const config = window.QRANDURID_ACCOUNT_CONFIG || {};
    try {
      const url = new URL(config.supabaseUrl);
      if (url.protocol !== 'https:' || !config.publishableKey || !window.supabase) throw new Error('not_configured');
      // Only the public publishable/anon key belongs in a static website.
      const key = config.publishableKey;
      if (!key.startsWith('sb_publishable_')) {
        const claims = JSON.parse(atob(key.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
        if (claims.role !== 'anon') throw new Error('private_key');
      }
      let persistentStorage;
      try {
        persistentStorage = window.localStorage;
        const probe = 'qrandurid-storage-check';
        persistentStorage.setItem(probe, '1'); persistentStorage.removeItem(probe);
      } catch (_) { this.storageAvailable = false; persistentStorage = undefined; }
      this.client = window.supabase.createClient(url.href, key, {
        auth: { persistSession: this.storageAvailable, autoRefreshToken: true, detectSessionInUrl: true,
          ...(persistentStorage ? { storage: persistentStorage } : {}), storageKey: 'qrandurid-auth-session' },
        global: { fetch: (url, options) => fetch(url, { ...options, signal: options?.signal || AbortSignal.timeout(15000) }) }
      });
      this.client.auth.onAuthStateChange((event, session) => {
        // Avoid calling other SDK operations inside its authentication lock.
        // Initial-session errors are handled by restoreSession, not as a logout.
        if (event === 'INITIAL_SESSION' || (!session && event !== 'SIGNED_OUT')) return;
        setTimeout(() => this.restore(session, event === 'PASSWORD_RECOVERY'), 0);
      });
      await this.restoreSession();
    } catch (_) { this.initializing = false; this.status = 'Kontoteenus pole seadistatud'; }
    this.render();
    window.addEventListener('online', () => { if (this.sessionError) this.restoreSession(); else this.sync(); });
    window.addEventListener('offline', () => { if (this.user) this.status = 'Võrguühenduseta · salvestatud seadmes'; this.render(); });
  }
};
Accounts.ready = Accounts.init();
