/* Pi Motion Cam web — multi-object tracker (pure logic): greedy overlap + distance matching, stable ids. Boxes in picture pixels. */
'use strict';
const STracker = (() => {
  // labels the detector mixes up on one and the same object
  const GROUPS = [['car', 'truck', 'bus'], ['cow', 'sheep', 'horse', 'dog', 'cat', 'elephant', 'bear', 'zebra', 'giraffe'], ['motorcycle', 'bicycle'], ['chair', 'couch', 'bench'], ['laptop', 'tv', 'cell phone', 'remote', 'book']];
  const same = (a, b) => a === b || GROUPS.some(g => g.includes(a) && g.includes(b));
  function iou(a, b) { const ix = Math.max(0, Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0])), iy = Math.max(0, Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1])), i = ix * iy, u = a[2] * a[3] + b[2] * b[3] - i; return u ? i / u : 0; }
  function dedupe(dets) {   // one animal reported as cow AND horse is one object
    const out = []; for (const d of [...dets].sort((a, b) => b.score - a.score)) if (!out.some(o => same(o.cls, d.cls) && iou(o.box, d.box) > 0.5)) out.push(d);
    return out;
  }
  function create(opt = {}) {
    const k = Object.assign({ lostMs: 4000, maxDist: 0.2 }, opt), tracks = new Map(); let next = 1;
    function assign(t, d, now) {
      t.votes[d.cls] = (t.votes[d.cls] || 0) + d.score; if (t.votes[d.cls] > (t.votes[t.cls] || 0)) t.cls = d.cls;   // majority label
      t.box = d.box; t.score = d.score; t.last = now; t.hits++; d.id = t.id;
    }
    function update(raw, now, W) {   // -> tracks seen now
      const dets = dedupe(raw), pairs = [];
      dets.forEach((d, di) => { for (const t of tracks.values()) {
        if (!same(t.cls, d.cls)) continue;
        const dist = Math.hypot(d.box[0] + d.box[2] / 2 - t.box[0] - t.box[2] / 2, d.box[1] + d.box[3] / 2 - t.box[1] - t.box[3] / 2), ov = iou(d.box, t.box);
        if (!ov && dist > Math.min(k.maxDist * W, 1.5 * Math.max(t.box[2], t.box[3]) + 0.03 * W)) continue;   // a small far object can't jump across the picture
        pairs.push([ov - dist / W, di, t.id]);
      } });
      pairs.sort((a, b) => b[0] - a[0]); const ud = new Set(), ut = new Set();
      for (const [, di, id] of pairs) if (!ud.has(di) && !ut.has(id)) { ud.add(di); ut.add(id); assign(tracks.get(id), dets[di], now); }
      dets.forEach((d, di) => { if (!ud.has(di)) { const t = { id: next++, cls: d.cls, votes: {}, box: d.box, first: now, last: now, hits: 0, flags: {} }; tracks.set(t.id, t); assign(t, d, now); } });
      for (const [id, t] of tracks) if (now - t.last > k.lostMs) tracks.delete(id);
      return { dets, seen: [...tracks.values()].filter(t => t.last === now) };
    }
    return { update, tracks, clear() { tracks.clear(); } };
  }
  const api = { create, same, iou, dedupe };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  return api;
})();
