/* Pi Motion Cam web — Theft watch item locker (pure logic, no DOM; unit-tested in Node; Pi mirror: modules/itemlock.py).
 *
 * lock()  baseline: items the detector named + small things it could not name ("Unknown 1", found by edges) + boxes the user drew.
 * check() compares every item with its own baseline patch (normalized correlation, so a small light change does not matter):
 *         in place / moved (found again nearby) / missing. New things are regions that differ from the baseline picture.
 *         An item hidden behind a person is "covered": it is judged again when the person is gone.
 *         A finding is only reported when the next check confirms it (result.recheck asks for that check to come soon).
 * Boxes and the grey picture are in the SAME pixel space. */
'use strict';
const SItemLock = (() => {
  const DEF = { minFrac: 0.0006, maxFrac: 0.35, cap: 40, busy: 15, thr: 0.65, moveTol: 0.35, pad: 0.25, tw: 16, minGrad: 16 };

  function iou(a, b) {
    const x = Math.max(a[0], b[0]), y = Math.max(a[1], b[1]);
    const x2 = Math.min(a[0] + a[2], b[0] + b[2]), y2 = Math.min(a[1] + a[3], b[1] + b[3]);
    const inter = Math.max(0, x2 - x) * Math.max(0, y2 - y), ua = a[2] * a[3] + b[2] * b[3] - inter;
    return ua > 0 ? inter / ua : 0;
  }
  const interFrac = (a, b) => {   // intersection / area(a)
    const x = Math.max(a[0], b[0]), y = Math.max(a[1], b[1]);
    const x2 = Math.min(a[0] + a[2], b[0] + b[2]), y2 = Math.min(a[1] + a[3], b[1] + b[3]);
    const inter = Math.max(0, x2 - x) * Math.max(0, y2 - y); return a[2] * a[3] > 0 ? inter / (a[2] * a[3]) : 0;
  };

  function blur(src, W, H, r = 2) {          // separable box blur
    const tmp = new Uint8Array(W * H), out = new Uint8Array(W * H), w = 2 * r + 1;
    for (let y = 0; y < H; y++) {
      let s = 0; for (let k = -r; k <= r; k++) s += src[y * W + Math.max(0, Math.min(W - 1, k))];
      for (let x = 0; x < W; x++) { tmp[y * W + x] = (s / w) | 0; s += src[y * W + Math.min(W - 1, x + r + 1)] - src[y * W + Math.max(0, x - r)]; }
    }
    for (let x = 0; x < W; x++) {
      let s = 0; for (let k = -r; k <= r; k++) s += tmp[Math.max(0, Math.min(H - 1, k)) * W + x];
      for (let y = 0; y < H; y++) { out[y * W + x] = (s / w) | 0; s += tmp[Math.min(H - 1, y + r + 1) * W + x] - tmp[Math.max(0, y - r) * W + x]; }
    }
    return out;
  }

  function gradient(g, W, H) {               // morphological gradient = max-min in a 3×3 window
    const out = new Uint8Array(W * H);
    for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
      let lo = 255, hi = 0;
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) { const v = g[(y + dy) * W + x + dx]; if (v < lo) lo = v; if (v > hi) hi = v; }
      out[y * W + x] = hi - lo;
    }
    return out;
  }

  function dilate(bw, W, H, n = 2) {
    let cur = bw;
    for (let p = 0; p < n; p++) {
      const nxt = new Uint8Array(W * H);
      for (let y = 1; y < H - 1; y++) for (let x = 1; x < W - 1; x++) {
        if (cur[y * W + x]) { nxt[y * W + x] = 1; continue; }
        if (cur[y * W + x - 1] || cur[y * W + x + 1] || cur[(y - 1) * W + x] || cur[(y + 1) * W + x]) nxt[y * W + x] = 1;
      }
      cur = nxt;
    }
    return cur;
  }

  function components(bw, W, H) {            // 8-connected; returns [{ box, area }]
    const seen = new Uint8Array(W * H), out = [];
    for (let i = 0; i < W * H; i++) {
      if (!bw[i] || seen[i]) continue;
      const stk = [i]; seen[i] = 1; let a = 0, x0 = W, y0 = H, x1 = 0, y1 = 0;
      while (stk.length) {
        const p = stk.pop(), x = p % W, y = (p / W) | 0; a++; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
        for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
          if (!dx && !dy) continue;
          const xx = x + dx, yy = y + dy; if (xx < 0 || yy < 0 || xx >= W || yy >= H) continue;
          const q = yy * W + xx; if (bw[q] && !seen[q]) { seen[q] = 1; stk.push(q); }
        }
      }
      out.push({ box: [x0, y0, x1 - x0 + 1, y1 - y0 + 1], area: a });
    }
    return out;
  }

  function merge(boxes) {
    let list = boxes.map(b => [...b]), changed = true;
    while (changed) {
      changed = false;
      for (let i = 0; i < list.length; i++) for (let j = i + 1; j < list.length; j++) {
        const a = list[i], b = list[j], ia = interFrac(a, b), ib = interFrac(b, a);
        if (iou(a, b) > 0.25 || ia > 0.5 || ib > 0.5) {
          const x = Math.min(a[0], b[0]), y = Math.min(a[1], b[1]);
          list[i] = [x, y, Math.max(a[0] + a[2], b[0] + b[2]) - x, Math.max(a[1] + a[3], b[1] + b[3]) - y];
          list.splice(j, 1); changed = true; break;
        }
      }
    }
    return list;
  }

  function around(bw, W, H, [x, y, w, h]) {   // share of edge pixels in a ring around the box
    const m = Math.max(5, Math.round(Math.max(w, h) * 0.4)), g = 2; let s = 0, n = 0;
    for (let j = Math.max(1, y - m); j < Math.min(H - 1, y + h + m); j++) for (let i = Math.max(1, x - m); i < Math.min(W - 1, x + w + m); i++) {
      if (i >= x - g && i < x + w + g && j >= y - g && j < y + h + g) continue; s += bw[j * W + i]; n++;
    }
    return n ? s / n : 0;
  }

  function find(gray, W, H, cocoBoxes, opt) {
    const k = Object.assign({}, DEF, opt);
    const g = blur(gray, W, H, 2), gr = gradient(g, W, H);
    let sum = 0, s2 = 0, n = W * H;
    for (let i = 0; i < n; i++) { sum += gr[i]; s2 += gr[i] * gr[i]; }
    const mean = sum / n, std = Math.sqrt(Math.max(0, s2 / n - mean * mean));
    const th = Math.max(k.minGrad, mean + std);
    const bw = new Uint8Array(n); for (let i = 0; i < n; i++) if (gr[i] >= th) bw[i] = 1;
    const blobs = components(dilate(bw, W, H, 2), W, H);
    const minA = k.minFrac * n, maxA = k.maxFrac * n, coco = cocoBoxes || [];
    let boxes = [];
    for (const b of blobs) {
      if (b.area < minA || b.box[2] * b.box[3] > maxA) continue;
      if (coco.some(c => iou(b.box, c) > 0.3 || interFrac(b.box, c) > 0.6)) continue;
      boxes.push(b.box);
    }
    boxes = merge(boxes).filter(b => b[2] * b[3] >= minA && b[2] * b[3] <= maxA && !coco.some(c => iou(b, c) > 0.3 || interFrac(b, c) > 0.6));
    if (boxes.length > k.busy) boxes = boxes.filter(b => around(bw, W, H, b) < 0.12);   // grass, gravel, foliage: keep only things that stand out from what is around them
    boxes.sort((a, b) => b[2] * b[3] - a[2] * a[3]);
    boxes = boxes.slice(0, k.cap);
    boxes.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    return boxes;
  }

  function zpatch(gray, W, H, box, pad, tw, th) {     // zero-mean, unit-ish patch of the (padded) box, size tw×th
    const [x, y, w, h] = box;
    const px = w * pad, py = h * pad, x0 = x - px, y0 = y - py, ww = w + 2 * px, hh = h + 2 * py;
    const out = new Float32Array(tw * th);
    let sum = 0;
    for (let j = 0; j < th; j++) for (let i = 0; i < tw; i++) {
      const xx = Math.max(0, Math.min(W - 1, Math.round(x0 + (i + 0.5) * ww / tw)));
      const yy = Math.max(0, Math.min(H - 1, Math.round(y0 + (j + 0.5) * hh / th)));
      const v = gray[yy * W + xx]; out[j * tw + i] = v; sum += v;
    }
    const mean = sum / (tw * th); let e = 0;
    for (let i = 0; i < out.length; i++) { out[i] -= mean; e += out[i] * out[i]; }
    const s = Math.sqrt(e) || 1; for (let i = 0; i < out.length; i++) out[i] /= s;
    return out;
  }
  function ncc(a, b) { let s = 0; for (let i = 0; i < a.length; i++) s += a[i] * b[i]; return s; }   // both already unit-energy (or near)

  function scoreAt(gray, W, H, obj, dx, dy, k) {
    return ncc(obj.tmpl, zpatch(gray, W, H, [obj.box[0] + dx, obj.box[1] + dy, obj.box[2], obj.box[3]], k.pad, k.tw, k.tw));
  }

  function locate(gray, W, H, obj, k) {
    const s0 = scoreAt(gray, W, H, obj, 0, 0, k);
    if (s0 >= k.thr) return { score: s0, dx: 0, dy: 0 };
    const rad = Math.min(Math.round(0.35 * Math.max(W, H)), Math.max(24, 4 * Math.max(obj.box[2], obj.box[3])));
    const step = Math.max(2, Math.round(Math.max(obj.box[2], obj.box[3]) / 8));
    let best = s0, bx = 0, by = 0;
    for (let dy = -rad; dy <= rad; dy += step) for (let dx = -rad; dx <= rad; dx += step) {
      if (!dx && !dy) continue;
      const s = scoreAt(gray, W, H, obj, dx, dy, k); if (s > best) { best = s; bx = dx; by = dy; }
    }
    for (let dy = by - step; dy <= by + step; dy++) for (let dx = bx - step; dx <= bx + step; dx++) {
      const s = scoreAt(gray, W, H, obj, dx, dy, k); if (s > best) { best = s; bx = dx; by = dy; }
    }
    return { score: best, dx: bx, dy: by };
  }


  function verdict(hit, it, k) {
    if (hit.score < k.thr || (hit.dx || hit.dy) && hit.score < k.thr + 0.1) return { status: 'missing', ...hit };   // a look-alike elsewhere must match better
    const size = Math.max(it.box[2], it.box[3], 1), dist = Math.hypot(hit.dx, hit.dy);
    return dist >= Math.max(4, k.moveTol * size) ? { status: 'moved', dist, mult: dist / size, ...hit } : { status: 'ok', ...hit };
  }

  function create(opt = {}) {
    const k = Object.assign({}, DEF, opt); let items = [], base = null, W = 0, H = 0, nextId = 1, unknowns = 0, fresh = [], shifted = false;
    const smooth = g => blur(g, W, H, 1), tmplOf = (g, box) => zpatch(g, W, H, box, k.pad, k.tw, k.tw);
    const pub = ({ tmpl, ...o }) => ({ ...o });
    function nameFor(label) { const n = items.filter(i => i.base === label).length; return n ? label + ' ' + (n + 1) : label; }
    function push(g, box, kind, label) {
      box = [Math.max(0, box[0]), Math.max(0, box[1]), box[2], box[3]]; box[2] = Math.min(W - box[0], box[2]); box[3] = Math.min(H - box[1], box[3]);
      const it = { id: 'I' + nextId++, kind, base: label || null, label: label ? nameFor(label) : 'Unknown ' + ++unknowns, box, tmpl: tmplOf(g, box), state: 'ok', bad: null };
      items.push(it); return it;
    }
    // named: [{label, box}] from the detector · ignore: boxes of people / animals (never locked) · keep: user-drawn items to carry over
    function lock(gray, w, h, named = [], ignore = [], keep = []) {
      W = w; H = h; items = []; fresh = []; nextId = 1; unknowns = 0; shifted = false; base = smooth(gray);
      for (const d of named) push(base, d.box, d.label ? 'named' : 'unknown', d.label);
      for (const m of keep) { const it = push(base, m.box, 'manual', null); if (m.label) it.label = m.label; }
      const taken = [...items.map(i => i.box), ...ignore];
      for (const box of find(gray, W, H, taken, k)) push(base, box, 'unknown', null);
      return items.map(pub);
    }
    function add(gray, box, label) {   // a box the user drew: locked as it looks now
      const g = smooth(gray), it = push(g, box, 'manual', null); if (label) it.label = label;
      for (let y = Math.floor(it.box[1]); y < it.box[1] + it.box[3]; y++) for (let x = Math.floor(it.box[0]); x < it.box[0] + it.box[2]; x++) base[y * W + x] = g[y * W + x];
      return pub(it);
    }
    const remove = id => { items = items.filter(i => i.id !== id); }, rename = (id, label) => { const i = items.find(x => x.id === id); if (i) i.label = label; };

    // people: boxes that may hide an item · dets: [{label, box}] seen now (used to name new things)
    function check(gray, { people = [], dets = [] } = {}) {
      const g = smooth(gray), res = { moved: [], missing: [], added: [], covered: 0, ok: 0, recheck: false, shifted: false }, suspects = [], busy = [];
      for (const it of items) {
        if (people.some(p => interFrac(it.box, p) > 0.15)) { it.state = it.state === 'ok' || it.state === 'covered' ? 'covered' : it.state; it.bad = null; res.covered++; continue; }
        const hit = verdict(locate(g, W, H, it, k), it, k);
        if (hit.status === 'moved' && items.some(o => o !== it && o.state === 'ok' && iou(o.box, [it.box[0] + hit.dx, it.box[1] + hit.dy, it.box[2], it.box[3]]) > 0.3)) hit.status = 'missing';   // that is its identical neighbour
        if (hit.status === 'ok') { it.state = 'ok'; it.bad = null; res.ok++; continue; }
        const to = hit.status === 'moved' ? [it.box[0] + hit.dx, it.box[1] + hit.dy, it.box[2], it.box[3]] : null; if (to) busy.push([to[0] - to[2] * 0.2, to[1] - to[3] * 0.2, to[2] * 1.4, to[3] * 1.4]);
        if (it.state === 'moved' || it.state === 'missing') { it.state = hit.status; it.to = to; continue; }   // already reported
        suspects.push({ it, hit, to });
      }
      const judged = items.length - res.covered;
      if (judged >= 3 && suspects.length >= 3 && suspects.length >= 0.6 * judged) {   // everything at once: the camera moved or the light changed, or a clean sweep
        if (suspects.every(s => s.it.bad)) { if (!shifted) { shifted = true; res.shifted = true; res.changed = suspects.length; res.judged = judged; for (const s of suspects) { s.it.state = s.hit.status; s.it.to = s.to; } } }
        else { suspects.forEach(s => { s.it.bad = s.hit.status; }); res.recheck = true; }
        return res;
      }
      for (const { it, hit, to } of suspects) {
        if (!it.bad) { it.bad = hit.status; res.recheck = true; continue; }
        it.state = hit.status; it.to = to; it.bad = null; res[hit.status].push({ item: pub(it), to, mult: hit.mult, score: hit.score });
      }
      // new things: outlined now, different from the baseline picture, and not one of our items
      const cand = [...dets.map(d => ({ box: d.box, label: d.label })), ...find(gray, W, H, dets.map(d => d.box), k).map(box => ({ box, label: null }))]
        .filter(c => ![...items.map(i => i.box), ...busy, ...people].some(b => iou(c.box, b) > 0.1 || interFrac(c.box, b) > 0.3 || interFrac(b, c.box) > 0.5))
        .filter(c => { let s = 0; const a = tmplOf(base, c.box), b = tmplOf(g, c.box); for (let i = 0; i < a.length; i++) s += a[i] * b[i]; return s < 0.5 && change(g, c.box) > 14; });
      const near = (a, b) => iou(a, b) > 0.3;
      fresh = fresh.filter(f => f.told || cand.some(c => near(c.box, f.box)));
      for (const c of cand) {
        const f = fresh.find(x => near(x.box, c.box));
        if (!f) { fresh.push({ box: c.box, told: false }); res.recheck = true; } else if (!f.told) { f.told = true; res.added.push({ label: c.label || 'Unknown object', box: c.box }); }
      }
      return res;
    }
    function change(g, [x, y, w, h]) { let s = 0, n = 0; for (let j = Math.floor(y); j < y + h && j < H; j++) for (let i = Math.floor(x); i < x + w && i < W; i++) { s += Math.abs(g[j * W + i] - base[j * W + i]); n++; } return n ? s / n : 0; }
    return { lock, add, remove, rename, check, clear() { items = []; base = null; fresh = []; }, get items() { return items.map(pub); }, get size() { return [W, H]; }, set(o) { Object.assign(k, o); } };
  }
  const api = { find, create, iou, zpatch, DEF };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  return api;
})();
