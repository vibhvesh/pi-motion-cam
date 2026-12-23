/* Pi Motion Cam web — pipeline: picture source (camera / file / stream) -> detector -> tracker -> the active feature. */
'use strict';
const SPipe = (() => {
  const { $, S, G, status } = SC, tracker = STracker.create();
  let small = null, sx = null, shot = null, lastFast = 0, busy = false, lastDet = 0, gen = 0, frames = 0, fpsT = 0, fails = 0, lastStat = 0, wake = null;

  // ---------- every frame: small grey picture (brightness, person patches) ----------
  function fast(now) {
    sx.drawImage(S.video, 0, 0, S.SW, S.SH); const d = sx.getImageData(0, 0, S.SW, S.SH).data, n = S.SW * S.SH, g = new Uint8Array(n); let sum = 0;
    for (let i = 0, p = 0; i < n; i++, p += 4) sum += g[i] = (d[p] * 77 + d[p + 1] * 150 + d[p + 2] * 29) >> 8;
    S.gray = g; S.dark = G.night === 'on' || G.night === 'auto' && sum / n < 55;
    SC.active().onFrame?.(now);
  }
  // Freeze the current picture (S.shot): detection, pose, plate reading and event photos all use the SAME frame, so boxes fit.
  function snap() { shot.width = S.vw; shot.height = S.vh; shot.getContext('2d').drawImage(S.video, 0, 0, S.vw, S.vh); return S.shot = shot; }
  // ---------- detection ----------
  async function tick(now, my) {
    busy = true;
    try {
      const f = SC.active(), conf = S.dark ? Math.min(G.conf, 0.3) : G.conf;
      const raw = await SEngine.detect(snap(), null, Math.min(conf, 0.3));
      if (my !== gen) return;
      const dets = raw.filter(d => d.score >= (f.confOf?.(d.cls, conf) ?? conf)).map(d => ({ ...d, box: SC.geo.view(d.box) }));
      const r = tracker.update(dets, now, S.W); S.dets = r.dets; S.tracks = tracker.tracks; fails = 0;
      await f.onDetect({ now, tracks: r.seen, dets: r.dets, alive: () => my === gen });
      if (S.still && my === gen && ++S.still.n >= S.still.of) end();
    } catch (e) {
      if (my !== gen) return; console.error('detect', e); if (++fails >= 3) { S.detErr = e.message; status('⚠ Detector stopped: ' + e.message); UI.onModel?.(); }
    } finally { if (my === gen) busy = false; }
  }
  function loop(my) {
    if (my !== gen || !S.running) return;
    const now = performance.now(), v = S.video, ready = v.readyState === undefined || v.readyState >= 2; frames++; if (now - fpsT > 1000) { S.fps = frames; frames = 0; fpsT = now; }
    if (ready && !S.edit && !(v.paused && !S.still && v.pause)) {
      if (now - lastFast > 95) { lastFast = now; fast(now); }
      if (!busy && !S.detErr && SEngine.state.model && now - lastDet > 120) { lastDet = now; tick(now, my); }
    }
    SDraw.paint();
    if (now - lastStat > 500) { lastStat = now; $('liveStats').textContent = S.detErr ? '' : `${S.fps} fps · detection ${SEngine.speed()} ms${S.dark ? ' · 🌙 night' : ''}`; }
    requestAnimationFrame(() => loop(my));
  }
  function beginSource() {   // S.video (video element or canvas with videoWidth) is ready
    const vw = S.video.videoWidth, vh = S.video.videoHeight, sc = Math.min(1, 960 / vw);
    S.W = S.overlay.width = Math.round(vw * sc); S.H = S.overlay.height = Math.round(vh * sc); const q = Math.min(1, 1920 / vw); S.vw = Math.round(vw * q); S.vh = Math.round(vh * q); S.vx = S.vw / S.W; S.vy = S.vh / S.H; S.SH = Math.max(1, Math.round(S.SW * vh / vw)); small.width = S.SW; small.height = S.SH;
    $('stage').style.setProperty('--ar', vw / vh); tracker.clear(); S.dets = []; busy = false; lastDet = 0; fails = 0; S.held = false; S.running = true; gen++;
    SC.active().start?.(performance.now()); UI.onRunning?.(true); navigator.wakeLock?.request('screen').then(w => { wake = w; }).catch(() => { }); loop(gen);
  }
  async function loadModels() { S.detErr = null; try { await SEngine.load(G.feature); } catch (e) { S.detErr = e.message; status('⚠ The detector could not start: ' + e.message); SC.toast('The detector could not start: ' + e.message, 'alert'); } UI.onModel?.(); return true; }
  const okText = () => S.detErr ? '⚠ detector off: ' + S.detErr : 'Running';

  // ---------- sources ----------
  function useVideoEl() {
    S.video = $('video'); S.video.hidden = false; $('fileCanvas').hidden = true; S.still = null; if (S.fileUrl) { URL.revokeObjectURL(S.fileUrl); S.fileUrl = null; }
    S.video.onended = null; S.video.removeAttribute('src'); S.video.srcObject = null; S.video.loop = false;
  }
  async function start() {   // camera
    if (S.running) stop(); useVideoEl(); S.source = 'camera';
    try { if (!navigator.mediaDevices) throw new Error('this page needs HTTPS to use the camera'); S.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: G.facing, width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false }); }
    catch (e) { status('Camera: ' + e.message); SC.toast('Camera: ' + e.message, 'warning'); return; }
    S.video.srcObject = S.stream; await S.video.play(); await loadModels(); beginSource(); status(okText());
  }
  function stop() {
    if (S.edit) SDraw.finish(false); if (S.running) SC.active().finish?.();
    S.running = false; gen++; busy = false; S.stream?.getTracks().forEach(t => t.stop()); S.stream = null; S.dets = []; wake?.release?.(); wake = null;
    if (S.video?.pause) S.video.pause(); S.octx.clearRect(0, 0, S.W, S.H); $('liveStats').textContent = ''; UI.onRunning?.(false); status('Stopped');
  }
  function end() {   // a file finished: keep the last picture and boxes on screen
    SC.active().finish?.(); S.held = true; S.running = false; gen++; busy = false; UI.onRunning?.(false); SDraw.paint(); status('Finished: ' + S.source.slice(5)); $('liveStats').textContent = ''; S.done = Date.now();
  }
  async function startFile(file) {
    if (S.running) stop(); useVideoEl(); S.source = 'file:' + file.name; S.done = 0; const url = S.fileUrl = URL.createObjectURL(file);
    if (file.type.startsWith('image/') || /\.(jpe?g|png|webp|bmp)$/i.test(file.name)) {
      const im = new Image(); im.src = url; await im.decode().catch(() => { throw new Error('Cannot open this picture'); });
      const c = $('fileCanvas'), sc = Math.min(1, 1920 / Math.max(im.naturalWidth, im.naturalHeight)); c.width = im.naturalWidth * sc; c.height = im.naturalHeight * sc; c.getContext('2d').drawImage(im, 0, 0, c.width, c.height);
      for (const [p, q] of [['videoWidth', 'width'], ['videoHeight', 'height']]) Object.defineProperty(c, p, { configurable: true, get: () => c[q] });
      await loadModels(); $('video').hidden = true; c.hidden = false; S.video = c; S.still = { n: 0, of: 6 }; beginSource();
    } else {
      const v = S.video; v.muted = true; v.playsInline = true; v.src = url;
      await new Promise((res, rej) => { v.onloadeddata = res; v.onerror = () => rej(new Error('This browser cannot play this video. Try MP4 (H.264) or WebM.')); });
      await loadModels(); v.onended = () => { if (S.running) end(); }; beginSource(); await v.play().catch(() => { });
    }
    status(okText() + ' · ' + file.name);
  }
  async function switchCamera() { G.facing = G.facing === 'user' ? 'environment' : 'user'; SC.saveG(); if (S.running && S.source === 'camera') await start(); }
  async function setFeature(id) {   // switching keeps the picture running
    if (S.edit) SDraw.finish(false); if (S.running) SC.active().finish?.(); gen++; busy = false; G.feature = id; SC.saveG(); S.held = false; S.dets = []; tracker.clear(); UI.onFeature?.();
    if (S.running) { const my = gen, was = SC.$('status').textContent; await loadModels(); if (my !== gen || !S.running) return; SC.active().start?.(performance.now()); status(S.detErr ? okText() : was); loop(gen); } else SDraw.paint();
  }
  function init() {
    S.video = $('video'); S.overlay = $('overlay'); S.octx = S.overlay.getContext('2d'); shot = document.createElement('canvas'); small = document.createElement('canvas'); sx = small.getContext('2d', { willReadFrequently: true }); SDraw.init();
  }
  Object.assign(SC, { start, stop, startFile, switchCamera, setFeature, beginSource, loadModels, useVideoEl });   // used by stream.js and ui.js
  return { init, tracker, snap };
})();
