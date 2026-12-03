/* Pi Motion Cam web — unnamed-object locker (pure logic, no DOM; unit-tested in Node).
 *
 * The detector (COCO-SSD) misses small things (a pen, a coin, a tool). This module finds those regions in a
 * blurred grayscale frame (edge / contour segmentation) and locks them as "Obj 1", "Obj 2", …. Every compare
 * interval it checks each locked patch in place (normalized cross-correlation, robust to a small brightness
 * change) and, if that fails, searches a local window for a shift. Results: ok / moved / missing.
 *
 * find(gray, W, H, cocoBoxes, opt)  -> [{ id, cls: 'Obj 1', box: [x,y,w,h] }]
 * create() -> { lock(gray, W, H, cocoBoxes), check(gray, W, H), disarm(), objects, set(opt) }
 * Boxes and gray are in the SAME pixel space.
 */
'use strict';
const SLockAnon = (() => {
  const DEF = { minFrac: 0.001, maxFrac: 0.4, cap: 30, thr: 0.65, moveTol: 0.35, pad: 0.25, tw: 16, minGrad: 16 };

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
    boxes.sort((a, b) => b[2] * b[3] - a[2] * a[3]);
    boxes = boxes.slice(0, k.cap);
    boxes.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    return boxes.map((box, i) => ({ id: 'O' + (i + 1), cls: 'Obj ' + (i + 1), box, anon: true }));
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

  function verdict(hit, obj, k) {
    if (hit.score < k.thr) return { status: 'missing', ...hit };
    const dist = Math.hypot(hit.dx, hit.dy), lim = Math.max(4, k.moveTol * Math.max(obj.box[2], obj.box[3], 1));
    if (dist >= lim) return { status: 'moved', dist, mult: dist / Math.max(obj.box[2], obj.box[3], 1), ...hit };
    return { status: 'ok', ...hit };
  }

  function create(opt = {}) {
    const k = Object.assign({}, DEF, opt);
    let objects = [], done = new Map();
    function lock(gray, W, H, cocoBoxes) {
      objects = find(gray, W, H, cocoBoxes, k).map(o => ({ ...o, tmpl: zpatch(gray, W, H, o.box, k.pad, k.tw, k.tw) }));
      done = new Map();
      return objects.map(({ id, cls, box, anon }) => ({ id, cls, box, anon }));
    }
    function check(gray, W, H) {
      const res = { type: 'check', moved: [], missing: [], ok: 0 };
      for (const o of objects) {
        const hit = verdict(locate(gray, W, H, o, k), o, k);
        if (hit.status === 'ok') { res.ok++; done.delete('m' + o.id); done.delete('x' + o.id); }
        else if (hit.status === 'moved') { if (!done.has('m' + o.id)) { done.set('m' + o.id, 1); res.moved.push({ obj: { id: o.id, cls: o.cls, box: o.box, anon: true }, to: [o.box[0] + hit.dx, o.box[1] + hit.dy, o.box[2], o.box[3]], dist: hit.dist, mult: hit.mult, score: hit.score }); } }
        else if (!done.has('x' + o.id)) { done.set('x' + o.id, 1); res.missing.push({ obj: { id: o.id, cls: o.cls, box: o.box, anon: true }, score: hit.score }); }
      }
      return res;
    }
    function disarm() { objects = []; done = new Map(); }
    return { lock, check, disarm, get objects() { return objects.map(({ id, cls, box, anon }) => ({ id, cls, box, anon })); }, set(o) { Object.assign(k, o); }, opts: k };
  }

  const api = { find, create, iou, zpatch, blur, DEF };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  return api;
})();
