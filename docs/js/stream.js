/* Pi Motion Cam web — 📡 Stream URL source (own module). Plays a network stream into the SAME pipeline as the camera.
 *
 * What a browser can honestly analyse: the page must be able to READ the pixels, so the stream has to be served with
 * CORS (Access-Control-Allow-Origin). That works for:   HLS .m3u8 (hls.js / Safari native) · MJPEG over http(s) · mp4/webm.
 * What it can't: RTSP (browsers don't speak RTSP at all) and YouTube (cross-origin iframe/video -> pixels are off-limits).
 * Those run on the Pi dashboard (🧪 Test → 📡 Live stream test), which uses OpenCV/FFmpeg + yt-dlp.
 */
'use strict';
const SStream = (() => {
  const { $, S, status } = SC;
  let hls = null, mjpegTimer = null, cur = null, watch = null;
  const kindOf = u => /^https?:\/\/(www\.|m\.)?(youtube\.com|youtu\.be)\//i.test(u) ? 'youtube' : /^rtsps?:\/\//i.test(u) ? 'rtsp'
    : /\.m3u8(\?|$)/i.test(u) ? 'hls' : /mjpe?g|action=stream|\.cgi/i.test(u) ? 'mjpeg' : /^https?:\/\//i.test(u) ? 'video' : 'bad';
  const PI_ONLY = {
    youtube: 'YouTube video can\'t be analysed in a browser: YouTube doesn\'t allow other pages to read its pixels (cross-origin). Run it on the Pi dashboard → 🧪 Test → 📡 Live stream test (it uses yt-dlp), or pick an HLS sample below.',
    rtsp: 'Browsers can\'t play RTSP at all (no browser supports the protocol). Run it on the Pi dashboard → 🧪 Test → 📡 Live stream test, or put a relay (e.g. MediaMTX, which also serves HLS with CORS) in front of the camera and paste its .m3u8 here.',
  };
  async function samples() {
    try { return (await (await fetch('streams.json?v=' + SC.VERSION)).json()).samples || []; } catch { return []; }
  }
  function cleanup() {
    if (hls) { hls.destroy(); hls = null; }
    clearInterval(mjpegTimer); mjpegTimer = null; clearInterval(watch); watch = null;
    const v = $('video'); v.removeAttribute('crossorigin');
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
  async function start(url) {
    url = String(url || '').trim();
    const kind = kindOf(url);
    if (PI_ONLY[kind]) throw Object.assign(new Error(PI_ONLY[kind]), { piOnly: true });
    if (kind === 'bad') throw new Error('Paste an http(s) stream URL (.m3u8 HLS, MJPEG or .mp4/.webm)');
    if (S.running) SC.stop();
    SC.useVideoEl(); cleanup();
    let host = url; try { host = new URL(url).host; } catch { }
    S.source = 'stream:' + host; S.file = null; cur = { url, kind, t: Date.now(), events: S.events.length };
    status('Loading models…'); if (!(await SC.loadModels())) return false;
    status(`Connecting to ${kind.toUpperCase()} stream…`);
    if (kind === 'mjpeg') {
      const im = new Image(); im.crossOrigin = 'anonymous';
      const loaded = waitFor(im, 'load', 20000, 'MJPEG stream did not load (dead URL or no CORS)');
      im.src = url; await loaded;
      if (tainted(im)) throw new Error('The MJPEG server does not send CORS headers, so the browser may show it but not analyse it. Use the Pi dashboard instead.');
      const c = $('fileCanvas'), draw = () => { if (im.naturalWidth) { if (c.width !== im.naturalWidth) { c.width = im.naturalWidth; c.height = im.naturalHeight; } c.getContext('2d').drawImage(im, 0, 0); } };
      draw(); Object.defineProperty(c, 'videoWidth', { configurable: true, get: () => c.width }); Object.defineProperty(c, 'videoHeight', { configurable: true, get: () => c.height });
      $('video').hidden = true; c.hidden = false; S.video = c; mjpegTimer = setInterval(draw, 66); S.mjpegImg = im;
    } else {
      const v = $('video'); v.crossOrigin = 'anonymous'; v.muted = true; v.playsInline = true; v.loop = false;
      const ready = waitFor(v, 'loadeddata', 30000, `Could not load the ${kind.toUpperCase()} stream (offline, blocked, or no CORS headers)`);
      if (kind === 'hls' && window.Hls?.isSupported()) {   // prefer hls.js (MSE) everywhere it works; native HLS only on iOS Safari
        const mk = () => {
          hls = new Hls({ liveSyncDurationCount: 2, enableWorker: true, manifestLoadingMaxRetry: 8, levelLoadingMaxRetry: 8, fragLoadingMaxRetry: 8 });
          hls.on(Hls.Events.ERROR, (e, d) => { if (d.fatal) { status('Stream error: ' + d.details + (d.type === 'networkError' ? ' — retrying' : '')); d.type === 'networkError' ? hls.startLoad() : d.type === 'mediaError' ? hls.recoverMediaError() : null; } });
          hls.loadSource(url); hls.attachMedia(v);
        };
        mk();
        // public cams blip (404 playlists, dropped connections): if playback stalls for 30 s, rebuild the player
        let lastT = -1, lastMove = Date.now();
        clearInterval(watch); watch = setInterval(() => {
          if (!cur || !hls) return;
          if (v.currentTime !== lastT) { lastT = v.currentTime; lastMove = Date.now(); return; }
          if (Date.now() - lastMove > 30000) { status('Stream stalled — reconnecting…'); cur.reconnects = (cur.reconnects || 0) + 1; lastMove = Date.now(); hls.destroy(); mk(); v.play().catch(() => { }); }
        }, 2000);
      } else v.src = url;   // iOS Safari native HLS, or a direct mp4/webm
      await ready;
      if (tainted(v)) throw new Error('The stream plays but the server sends no CORS headers, so the browser won\'t let the page analyse its pixels. Use the Pi dashboard instead.');
      await v.play().catch(() => { });
    }
    SC.beginSource();
    status(`Live stream · ${kind.toUpperCase()} · ${host} · ${S.backend}`); UI.onStreamState?.('running', cur);
    return true;
  }
  function stop() {
    cleanup(); if (S.running) SC.stop(); SC.useVideoEl(); S.mjpegImg = null;
    const res = cur && { ...cur, events: S.events.slice(cur.events).filter(e => e.src === S.source), secs: Math.round((Date.now() - cur.t) / 1000) };
    cur = null; S.source = 'camera'; UI.onStreamState?.('idle', res); status('Idle'); return res;
  }
  return { kindOf, start, stop, samples, active: () => !!cur, PI_ONLY };
})();
