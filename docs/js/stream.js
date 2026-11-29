/* Pi Motion Cam web — 📡 Stream URL source (own module). Plays a network stream into the SAME pipeline as the camera.
 *
 * The page must be able to READ the pixels, so the stream must be served with CORS. Direct in the browser:
 * HLS .m3u8 (hls.js, or native on iOS) · MJPEG · mp4/webm from CORS-enabled servers.
 * Everything else goes through the relay (js/relay.js): YouTube live (pixels are cross-origin + URLs are IP-bound),
 * RTSP (browsers don't speak it) and HLS/MJPEG servers without CORS (tried direct first, then relayed automatically).
 */
'use strict';
const SStream = (() => {
  const { $, S, status } = SC;
  let hls = null, mjpegTimer = null, cur = null, watch = null;
  const kindOf = u => /^https?:\/\/([a-z0-9-]+\.)?(youtube\.com|youtu\.be)\//i.test(u) ? 'youtube' : /^rtsps?:\/\//i.test(u) ? 'rtsp'
    : /\.m3u8(\?|$)/i.test(u) ? 'hls' : /mjpe?g|action=stream|\.cgi/i.test(u) ? 'mjpeg' : /^https?:\/\//i.test(u) ? 'video' : 'bad';
  const needsRelay = k => k === 'youtube' || k === 'rtsp';
  async function samples() {
    try { return (await (await fetch('streams.json?v=' + SC.VERSION)).json()).samples || []; } catch { return []; }
  }
  const ytId = u => (String(u).match(/(?:v=|youtu\.be\/|\/live\/|\/embed\/|\/shorts\/)([\w-]{11})/) || [])[1];
  function showEmbed(url) {   // cross-origin iframe: watchable, but the page can't read its pixels
    hideEmbed(); const id = ytId(url); if (!id) return;
    const f = document.createElement('iframe'); f.id = 'ytEmbed'; f.allow = 'autoplay; encrypted-media; picture-in-picture'; f.allowFullscreen = true;
    f.src = `https://www.youtube-nocookie.com/embed/${id}?autoplay=1&mute=1&playsinline=1`;
    f.style.cssText = 'width:100%;aspect-ratio:16/9;border:0;border-radius:8px;display:block';
    $('streamPanel').appendChild(f);
  }
  const hideEmbed = () => document.getElementById('ytEmbed')?.remove();
  function cleanup() {
    hideEmbed();
    if (hls) { hls.destroy(); hls = null; }
    clearInterval(mjpegTimer); mjpegTimer = null; clearInterval(watch); watch = null;
    const v = $('video'); v.removeAttribute('crossorigin'); v.removeAttribute('src'); v.load?.();
  }
  function tainted(el) {   // can we read pixels? (no CORS -> SecurityError)
    try { const c = document.createElement('canvas'); c.width = c.height = 2; const x = c.getContext('2d'); x.drawImage(el, 0, 0, 2, 2); x.getImageData(0, 0, 1, 1); return false; }
    catch { return true; }
  }
  const waitFor = (el, ev, ms, msg) => new Promise((res, rej) => {
    const t = setTimeout(() => rej(new Error(msg)), ms);
    el.addEventListener(ev, () => { clearTimeout(t); res(); }, { once: true });
    el.addEventListener('error', () => { clearTimeout(t); rej(new Error(msg)); }, { once: true });
  });
  async function playMjpeg(url) {
    const im = new Image(); im.crossOrigin = 'anonymous';
    const loaded = waitFor(im, 'load', 20000, 'MJPEG stream did not load (dead URL or no CORS)');
    im.src = url; await loaded;
    if (tainted(im)) throw Object.assign(new Error('MJPEG server sends no CORS headers'), { cors: true });
    const c = $('fileCanvas'), draw = () => { if (im.naturalWidth) { if (c.width !== im.naturalWidth) { c.width = im.naturalWidth; c.height = im.naturalHeight; } c.getContext('2d').drawImage(im, 0, 0); } };
    draw(); Object.defineProperty(c, 'videoWidth', { configurable: true, get: () => c.width }); Object.defineProperty(c, 'videoHeight', { configurable: true, get: () => c.height });
    $('video').hidden = true; c.hidden = false; S.video = c; mjpegTimer = setInterval(draw, 66); S.mjpegImg = im;
  }
  async function playVideo(url, isHls) {
    const v = $('video'); v.crossOrigin = 'anonymous'; v.muted = true; v.playsInline = true; v.loop = false;
    const ready = waitFor(v, 'loadeddata', 45000, 'Could not load the stream (offline, blocked, or no CORS headers)');
    if (isHls && window.Hls?.isSupported()) {   // prefer hls.js (MSE) everywhere it works; native HLS only on iOS Safari
      let fatal = null;
      const mk = () => {
        hls = new Hls({ liveSyncDurationCount: 2, enableWorker: true, manifestLoadingMaxRetry: 8, levelLoadingMaxRetry: 8, fragLoadingMaxRetry: 8 });
        hls.on(Hls.Events.ERROR, (e, d) => {
          if (!d.fatal) return;
          if (!S.running) { fatal = d; v.dispatchEvent(new Event('error')); return; }   // during start: fail fast (-> relay fallback)
          status('Stream error: ' + d.details + ' — retrying');
          d.type === 'networkError' ? hls.startLoad() : d.type === 'mediaError' ? hls.recoverMediaError() : null;
        });
        hls.loadSource(url); hls.attachMedia(v);
      };
      mk();
      let lastT = -1, lastMove = Date.now();   // public cams blip: if playback stalls 30 s, rebuild the player
      watch = setInterval(() => {
        if (!cur || !hls) return;
        if (v.currentTime !== lastT) { lastT = v.currentTime; lastMove = Date.now(); return; }
        if (Date.now() - lastMove > 30000) { status('Stream stalled — reconnecting…'); cur.reconnects = (cur.reconnects || 0) + 1; lastMove = Date.now(); hls.destroy(); mk(); v.play().catch(() => { }); }
      }, 2000);
      try { await ready; } catch (e) { throw Object.assign(e, { cors: !!(fatal && fatal.type === 'networkError') }); }
    } else { v.src = url; await ready; }   // iOS Safari native HLS, or a direct mp4/webm
    if (tainted(v)) throw Object.assign(new Error('stream has no CORS headers'), { cors: true });
    await v.play().catch(() => { });
  }
  async function viaRelay(url, kind) {
    cleanup(); cur.relay = true;
    status('Connecting through the relay…');
    const j = await SRelay.open(url, s => status(`Waking up the free relay server… ${s}s (first use can take up to a minute)`));
    cur.title = j.title || null;
    status(`Relay ready${j.title ? ' · ' + j.title : ''} — loading video…`);
    if (j.mjpeg) await playMjpeg(j.mjpeg); else await playVideo(j.hls, true);
  }
  async function start(url) {
    url = String(url || '').trim();
    const kind = kindOf(url);
    if (kind === 'bad') throw new Error('Paste a stream URL: YouTube live link, rtsp://, https://….m3u8, MJPEG or .mp4');
    if (S.running) SC.stop();
    SC.useVideoEl(); cleanup();
    let host = url; try { host = new URL(url).host; } catch { }
    S.source = 'stream:' + host; S.file = null; cur = { url, kind, t: Date.now(), events: S.events.length, relay: false };
    status('Loading models…'); if (!(await SC.loadModels())) return false;
    if (needsRelay(kind)) {
      try { await viaRelay(url, kind); }
      catch (e) {   // the hosted relay's cloud IP is refused by YouTube -> still PLAY the video (embed), explain how to analyse it
        if (kind !== 'youtube') throw e;
        console.warn('relay youtube failed:', e.message); cleanup(); showEmbed(url);
        cur.embed = true; UI.onStreamState?.('embed', { ...cur, why: e.message });
        status('YouTube playing (preview only) — analysis needs a home relay'); return true;
      }
    }
    else {
      try {
        status(`Connecting to ${kind.toUpperCase()} stream…`);
        if (kind === 'mjpeg') await playMjpeg(url); else await playVideo(url, kind === 'hls');
      } catch (e) {   // no CORS / blocked -> try the relay automatically
        if (kind === 'video') throw e;
        console.warn('direct failed, trying relay:', e.message);
        await viaRelay(url, kind);
      }
    }
    SC.beginSource();
    status(`Live stream · ${kind.toUpperCase()}${cur.relay ? ' via relay' : ''} · ${cur.title || host} · ${S.detErr ? '⚠ motion only (detector unavailable)' : S.backend}`); UI.onStreamState?.('running', cur);
    return true;
  }
  function stop() {
    cleanup(); if (S.running) SC.stop(); SC.useVideoEl(); S.mjpegImg = null;
    const res = cur && { ...cur, events: S.events.slice(cur.events).filter(e => e.src === S.source), secs: Math.round((Date.now() - cur.t) / 1000) };
    cur = null; S.source = 'camera'; UI.onStreamState?.('idle', res); status('Idle'); return res;
  }
  return { kindOf, needsRelay, ytId, start, stop, samples, active: () => !!cur, current: () => cur };
})();
