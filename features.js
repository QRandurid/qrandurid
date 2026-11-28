/* Shared music destinations and opt-in location display. No location is persisted. */
function musicLinks(song) {
  const query = encodeURIComponent(`${song.title} ${song.artist}`);
  const platforms = [
    ['Spotify', song.spotifyId ? `https://open.spotify.com/track/${encodeURIComponent(song.spotifyId)}` : `https://open.spotify.com/search/${query}`],
    ['Apple Music', `https://music.apple.com/search?term=${query}`],
    ['SoundCloud', `https://soundcloud.com/search/sounds?q=${query}`]
  ];
  return `<div class="musicServices" aria-label="Otsi või ava lugu muusikateenuses">${platforms.map(([name, url]) => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer" aria-label="${esc(name+': '+song.title+' — '+song.artist)}">${name} ↗</a>`).join('')}</div>`;
}
function directionsLinks(place) {
  const coordinates = `${place.lat},${place.lng}`;
  return `<a class="btn" href="https://www.google.com/maps/dir/?api=1&destination=${coordinates}&travelmode=walking" target="_blank" rel="noopener noreferrer" aria-label="Google Maps: ${esc(place.name)}">GOOGLE MAPS ↗</a><a class="btn" href="https://maps.apple.com/?daddr=${coordinates}&dirflg=w" target="_blank" rel="noopener noreferrer" aria-label="Apple Maps: ${esc(place.name)}">APPLE MAPS ↗</a>`;
}
function renderMapDirections() {
  const panel = document.getElementById('mapDirections');
  const place = places[activePlace];
  panel.innerHTML = place ? `<span>Jalgsi sihtkohta: <strong>${esc(place.name)}</strong></span><div class="miniActions">${directionsLinks(place)}</div>` : '<span>Vali avatud koht, et alustada teekonda.</span>';
}
let myLocationMarker = null, myAccuracyCircle = null, myLocationWatch = null, myLocationGeneration = 0;
// Attempts stay in this tab only. The server remains authoritative about visits.
const autoArrivalAttempts = new Map();
let autoArrivalDispatching = false;
function maybeAutoClaimVisit(position) {
  const accounts = window.Accounts;
  const coords = position?.coords;
  if (myLocationWatch === null || autoArrivalDispatching || typeof checkLocation !== 'function'
      || !accounts?.user || !accounts.client || accounts.initializing || accounts.loading
      || accounts.syncing || accounts.busy || locationPending || !navigator.onLine) return;
  if (!coords || ![coords.latitude, coords.longitude, coords.accuracy].every(Number.isFinite)
      || coords.latitude < -90 || coords.latitude > 90 || coords.longitude < -180 || coords.longitude > 180
      || coords.accuracy < 0 || coords.accuracy > 50) return;
  if (document.getElementById('modal')?.classList.contains('open')
      || document.getElementById('scannerOverlay')?.style.display === 'flex') return;
  const now = performance.now();
  let nearest = null, nearestDistance = Infinity;
  for (const id of state.scanned) {
    if (!Object.hasOwn(places, id) || state.claimed.includes(id)) continue;
    const key = `${accounts.user.id}:${id}`;
    const previous = autoArrivalAttempts.get(key);
    if (previous !== undefined && now - previous < 30000) continue;
    const place = places[id];
    const meters = distance(coords.latitude, coords.longitude, place.lat, place.lng);
    if (meters <= 50 && meters < nearestDistance) {
      nearest = { id, key }; nearestDistance = meters;
    }
  }
  if (!nearest) return;
  // Register before invoking: checkLocation updates the map using this same fix.
  // This also limits retry traffic when the service or connection is unavailable.
  autoArrivalAttempts.set(nearest.key, now);
  for (const [key, at] of autoArrivalAttempts) {
    if (now - at > 300000) autoArrivalAttempts.delete(key);
  }
  autoArrivalDispatching = true;
  try {
    const result = checkLocation(position, nearest.id);
    if (result && typeof result.catch === 'function') result.catch(() => {});
  } finally {
    autoArrivalDispatching = false;
  }
}
function updateMyLocation(position, center = false) {
  const { latitude, longitude, accuracy } = position.coords;
  if (![latitude, longitude, accuracy].every(Number.isFinite)) return;
  document.getElementById('myLocationStatus').textContent = `Sinu asukoht · täpsus ±${Math.round(accuracy)} m${map ? '' : ' · kaarti ei saanud laadida'}`;
  maybeAutoClaimVisit(position);
  if (!map || typeof L === 'undefined') return;
  const latlng = [latitude, longitude];
  if (!myLocationMarker) {
    myAccuracyCircle = L.circle(latlng, { radius: accuracy, color: '#2379df', fillOpacity: 0.08, weight: 1, interactive: false }).addTo(map);
    myLocationMarker = L.circleMarker(latlng, { radius: 9, color: '#fff', weight: 3, fillColor: '#2379df', fillOpacity: 1 }).addTo(map).bindPopup('Sina oled siin');
  } else {
    myLocationMarker.setLatLng(latlng);
    myAccuracyCircle.setLatLng(latlng).setRadius(accuracy);
  }
  if (center) map.setView(latlng, 16);
}
function stopMyLocation() {
  myLocationGeneration++;
  if (myLocationWatch !== null) navigator.geolocation?.clearWatch(myLocationWatch);
  myLocationWatch = null;
  document.getElementById('locateMeBtn').textContent = '◎ NÄITA MIND KAARDIL';
  if (myLocationMarker && map) map.removeLayer(myLocationMarker);
  if (myAccuracyCircle && map) map.removeLayer(myAccuracyCircle);
  myLocationMarker = myAccuracyCircle = null;
}
function toggleMyLocation() {
  const status = document.getElementById('myLocationStatus');
  if (myLocationWatch !== null) {
    stopMyLocation(); status.textContent = 'Asukoha jälgimine peatatud.'; return;
  }
  if (!navigator.geolocation || !window.isSecureContext) {
    status.textContent = 'Asukoha näitamiseks ava mäng HTTPS-ühendusega ja kasuta asukohta toetavat brauserit.'; return;
  }
  status.textContent = 'Ootan asukohta… Luba brauseris asukoha kasutamine.';
  document.getElementById('locateMeBtn').textContent = 'PEATA ASUKOHA JÄLGIMINE';
  let first = true;
  const generation = ++myLocationGeneration;
  myLocationWatch = navigator.geolocation.watchPosition(position => {
    if (generation !== myLocationGeneration) return;
    updateMyLocation(position, first); first = false;
  }, error => {
    if (generation !== myLocationGeneration) return;
    if (error.code === 1) stopMyLocation();
    status.textContent = error.code === 1 ? 'Asukoha luba puudub. Luba see brauseri seadetes ja proovi uuesti.'
      : error.code === 3 ? 'Asukoha leidmine aegus. Proovi õues uuesti.' : 'Asukohta ei saanud määrata. Kontrolli seadme GPS-i ja proovi uuesti.';
  }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 5000 });
}
window.addEventListener('pagehide', stopMyLocation);
