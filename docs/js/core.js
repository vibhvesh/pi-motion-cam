/* Pi Motion Cam web — core: camera, detection, tracking, pose, event bus, Telegram, module registry. */
'use strict';
const SC = (() => {
  const VERSION = '13';
  const $ = id => document.getElementById(id);
  const LS = {
    get: (k, d) => { try { const v = JSON.parse(localStorage.getItem(k)); return v ?? d; } catch { return d; } },
    set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { console.warn('storage', k, e); return false; } },
  };
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const PATHS = {
    coco: 'models/coco-v3/model.json',
    movenet: 'models/movenet-v5/model.json',
    face: 'models/face-v3/',
    faceJs: 'vendor/face-api.esm-nobundle.js?v=' + VERSION,
  };
  const ANIMALS = ['bird', 'cat', 'dog', 'horse', 'sheep', 'cow', 'elephant', 'bear', 'zebra', 'giraffe'];
  const VEHICLES = ['car', 'truck', 'bus', 'motorcycle', 'bicycle'];

  // ---------- global settings ----------
  const G = Object.assign({
    facing: 'environment', conf: 0.5, motionThr: 1.5, pixThr: 30, night: 'auto', detFast: 150, detIdle: 800,
    tgToken: '', tgChat: '', summaryTime: '21:00', summaryAuto: false, sound: true,
  }, LS.get('sc_global', {}));
  const saveG = () => LS.set('sc_global', G);

  // ---------- state ----------
  const S = {
    running: false, stream: null, video: null, overlay: null, octx: null,
    small: null, sctx: null, SW: 160, SH: 120, prevGray: null, gray: null, rgba: null, mask: null,
    motionPct: 0, motionBox: null, dets: [], tracks: new Map(), nextId: 1,
    coco: null, poseDet: null, poseLoading: null, backend: null, badBackends: new Set(), detErr: null, detFails: 0, switching: false, failNext: null, detBusy: false, poseBusy: false, lastDet: 0, lastPose: 0,
    dark: false, brightness: 128, fps: 0, frames: 0, fpsT: 0, edit: null, events: LS.get('sc_events', []), lastSent: {},
    source: 'camera', file: null, fileImg: null, fileTicks: 0, fileTarget: 0, fileUrl: null, fileStart: null,
  };
  const modules = [];
  const status = t => { $('status').textContent = t; $('status').title = t; };

  // ---------- tfjs backend: webgl -> wasm -> cpu (see backendOrder) ----------
  // Some mobile GPUs (seen on Android Chrome) fail with "Failed to link vertex and fragment shaders" only when the
  // detector's real shaders compile, or return garbage boxes. So every backend is smoke-tested with a conv2d and
  // the detector is warmed up + sanity-checked; any WebGL failure at load OR at inference switches backend.
  let backendP = null;
  const BACKENDS = ['webgl', 'wasm', 'cpu'];
  function backendOrder() {
    const forced = new URLSearchParams(location.search).get('backend') || (G.backend && G.backend !== 'auto' ? G.backend : null);
    const base = forced && BACKENDS.includes(forced) ? [forced, ...BACKENDS.filter(x => x !== forced)] : BACKENDS;
    return base.filter(b => !S.badBackends.has(b));
  }
  function smoke(b) {   // a tiny conv2d + resize exercises real shader programs, not just a trivial add
    const out = tf.tidy(() => {
      const x = tf.ones([1, 8, 8, 3]), k = tf.ones([3, 3, 3, 2]);
      return tf.image.resizeBilinear(tf.conv2d(x, k, 1, 'same'), [4, 4]).mean().dataSync()[0];
    });
    if (!Number.isFinite(out) || out < 10 || out > 28) throw new Error(b + ' smoke test gave ' + out);
  }
  function initBackend() {
    if (backendP) return backendP;
    backendP = (async () => {
      const errs = [];
      if (tf.wasm?.setWasmPaths) tf.wasm.setWasmPaths(new URL('vendor/', location.href).href);
      for (const b of backendOrder()) {
        try {
          status('Initialising ' + b + '…');
          if (S.failNext === b || S.failNext === 'all') throw new Error('forced failure (test)');
          if (!(await tf.setBackend(b))) throw new Error('setBackend returned false');
          await tf.ready(); smoke(b);
          S.backend = b; UI.onBackend?.(); return b;
        } catch (e) { errs.push(b + ': ' + (e?.message || e)); S.badBackends.add(b); console.warn('backend', b, e); }
      }
      throw new Error('No TF backend (' + errs.join('; ') + ')');
    })();
    backendP.catch(() => { backendP = null; });
    return backendP;
  }
  const isGpuErr = e => /shader|webgl|gl_|context lost|program|texture|framebuffer/i.test(String(e?.message || e));
  // Drop the current backend and reload the detector on the next one. Returns false when nothing is left.
  async function fallbackBackend(why) {
    if (S.switching) return true;
    S.switching = true; S.dets = []; S.tracks.clear();
    const bad = S.backend; if (bad) S.badBackends.add(bad);
    console.warn('detector backend', bad, 'failed:', why);
    try { S.coco?.dispose?.(); } catch { }
    S.coco = null; S.poseDet = null; S.poseLoading = null; backendP = null;
    try { await loadDetector(); toast(`Detector switched ${bad || ''} → ${S.backend} (${String(why).slice(0, 80)})`, 'warning'); return true; }
    catch (e) { S.detErr = 'detector unavailable: ' + e.message; status('⚠ ' + S.detErr + ' — motion only'); return false; }
    finally { S.switching = false; UI.onBackend?.(); }
  }
  const sanePred = p => p && Number.isFinite(p.score) && p.score > 0 && p.score <= 1 && Array.isArray(p.bbox) && p.bbox.every(Number.isFinite) && p.bbox[2] > 1 && p.bbox[3] > 1;
  async function loadDetector() {
    for (;;) {
      await initBackend();
      try {
        status('Loading object detector (' + S.backend + ')…');
        const m = await cocoSsd.load({ base: 'lite_mobilenet_v2', modelUrl: PATHS.coco });
        const c = document.createElement('canvas'); c.width = 64; c.height = 48;   // warm-up compiles every shader now
        const preds = await m.detect(c, 5, 0.3);
        if (preds.some(p => !sanePred(p)) || preds.length > 3) throw new Error('detector returned garbage on a blank frame');
        S.coco = m; S.detErr = null; S.detFails = 0; UI.onBackend?.(); return m;
      } catch (e) {
        console.warn('detector on', S.backend, e); S.badBackends.add(S.backend); backendP = null;
        if (!backendOrder().length) throw e;
      }
    }
  }
  function setBackendPref(b) {   // manual choice from Settings
    G.backend = b; saveG(); S.badBackends.clear();
    if (!S.coco) return;
    try { S.coco.dispose?.(); } catch { }
    S.coco = null; S.poseDet = null; S.poseLoading = null; backendP = null; S.backend = null;
    loadDetector().then(() => toast('Detector backend: ' + S.backend)).catch(e => { S.detErr = e.message; toast(e.message, 'warning'); }).finally(() => UI.onBackend?.());
  }

  // ---------- geometry helpers ----------
  const geo = {
    inPoly(p, poly) { let c = false; for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) { const [xi, yi] = poly[i], [xj, yj] = poly[j]; if ((yi > p[1]) !== (yj > p[1]) && p[0] < (xj - xi) * (p[1] - yi) / (yj - yi) + xi) c = !c; } return c; },
    side(p, a, b) { return Math.sign((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])); },
    foot(t) { const [x, y, w, h] = t.box; return [(x + w / 2) / S.W, (y + h) / S.H]; },       // normalized
    center(t) { const [x, y, w, h] = t.box; return [(x + w / 2) / S.W, (y + h / 2) / S.H]; },
    inSchedule(spec, d = new Date()) {
      if (!spec || !spec.trim()) return true;
      const t = d.toTimeString().slice(0, 5);
      return spec.split(',').some(r => { const [a, b] = r.trim().split('-'); if (!a || !b) return false; return a <= b ? (t >= a && t < b) : (t >= a || t < b); });
    },
  };
  Object.defineProperty(S, 'W', { get: () => S.overlay?.width || 640 });
  Object.defineProperty(S, 'H', { get: () => S.overlay?.height || 480 });

  // ---------- tracker (greedy IoU + distance, stable IDs) ----------
  function iou(a, b) { const ix = Math.max(0, Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0])), iy = Math.max(0, Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1])); const i = ix * iy, u = a[2] * a[3] + b[2] * b[3] - i; return u ? i / u : 0; }
  function dedupe(dets) {   // in place: drop the lower-score box when a same-group box overlaps it (IoU > 0.5)
    dets.sort((a, b) => b.score - a.score);
    for (let i = dets.length - 1; i > 0; i--) for (let j = 0; j < i; j++) if (SLock.same(dets[i].cls, dets[j].cls) && iou(dets[i].box, dets[j].box) > 0.5) { dets.splice(i, 1); break; }
  }
  function track(dets, now) {
    const pairs = [], W = S.W;
    for (const [di, d] of dets.entries()) for (const t of S.tracks.values()) {
      if (!SLock.same(t.cls, d.cls)) continue;   // v13: one animal / vehicle the detector keeps relabelling (cow<->horse, car<->truck) stays ONE track
      const dist = Math.hypot(d.box[0] + d.box[2] / 2 - (t.box[0] + t.box[2] / 2), d.box[1] + d.box[3] / 2 - (t.box[1] + t.box[3] / 2));
      const ov = iou(d.box, t.box); if (dist > 0.25 * W && !ov) continue;
      pairs.push([ov - dist / W, di, t.id]);
    }
    pairs.sort((a, b) => b[0] - a[0]);
    const usedD = new Set(), usedT = new Set();
    const assign = (t, d) => { const v = t.votes ||= {}; v[d.cls] = (v[d.cls] || 0) + 1; if (t.cls !== d.cls && v[d.cls] > (v[t.cls] || 0)) t.cls = d.cls; t.box = d.box; t.score = d.score; t.last = now; t.hist.push([now, t.box[0] + t.box[2] / 2, t.box[1] + t.box[3] / 2, t.box[2], t.box[3]]); if (t.hist.length > 60) t.hist.shift(); d.id = t.id; };
    for (const [, di, tid] of pairs) { if (usedD.has(di) || usedT.has(tid)) continue; usedD.add(di); usedT.add(tid); assign(S.tracks.get(tid), dets[di]); }
    dets.forEach((d, di) => { if (usedD.has(di)) return; const t = { id: S.nextId++, cls: d.cls, box: d.box, first: now, last: now, hist: [], flags: {}, pose: null, poseHist: [] }; S.tracks.set(t.id, t); assign(t, d); });
    for (const [id, t] of S.tracks) if (now - t.last > 3500) S.tracks.delete(id);
    return [...S.tracks.values()].filter(t => t.last === now);
  }

  // ---------- motion + small-frame stats (every frame, cheap) ----------
  function fastFrame() {
    const { sctx, SW, SH } = S;
    sctx.drawImage(S.video, 0, 0, SW, SH);
    const d = sctx.getImageData(0, 0, SW, SH).data, n = SW * SH, g = new Uint8Array(n), m = new Uint8Array(n);
    let sum = 0;
    for (let i = 0; i < n; i++) { g[i] = (d[i * 4] * 77 + d[i * 4 + 1] * 150 + d[i * 4 + 2] * 29) >> 8; sum += g[i]; }
    let changed = 0, minx = SW, miny = SH, maxx = 0, maxy = 0;
    if (S.prevGray) {
      const thr = G.pixThr;
      for (let i = 0; i < n; i++) if (Math.abs(g[i] - S.prevGray[i]) > thr) { m[i] = 1; changed++; const x = i % SW, y = (i / SW) | 0; if (x < minx) minx = x; if (x > maxx) maxx = x; if (y < miny) miny = y; if (y > maxy) maxy = y; }
    }
    S.prevGray = g; S.gray = g; S.rgba = d; S.mask = m;
    S.motionPct = changed / n * 100; S.brightness = sum / n;
    S.dark = G.night === 'on' || (G.night === 'auto' && S.brightness < 60);
    S.motionBox = changed ? [minx / SW, miny / SH, (maxx - minx) / SW, (maxy - miny) / SH] : null;
  }
  const moving = () => S.motionPct > G.motionThr;

  // ---------- pose (MoveNet SinglePose Lightning on person crops) ----------
  async function loadPose() {
    if (S.poseDet) return S.poseDet; if (S.poseLoading) return S.poseLoading;
    S.poseLoading = (async () => {
      try {
        await initBackend();
        S.poseDet = await poseDetection.createDetector(poseDetection.SupportedModels.MoveNet,
          { modelType: poseDetection.movenet.modelType.SINGLEPOSE_LIGHTNING, modelUrl: PATHS.movenet, enableSmoothing: false });
        toast('Pose model ready'); return S.poseDet;
      } catch (e) { console.error(e); toast('Pose model failed: ' + e.message, 'alert'); return null; } finally { S.poseLoading = null; }
    })();
    return S.poseLoading;
  }
  const cropC = document.createElement('canvas'); cropC.width = cropC.height = 192;
  async function runPose(people, now) {
    if (!S.poseDet || S.poseBusy) return;
    S.poseBusy = true;
    try {
      const cx = cropC.getContext('2d');
      for (const t of people.sort((a, b) => b.box[2] * b.box[3] - a.box[2] * a.box[3]).slice(0, 3)) {
        const [x, y, w, h] = t.box, s = Math.max(w, h) * 1.2, x0 = x + w / 2 - s / 2, y0 = y + h / 2 - s / 2;
        cx.fillStyle = '#000'; cx.fillRect(0, 0, 192, 192);
        cx.drawImage(S.video, x0 * S.vx, y0 * S.vy, s * S.vx, s * S.vy, 0, 0, 192, 192);
        const r = await S.poseDet.estimatePoses(cropC);
        if (r[0]) { t.pose = r[0].keypoints.map(k => ({ x: x0 + k.x / 192 * s, y: y0 + k.y / 192 * s, s: k.score ?? 0 })); t.poseHist.push([now, t.pose]); if (t.poseHist.length > 20) t.poseHist.shift(); }
      }
    } catch (e) { console.warn('pose', e); } finally { S.poseBusy = false; }
  }
  function torsoAngle(kp) {
    if (!kp) return null; const [ls, rs, lh, rh] = [kp[5], kp[6], kp[11], kp[12]];
    if (Math.min(ls.s, rs.s, lh.s, rh.s) < 0.3) return null;
    const sx = (ls.x + rs.x) / 2, sy = (ls.y + rs.y) / 2, hx = (lh.x + rh.x) / 2, hy = (lh.y + rh.y) / 2;
    return Math.atan2(Math.abs(hx - sx), Math.abs(hy - sy) + 1e-6) * 180 / Math.PI;
  }

  // ---------- detection tick ----------
  const nightC = document.createElement('canvas'), nightX = nightC.getContext('2d');
  // Motion-only fallback while the detector is broken/switching: only the motion module runs, and NO object-class
  // events (person/vehicle/animal) are produced, so a broken GPU can never invent "bird entered zone" alerts.
  function motionOnly(now) {
    S.dets = []; S.tracks.clear();
    const F = { now, tracks: [], people: [], dets: [], moving: moving(), dark: S.dark, detOff: true };
    for (const m of modules) if (m.cfg.enabled && m.motionOnly && m.onDetect) { try { m.onDetect(F); } catch (e) { console.error(m.id, e); } }
  }
  async function detectTick(now) {
    S.detBusy = true;
    try {
      if (S.detErr || S.switching || !S.coco) { motionOnly(now); return; }
      let src = S.video;
      if (S.dark) { // night-friendly: brighten + boost contrast before detection
        nightC.width = S.video.videoWidth; nightC.height = S.video.videoHeight;
        nightX.filter = 'brightness(1.8) contrast(1.4)'; nightX.drawImage(S.video, 0, 0); src = nightC;
      }
      const minConf = S.dark ? Math.min(G.conf, 0.3) : G.conf;   // v9: fixed 0.3 at night
      if (S.failNext === 'detect' && S.backend === 'webgl') { S.failNext = null; throw new Error('Failed to link vertex and fragment shaders (forced test)'); }
      const preds = await S.coco.detect(src, 20, Math.min(minConf, 0.3));
      if (preds.some(p => !sanePred(p))) throw new Error('detector returned invalid boxes (GPU fault?)');
      S.detFails = 0;
      const dets = preds.map(p => ({ cls: p.class, score: p.score, box: [p.bbox[0] / S.vx, p.bbox[1] / S.vy, p.bbox[2] / S.vx, p.bbox[3] / S.vy] }))
        .filter(d => d.score >= (d.cls === 'person' ? minConf : minConf * 0.9))
        .filter(d => d.cls === 'person' || d.box[2] * d.box[3] < 0.55 * S.W * S.H);   // v12: a non-person box over >55% of the frame is the lite model's whole-scene false positive
      dedupe(dets);   // v13: the same animal reported as both cow and horse (per-class NMS) is ONE object
      S.dets = dets;
      const tracks = track(dets, now);
      const people = tracks.filter(t => t.cls === 'person');
      const wantPose = modules.some(m => m.cfg.enabled && m.needsPose);
      if (wantPose && people.length) { if (!S.poseDet) loadPose(); else if (!S.poseBusy && now - S.lastPose > 250) { S.lastPose = now; runPose(people, now); } } // concurrent: never blocks detection
      const F = { now, tracks, people, dets, moving: moving(), dark: S.dark };
      for (const m of modules) if (m.cfg.enabled && m.onDetect) { try { m.onDetect(F); } catch (e) { console.error(m.id, e); } }
    } catch (e) {
      console.error('detect', e); S.dets = []; S.tracks.clear();
      S.detFails++;
      if (isGpuErr(e) || S.detFails >= 3) {
        status('Detection error on ' + S.backend + ': ' + e.message + ' — switching backend…');
        if (await fallbackBackend(e.message)) status(`Running · detector on ${S.backend} (fallback)`);
      } else status('Detection error: ' + e.message);
    } finally { S.detBusy = false; }
  }

  // ---------- main loop ----------
  function loop() {
    if (!S.running) return;
    const now = performance.now();
    S.frames++; if (now - S.fpsT > 1000) { S.fps = S.frames; S.frames = 0; S.fpsT = now; }
    fastFrame();
    for (const m of modules) if (m.cfg.enabled && m.onFast) { try { m.onFast(S, now); } catch (e) { console.error(m.id, e); } }
    const active = moving() || S.tracks.size > 0;
    const iv = S.source === 'camera' ? (active ? G.detFast : G.detIdle) : G.detFast;   // file test: always fast rate
    if ((S.coco || S.detErr) && !S.detBusy && now - S.lastDet > iv) {
      S.lastDet = now;
      if (S.fileImg) { S.fileTicks++; detectTick(now).then(() => { if (S.fileImg && S.fileTicks >= S.fileTarget) finishFile(); }); }
      else detectTick(now);
    }
    draw();
    $('liveStats').textContent = (S.source !== 'camera' ? `🧪 ${S.source}${S.fileImg ? ` · frame ${S.fileTicks}/${S.fileTarget}` : ''} · ` : '') + `${S.fps} fps · motion ${S.motionPct.toFixed(1)}% · ${S.detErr ? '⚠ detector off · motion only' : S.switching ? '⏳ switching detector…' : S.dets.length + ' obj · ' + (S.backend || '')}${S.dark ? ' · 🌙 night' : ''}`;
    requestAnimationFrame(loop);
  }

  function draw() {
    const { octx: c } = S, W = S.W, H = S.H;
    c.clearRect(0, 0, W, H);
    c.lineWidth = Math.max(2, W / 320); c.font = `${Math.max(13, W / 48)}px system-ui`;
    for (const d of S.dets) {
      const [x, y, w, h] = d.box, col = d.cls === 'person' ? '#9ece6a' : ANIMALS.includes(d.cls) ? '#e0af68' : VEHICLES.includes(d.cls) ? '#7dcfff' : '#c0caf5';
      c.strokeStyle = col; c.strokeRect(x, y, w, h); c.fillStyle = col;
      c.fillText(`${d.cls} #${d.id} ${(d.score * 100) | 0}%`, x + 3, Math.max(14, y - 4));
    }
    for (const t of S.tracks.values()) if (t.pose && t.cls === 'person' && performance.now() - t.last < 600) drawPose(c, t.pose);
    for (const m of modules) if (m.cfg.enabled && m.draw) { try { m.draw(c, W, H); } catch (e) { console.error(m.id, e); } }
    if (S.edit) drawEdit(c, W, H);
  }
  const BONES = [[5, 7], [7, 9], [6, 8], [8, 10], [5, 6], [5, 11], [6, 12], [11, 12], [11, 13], [13, 15], [12, 14], [14, 16]];
  function drawPose(c, kp) {
    c.strokeStyle = '#bb9af7';
    for (const [a, b] of BONES) if (kp[a].s > 0.3 && kp[b].s > 0.3) { c.beginPath(); c.moveTo(kp[a].x, kp[a].y); c.lineTo(kp[b].x, kp[b].y); c.stroke(); }
  }
  function drawPoly(c, pts, W, H, color, label, closed = true) {
    if (!pts?.length) return;
    c.strokeStyle = color; c.fillStyle = color + '33'; c.beginPath();
    pts.forEach(([x, y], i) => i ? c.lineTo(x * W, y * H) : c.moveTo(x * W, y * H));
    if (closed) { c.closePath(); c.fill(); } c.stroke();
    if (label) { c.fillStyle = color; c.fillText(label, pts[0][0] * W + 4, pts[0][1] * H + 16); }
  }
  function drawEdit(c, W, H) {
    const e = S.edit; drawPoly(c, e.pts, W, H, '#ffffff', null, false);
    const rad = Math.max(9, W / 55);   // big dots: easy to see and to tap the first one on a phone
    if (e.kind === 'zone' && e.pts.length >= 3) { c.save(); c.setLineDash([8, 6]); c.beginPath(); c.moveTo(e.pts.at(-1)[0] * W, e.pts.at(-1)[1] * H); c.lineTo(e.pts[0][0] * W, e.pts[0][1] * H); c.stroke(); c.restore(); }
    e.pts.forEach(([x, y], i) => { c.fillStyle = i ? '#fff' : '#ffb000'; c.beginPath(); c.arc(x * W, y * H, rad, 0, 7); c.fill(); c.fillStyle = '#000'; c.font = `bold ${Math.round(rad * 1.2)}px system-ui`; c.textAlign = 'center'; c.fillText(String(i + 1), x * W, y * H + rad * 0.42); c.textAlign = 'left'; });
  }

  // ---------- geometry editor (touch friendly) ----------
  function startEdit(m, kind, done) {
    S.edit = { m, kind, pts: [], done, paused: false };
    const v = S.video;   // freeze the picture while drawing so the boundary lands where you tap (resumed in finishEdit)
    if (v && typeof v.pause === 'function' && !v.paused && !v.ended && v.readyState >= 2) { try { v.pause(); S.edit.paused = true; } catch { } }
    $('editBar').hidden = false;
    $('editMsg').textContent = kind === 'line' ? `${m.name}: tap 2 points for the line` : `${m.name}: tap the corners (3+) around the area — tap the first dot again or press Done to close it`;
    $('stage').scrollIntoView({ behavior: 'smooth', block: 'start' });
    if (!S.running) draw();
  }
  function finishEdit(ok) {
    const e = S.edit; S.edit = null; $('editBar').hidden = true;
    if (ok && e && ((e.kind === 'line' && e.pts.length === 2) || (e.kind === 'zone' && e.pts.length >= 3))) e.done(e.pts.map(([x, y]) => [+x.toFixed(3), +y.toFixed(3)]));
    else if (ok) toast(e?.kind === 'line' ? 'A line needs 2 points' : 'A zone needs at least 3 points', 'warning');
    if (e?.paused && S.video?.paused) S.video.play?.().catch(() => { });
    if (!S.running) draw();
  }
  function overlayPoint(ev) {
    const r = S.overlay.getBoundingClientRect(), W = S.W, H = S.H, sc = Math.min(r.width / W, r.height / H);
    const ox = r.left + (r.width - W * sc) / 2, oy = r.top + (r.height - H * sc) / 2;
    return [Math.min(1, Math.max(0, (ev.clientX - ox) / sc / W)), Math.min(1, Math.max(0, (ev.clientY - oy) / sc / H))];
  }

  // ---------- event bus ----------
  const snapC = document.createElement('canvas');
  function snapshot(maxW = 960) {
    if (!S.video?.videoWidth) return null;
    const sc = Math.min(1, maxW / S.video.videoWidth); snapC.width = S.video.videoWidth * sc; snapC.height = S.video.videoHeight * sc;
    const x = snapC.getContext('2d'); x.drawImage(S.video, 0, 0, snapC.width, snapC.height); x.drawImage(S.overlay, 0, 0, snapC.width, snapC.height);
    x.fillStyle = 'rgba(0,0,0,.55)'; x.fillRect(0, 0, snapC.width, 24); x.fillStyle = '#fff'; x.font = '15px system-ui'; x.fillText(new Date().toLocaleString(), 6, 17);
    return snapC;
  }
  function thumbOf(c, w = 160) { const t = document.createElement('canvas'); t.width = w; t.height = Math.round(c.height * w / c.width); t.getContext('2d').drawImage(c, 0, 0, t.width, t.height); return t.toDataURL('image/jpeg', 0.6); }
  function saveEvents() {
    S.events = S.events.slice(-500);
    const copy = S.events.map((e, i) => i < S.events.length - 60 ? { ...e, thumb: null } : e);
    if (!LS.set('sc_events', copy)) LS.set('sc_events', copy.map(e => ({ ...e, thumb: null })));
  }
  function emit(m, type, msg, opt = {}) {
    const snap = opt.canvas || snapshot();
    const ev = { id: Date.now().toString(36) + Math.random().toString(36).slice(2, 5), t: Date.now(), module: m.id, type, msg, sev: opt.severity || 'info', track: opt.trackId ?? null, src: S.source, thumb: snap ? thumbOf(snap) : null };
    S.events.push(ev); saveEvents();
    m.counts[type] = (m.counts[type] || 0) + 1; saveCounts(m);
    toast(`${m.icon} ${msg}`, ev.sev);
    if (ev.sev === 'alert') { if (G.sound) beep(); navigator.vibrate?.(200); }
    UI.onEvent?.(ev, m);
    const key = m.id + ':' + type, cd = (m.cfg.cooldown ?? 30) * 1000;
    if (m.cfg.telegram && (S.source === 'camera' || G.testTelegram) && G.tgToken && G.tgChat && Date.now() - (S.lastSent[key] || 0) >= cd) {
      S.lastSent[key] = Date.now();
      const cap = `${m.icon} [${m.name}] ${msg}\n${new Date().toLocaleString()}`;
      if (snap) snap.toBlob(b => telegram(cap, b), 'image/jpeg', 0.85); else telegram(cap);
    }
    return ev;
  }
  let actx = null;
  function beep() { try { actx = actx || new AudioContext(); const o = actx.createOscillator(), g = actx.createGain(); o.frequency.value = 880; g.gain.value = 0.08; o.connect(g); g.connect(actx.destination); o.start(); o.stop(actx.currentTime + 0.25); } catch { } }
  async function telegram(text, blob) {
    if (!G.tgToken || !G.tgChat) return false;
    const fd = new FormData(); fd.append('chat_id', G.tgChat);
    let method = 'sendMessage';
    if (blob) { method = 'sendPhoto'; fd.append('photo', blob, 'event.jpg'); fd.append('caption', text.slice(0, 1024)); } else fd.append('text', text.slice(0, 4000));
    try { const r = await fetch(`https://api.telegram.org/bot${G.tgToken}/${method}`, { method: 'POST', body: fd }); const j = await r.json(); if (!j.ok) throw new Error(j.description); return true; }
    catch (e) { toast('Telegram error: ' + e.message, 'warning'); return false; }
  }
  function toast(msg, sev = 'info') {
    const t = document.createElement('div'); t.className = 'toast ' + sev; t.textContent = msg; $('toasts').appendChild(t);
    setTimeout(() => t.classList.add('out'), 3500); setTimeout(() => t.remove(), 4000);
    while ($('toasts').children.length > 4) $('toasts').firstChild.remove();
  }

  // ---------- module registry ----------
  const COMMON = { enabled: false, telegram: true, cooldown: 30, schedule: '' };
  function register(m) {
    m.cfg = Object.assign({}, COMMON, m.defaults || {}, LS.get('mod_' + m.id, {}));
    const today = new Date().toDateString(), c = LS.get('cnt_' + m.id, {});
    m.counts = c.day === today ? c.counts : {};
    m.save = () => LS.set('mod_' + m.id, m.cfg);
    m.active = () => geo.inSchedule(m.cfg.schedule);
    m.emit = (type, msg, opt) => emit(m, type, msg, opt);
    modules.push(m);
    return m;
  }
  function saveCounts(m) { LS.set('cnt_' + m.id, { day: new Date().toDateString(), counts: m.counts }); }
  function resetCounts(m) { m.counts = {}; saveCounts(m); m.reset?.(); }

  // ---------- camera ----------
  // Shared setup for any source (camera stream, video file, still image). S.video must expose videoWidth/videoHeight.
  function beginSource() {
    const vw = S.video.videoWidth, vh = S.video.videoHeight, sc = Math.min(1, 960 / vw);
    S.overlay.width = Math.round(vw * sc); S.overlay.height = Math.round(vh * sc);  // overlay space (<=960px wide) for drawing & geometry
    S.vx = vw / S.overlay.width; S.vy = vh / S.overlay.height;                     // overlay -> video pixel scale
    S.SH = Math.round(S.SW * vh / vw); S.small.width = S.SW; S.small.height = S.SH; S.prevGray = null;
    S.tracks.clear(); S.dets = []; S.lastDet = 0;
    S.running = true; UI.onRunning?.(true);
    loop();
  }
  async function loadModels() {
    if (!S.coco) {
      try { await loadDetector(); }
      catch (e) { S.detErr = 'detector unavailable: ' + e.message; status('⚠ Detector failed (' + e.message + ') — running motion only'); UI.onBackend?.(); }
    }
    if (modules.some(m => m.cfg.enabled && m.needsPose)) loadPose();
    return true;
  }
  async function start() {
    if (!window.isSecureContext) { alert('Camera needs HTTPS'); return; }
    if (S.running) stop();
    useVideoEl(); S.source = 'camera';
    try {
      S.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: G.facing, width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false });
    } catch (e) { status('Camera error: ' + e.message); alert('Camera error: ' + e.message); return; }
    S.video.srcObject = S.stream; await S.video.play();
    beginSource();
    if (await loadModels()) status('Running · ' + S.backend);
  }
  function stop() {
    S.running = false; S.stream?.getTracks().forEach(t => t.stop()); S.stream = null; S.dets = []; S.tracks.clear();
    if (S.source !== 'camera') { const v = $('video'); v.pause(); }
    S.octx?.clearRect(0, 0, S.W, S.H); UI.onRunning?.(false); status('Stopped');
  }

  // ---------- test with a file (image or video) through the exact same pipeline ----------
  function useVideoEl() {
    S.video = $('video'); S.video.hidden = false; $('fileCanvas').hidden = true; S.fileImg = null;
    if (S.fileUrl) { URL.revokeObjectURL(S.fileUrl); S.fileUrl = null; }
    S.video.removeAttribute('src'); S.video.srcObject = null; S.video.loop = false; S.video.onended = null;
  }
  function countsNow() { const o = {}; for (const m of modules) o[m.id] = { ...m.counts }; return o; }
  async function startFile(file, opt = {}) {
    if (S.running) stop();
    useVideoEl();
    const url = URL.createObjectURL(file), isVideo = file.type.startsWith('video/') || /\.(mp4|webm|mov|m4v|ogv)$/i.test(file.name);
    S.fileUrl = url; S.file = { name: file.name, type: isVideo ? 'video' : 'image', size: file.size };
    S.source = 'file:' + file.name; S.fileStart = { t: Date.now(), counts: countsNow(), events: S.events.length };
    status('Loading models…'); if (!(await loadModels())) return false;
    if (isVideo) {
      const v = S.video; v.muted = true; v.playsInline = true; v.src = url; v.playbackRate = opt.speed || 1;
      await new Promise((res, rej) => { v.onloadeddata = res; v.onerror = () => rej(new Error('This browser cannot decode this video (try mp4/H.264 or webm)')); });
      v.onended = () => finishFile();
      beginSource();
      if (modules.some(m => m.cfg.enabled && m.needsDraw?.())) { v.pause(); v.currentTime = 0; toast('Paused on the first frame — draw the boundary (Modules → ➕ Draw zone), then press ▶ Play', 'warning'); }   // e.g. farm module with no boundary yet
      else await v.play().catch(() => {});
    } else {
      const im = new Image(); im.src = url;
      await im.decode().catch(() => { throw new Error('Cannot decode this image'); });
      const c = $('fileCanvas'), sc = Math.min(1, 1920 / Math.max(im.naturalWidth, im.naturalHeight));
      c.width = Math.round(im.naturalWidth * sc); c.height = Math.round(im.naturalHeight * sc); c.getContext('2d').drawImage(im, 0, 0, c.width, c.height);
      Object.defineProperty(c, 'videoWidth', { configurable: true, get: () => c.width });
      Object.defineProperty(c, 'videoHeight', { configurable: true, get: () => c.height });
      $('video').hidden = true; c.hidden = false; S.video = c; S.fileImg = im; S.fileTicks = 0; S.fileTarget = Math.max(1, Math.min(100, opt.frames || 10));
      beginSource();
    }
    status(`Testing ${file.name} · ${S.backend}`); UI.onFileState?.('running');
    return true;
  }
  function finishFile() {
    if (S.source === 'camera' || !S.fileStart) return;
    const before = S.fileStart.counts, diff = {};
    for (const m of modules) for (const [k, v] of Object.entries(m.counts)) { const d = v - (before[m.id]?.[k] || 0); if (d > 0) (diff[m.id] ||= {})[k] = d; }
    const evs = S.events.slice(S.fileStart.events).filter(e => e.src === S.source);
    const res = { source: S.source, file: S.file, events: evs, counts: diff, objects: [...new Set(S.dets.map(d => d.cls))], tracks: S.nextId };
    if (S.fileImg) { S.running = false; draw(); UI.onRunning?.(false); }   // keep the final overlay on screen
    status(`Test finished · ${evs.length} event(s)`); UI.onFileState?.('done', res);
    S.lastResult = res; return res;
  }
  function stopFile() { stop(); useVideoEl(); S.source = 'camera'; S.file = null; UI.onFileState?.('idle'); status('Idle'); }
  async function switchCamera() { G.facing = G.facing === 'user' ? 'environment' : 'user'; saveG(); if (S.running) { stop(); await start(); } }

  function init() {
    const gf = new URLSearchParams(location.search).get('gpufail');   // test hook: ?gpufail=webgl|wasm (init) or detect (inference)
    if (gf) S.failNext = gf;
    S.video = $('video'); S.overlay = $('overlay'); S.octx = S.overlay.getContext('2d');
    S.small = document.createElement('canvas'); S.sctx = S.small.getContext('2d', { willReadFrequently: true });
    S.overlay.addEventListener('pointerdown', ev => {
      if (!S.edit) return; ev.preventDefault();
      const p = overlayPoint(ev), e = S.edit, r = S.overlay.getBoundingClientRect();
      if (e.kind === 'zone' && e.pts.length >= 3 && Math.hypot((p[0] - e.pts[0][0]) * r.width, (p[1] - e.pts[0][1]) * r.height) < 28) return finishEdit(true);   // tap the first dot (28 css px) to close
      e.pts.push(p); if (!S.running) draw();
      if (e.kind === 'line' && e.pts.length === 2) finishEdit(true);
    });
    $('editDone').onclick = () => finishEdit(true); $('editCancel').onclick = () => finishEdit(false);
    $('editUndo').onclick = () => { S.edit?.pts.pop(); if (!S.running) draw(); };
  }

  return { VERSION, $, LS, esc, G, saveG, S, PATHS, ANIMALS, VEHICLES, geo, torsoAngle, modules, register, resetCounts, emit, telegram, toast, status,
    start, stop, switchCamera, init, startFile, useVideoEl, beginSource, loadModels, finishFile, stopFile, startEdit, drawPoly, draw, snapshot, saveEvents, initBackend, loadPose, moving, fallbackBackend, setBackendPref, backendOrder };
})();
const UI = {};
