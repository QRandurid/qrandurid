// Only game fields cross the account boundary. Never import authentication data.
function normalizeProgress(input) {
  const source = input && typeof input === 'object' && !Array.isArray(input) ? input : {};
  const result = { schemaVersion: 1 };
  for (const key of ['totalXp', 'weeklyXp']) {
    result[key] = Number.isFinite(source[key]) && source[key] >= 0
      ? Math.min(1e9, Math.floor(source[key])) : defaults[key];
  }
  result.username = typeof source.username === 'string' && source.username.trim()
    ? source.username.trim().slice(0, 20) : defaults.username;
  const catalogs = { scanned: Object.keys(places), claimed: Object.keys(places),
    skins: skins.map(s => s.id), songs: songs.map(s => s.id), frames: frames.map(f => f.id) };
  for (const [key, allowed] of Object.entries(catalogs)) {
    result[key] = Array.isArray(source[key])
      ? [...new Set(source[key].filter(id => allowed.includes(id)))] : [...defaults[key]];
  }
  result.claimed = result.claimed.filter(id => result.scanned.includes(id));
  for (const [key, owned] of [['equippedSkin', 'skins'], ['equippedSong', 'songs'], ['equippedFrame', 'frames']]) {
    result[key] = key === 'equippedFrame' && source[key] === null ? null
      : result[owned].includes(source[key]) ? source[key] : result[owned][0] || null;
  }
  result.musicMuted = source.musicMuted === true;
  return result;
}
// Gameplay comes from the server. Only editable profile preferences may stay local.
function mergeProgress(cloud, local, preferLocal = true) {
  const result = normalizeProgress(cloud), preferences = normalizeProgress(local);
  if (preferLocal) {
    result.username = preferences.username;
    result.musicMuted = preferences.musicMuted;
    for (const [key, owned] of [['equippedSkin','skins'],['equippedSong','songs'],['equippedFrame','frames']]) {
      if ((key==='equippedFrame'&&preferences[key]===null)||result[owned].includes(preferences[key])) result[key]=preferences[key];
    }
  }
  return result;
}
