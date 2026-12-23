/* Pi Motion Cam web — page side of the inference worker: crops the picture, sends it, maps the boxes back to picture pixels.
 *   SEngine.load(feature)            -> loads what this feature needs, picks the detector model for this device
 *   SEngine.detect(src, rect, thr)   -> [{cls, score, box}]     SEngine.pose(src, box) -> 17 keypoints
 *   SEngine.plates(src, box, thr)    -> [{score, box}]          SEngine.ocr(src, box)  -> {text, conf}
 * rect / box / results are all in source-picture pixels [x, y, w, h]. */
'use strict';
const SEngine = (() => {
  const NEEDS = { farm: [], theft: [], work: ['pose'], plates: ['plate', 'ocr'] };
  // slowest detection we accept before using the small model. Farm and theft can wait for accuracy; people and cars move faster.
  const LIMIT_MS = { farm: 1500, theft: 1500, work: 450, plates: 450 }, TINY_COST = 3.6;   // tiny takes about 3.6x as long as nano
  let worker = null, seq = 0; const wait = new Map(), ready = {}, times = [];
  const st = { model: null, nanoMs: 0, error: null };

  function call(msg, transfer) {
    if (!worker) {
      worker = new Worker('js/core/worker.js?v=' + SC.VERSION);
      worker.onmessage = ({ data: r }) => { const w = wait.get(r.id); wait.delete(r.id); if (w) r.ok ? w.res(r.result) : w.rej(new Error(r.error)); };
      worker.onerror = e => { const err = new Error(e.message || 'the detector could not start in this browser'); for (const w of wait.values()) w.rej(err); wait.clear(); worker = null; for (const k in ready) delete ready[k]; };
    }
    return new Promise((res, rej) => { const id = ++seq; wait.set(id, { res, rej }); worker.postMessage({ id, ...msg }, transfer || []); });
  }
  const loadNet = n => ready[n] ||= call({ op: 'load', net: n }).catch(e => { delete ready[n]; throw e; });

  async function load(feature) {
    st.error = null;
    const fail = new URLSearchParams(location.search).get('fail');   // test hook: ?fail=tiny | nano
    try {
      const pref = SC.G.model || 'auto';
      SC.status('Loading the detector…');
      if (fail === 'nano') throw new Error('forced failure (test)');
      const nano = await loadNet('nano'); st.nanoMs = nano.ms;
      let use = pref === 'fast' ? 'nano' : pref === 'accurate' || nano.ms * TINY_COST <= LIMIT_MS[feature] ? 'tiny' : 'nano';
      if (use === 'tiny') {
        try { SC.status('Loading the accurate detector (10 MB, first time only)…'); if (fail === 'tiny') throw new Error('forced failure (test)'); await loadNet('tiny'); }
        catch (e) { console.warn('accurate model:', e.message); use = 'nano'; }
      }
      st.model = use; times.length = 0;
      for (const n of NEEDS[feature]) { SC.status(n === 'pose' ? 'Loading the body-pose model…' : 'Loading the number-plate reader…'); await loadNet(n); }
      return true;
    } catch (e) { st.error = e.message; st.model = null; throw e; }
  }

  const cv = {}, ctxOf = (w, h) => { const k = w + 'x' + h; if (!cv[k]) { const c = document.createElement('canvas'); c.width = w; c.height = h; cv[k] = c.getContext('2d', { willReadFrequently: true }); } return cv[k]; };
  function grab(src, [x, y, w, h], W, H, place) {   // letterbox (top-left), centred, or stretched crop -> RGBA bytes + mapping
    const c = ctxOf(W, H), s = Math.min(W / w, H / h), dw = place === 'stretch' ? W : w * s, dh = place === 'stretch' ? H : h * s;
    const ox = place === 'centre' ? (W - dw) / 2 : 0, oy = place === 'centre' ? (H - dh) / 2 : 0;
    c.fillStyle = place === 'pose' ? '#000' : 'rgb(114,114,114)'; c.fillRect(0, 0, W, H);
    c.filter = SC.S.dark ? 'brightness(1.8) contrast(1.3)' : 'none';
    c.drawImage(src, x, y, w, h, ox, oy, dw, dh); c.filter = 'none';
    return { data: c.getImageData(0, 0, W, H).data, back: ([bx, by, bw, bh]) => [x + (bx - ox) / s, y + (by - oy) / s, bw / s, bh / s] };
  }
  const whole = src => [0, 0, src.videoWidth || src.width, src.videoHeight || src.height];
  const clip = ([x, y, w, h], [, , W, H]) => { const a = Math.max(0, x), b = Math.max(0, y); return [a, b, Math.max(1, Math.min(W, x + w) - a), Math.max(1, Math.min(H, y + h) - b)]; };

  async function detect(src, rect, thr = 0.35, net = st.model) {
    const full = whole(src), g = grab(src, rect || full, 416, 416, 'top');
    const r = await call({ op: 'run', net, data: g.data, thr }, [g.data.buffer]);
    times.push(r.ms); if (times.length > 20) times.shift();
    return r.value.map(d => ({ cls: d.cls, score: d.score, box: clip(g.back(d.box), full) }));
  }
  async function pose(src, [x, y, w, h]) {
    const s = Math.max(w, h) * 1.2, x0 = x + w / 2 - s / 2, y0 = y + h / 2 - s / 2, g = grab(src, [x0, y0, s, s], 192, 192, 'pose');
    const r = await call({ op: 'run', net: 'pose', data: g.data }, [g.data.buffer]);
    return r.value.map(k => ({ x: x0 + k.x * s, y: y0 + k.y * s, s: k.s }));
  }
  async function plates(src, box, thr = 0.3) {
    const full = whole(src), g = grab(src, clip(box, full), 384, 384, 'centre'), r = await call({ op: 'run', net: 'plate', data: g.data, thr }, [g.data.buffer]);
    return r.value.map(d => ({ score: d.score, box: clip(g.back(d.box), full) }));
  }
  async function ocr(src, box) { const g = grab(src, clip(box, whole(src)), 128, 64, 'stretch'); return (await call({ op: 'run', net: 'ocr', data: g.data }, [g.data.buffer])).value; }
  const speed = () => { const t = [...times].sort((a, b) => a - b); return t.length ? Math.round(t[t.length >> 1]) : 0; };
  return { load, detect, pose, plates, ocr, speed, state: st };
})();
