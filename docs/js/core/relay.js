/* Pi Motion Cam web — client for the public stream relay (relay/ in the repo, hosted on Render's free plan).
 * The relay turns YouTube live / RTSP / non-CORS HLS+MJPEG into CORS-enabled HLS (or MJPEG) the page may analyse.
 * Default URL below; override with ?relay=https://my-relay.example or under Live stream, Relay server. */
'use strict';
const SRelay = (() => {
  const DEFAULT = 'https://pi-motion-cam-relay.onrender.com';
  const qs = new URLSearchParams(location.search).get('relay');
  if (qs) { SC.G.relayUrl = qs; SC.saveG(); }
  const base = () => String(SC.G.relayUrl || DEFAULT).replace(/\/+$/, '');
  const timeout = (ms) => { const c = new AbortController(); setTimeout(() => c.abort(), ms); return c.signal; };
  // Free Render instances sleep after ~15 min idle; the first request wakes them (30-60 s).
  async function wake(onWait) {
    const t0 = Date.now();
    for (let i = 0; Date.now() - t0 < 100000; i++) {
      try { const r = await fetch(base() + '/health', { signal: timeout(20000), cache: 'no-store' }); if (r.ok) return await r.json(); } catch { }
      onWait?.(Math.round((Date.now() - t0) / 1000));
      await new Promise(r => setTimeout(r, 3000));
    }
    throw new Error('The relay server did not wake up (' + base() + '). Try again in a minute.');
  }
  async function open(url, onWait) {
    await wake(onWait);
    const r = await fetch(base() + '/api/open?url=' + encodeURIComponent(url), { signal: timeout(90000), cache: 'no-store' });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error('Relay: ' + (j.error || r.status));
    for (const k of ['hls', 'mjpeg']) if (j[k]) {   // always fetch media from the same origin we reached the relay on
      const u = new URL(j[k], base() + '/'), b = new URL(base()); u.protocol = b.protocol; u.host = b.host; j[k] = u.href;
    }
    return j;   // {hls} or {mjpeg}, + kind, title
  }
  return { DEFAULT, base, wake, open };
})();
