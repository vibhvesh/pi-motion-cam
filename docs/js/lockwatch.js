/* Pi Motion Cam web — "locked state" watcher (pure logic, no DOM; unit-tested in Node).
 *
 * arm()      -> LEARN for learnMs: every detection of the watched classes is clustered over many frames; objects that show up
 *               in most frames become the locked BASELINE (class + position + size). One-frame flickers are ignored.
 * observe()  -> collects detections; every intervalMs it COMPARES the last window with the baseline and reports
 *               moved   (a locked object is now somewhere else, by more than tol x its size)
 *               missing (a locked object is not there any more)
 *               added   (a new object stays in view that was not in the baseline)   [only when alertNew]
 * A detection "matches" a locked object when its class is in the same group (car/truck/bus are one group, since the
 * detector flips between them) and its centre is within tol x the object's size. Every finding is reported once until
 * the object is back in place (or the state is re-armed).
 */
'use strict';
const SLock = (() => {
  const GROUPS = [['car', 'truck', 'bus'], ['cow', 'sheep', 'horse', 'dog', 'cat'], ['chair', 'couch', 'bench'], ['laptop', 'tv', 'cell phone']];
  const grp = c => GROUPS.find(g => g.includes(c)) || [c];
  const same = (a, b) => a === b || grp(a).includes(b);
  const ctr = b => [b[0] + b[2] / 2, b[1] + b[3] / 2];
  const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  const size = b => Math.max(b[2], b[3], 1);

  function create(opt = {}) {
    const k = Object.assign({ learnMs: 2500, intervalMs: 10000, minSeen: 0.4, tol: 0.35, moveMax: 3, alertNew: true, classes: null, lockPeople: false, minTicks: 2 }, opt);
    let state = 'idle', t0 = 0, samples = [], base = [], win = [], lastCheck = 0, done = new Map();

    const watched = d => d.cls === 'person' ? k.lockPeople : (!k.classes || k.classes.includes(d.cls));
    function arm(now) { state = 'learning'; t0 = now; samples = []; base = []; win = []; done = new Map(); }
    function disarm() { state = 'idle'; base = []; win = []; samples = []; done = new Map(); }

    function cluster(ticks, minFrac, filter) {          // -> [{cls, box (mean), n, frac}]
      const cl = [];
      for (const dets of ticks) {
        const used = new Set();                         // one detection per cluster per tick
        for (const d of dets) {
          if (!filter(d)) continue;
          let best = null, bd = 1e9;
          cl.forEach((c, i) => { if (used.has(i) || !same(c.cls, d.cls)) return; const dd = dist(ctr(c.box), ctr(d.box)); if (dd < k.tol * size(c.box) && dd < bd) { bd = dd; best = i; } });
          if (best === null) { cl.push({ cls: d.cls, sum: [...d.box], n: 1, box: [...d.box], score: d.score || 0, votes: { [d.cls]: 1 } }); used.add(cl.length - 1); }
          else { const c = cl[best]; c.n++; used.add(best); c.sum = c.sum.map((v, j) => v + d.box[j]); c.box = c.sum.map(v => v / c.n); c.votes[d.cls] = (c.votes[d.cls] || 0) + 1; }
        }
      }
      return cl.map(c => ({ cls: Object.entries(c.votes).sort((a, b) => b[1] - a[1])[0][0], box: c.box, n: c.n, frac: c.n / ticks.length })).filter(c => c.frac >= minFrac && c.n >= 2);
    }

    function finalize(now) {
      base = cluster(samples, k.minSeen, watched).map((c, i) => ({ id: 'L' + (i + 1), cls: c.cls, box: c.box }));
      if (!k.lockPeople) cluster(samples, k.minSeen, d => d.cls === 'person').forEach((c, i) => base.push({ id: 'P' + (i + 1), cls: 'person', box: c.box, soft: true }));   // people already there when locking: never "moved"/"missing", and not "new" while near where they were
      state = 'armed'; lastCheck = now; win = []; samples = [];
      return { type: 'locked', baseline: base.filter(b => !b.soft) };
    }

    function check(now) {
      const ticks = win; win = []; lastCheck = now;
      if (ticks.length < k.minTicks) return null;
      const res = { type: 'check', moved: [], missing: [], added: [], ok: 0, ticks: ticks.length };
      const half = ticks.slice(Math.floor(ticks.length / 2));            // "where is it now": the later half of the window decides present / moved / missing
      const flat = half.flat().filter(d => d.cls !== 'person' || k.lockPeople || k.alertNew);
      const matched = new Set();
      const found = [];
      for (const b of base) {
        if (b.soft) continue;
        const hit = flat.find(d => same(b.cls, d.cls) && dist(ctr(d.box), ctr(b.box)) <= k.tol * size(b.box));
        if (hit) { matched.add(hit); found.push(b); res.ok++; done.delete('m' + b.id); done.delete('x' + b.id); }
      }
      const latest = cluster(half, 0.4, d => d.cls !== 'person' || k.lockPeople || k.alertNew).filter(c => !flat.some(d => matched.has(d) && dist(ctr(d.box), ctr(c.box)) < k.tol * size(c.box) && same(d.cls, c.cls)));
      const taken = new Set();
      for (const b of base) {
        if (b.soft || found.includes(b)) continue;
        let best = null, bd = 1e9;                                       // nearest unmatched same-group cluster => the object was moved
        latest.forEach((c, i) => { if (taken.has(i) || !same(b.cls, c.cls)) return; const dd = dist(ctr(c.box), ctr(b.box)); if (dd < k.moveMax * size(b.box) && dd < bd) { bd = dd; best = i; } });
        if (best !== null) {
          taken.add(best); const mult = bd / size(b.box);
          if (!done.has('m' + b.id)) { done.set('m' + b.id, 1); res.moved.push({ obj: b, to: latest[best].box, dist: bd, mult }); }
        } else if (!done.has('x' + b.id)) { done.set('x' + b.id, 1); res.missing.push({ obj: b }); }
      }
      if (k.alertNew) latest.forEach((c, i) => {
        if (taken.has(i)) return;
        if (base.some(b => same(b.cls, c.cls) && dist(ctr(b.box), ctr(c.box)) <= (b.soft ? k.moveMax : k.tol) * size(b.box))) return;
        const key = 'n' + c.cls + Math.round(ctr(c.box)[0] / (size(c.box))) + ',' + Math.round(ctr(c.box)[1] / size(c.box));
        if (!done.has(key)) { done.set(key, 1); res.added.push({ cls: c.cls, box: c.box }); }
      });
      return res;
    }

    function observe(dets, now) {
      if (state === 'learning') { samples.push(dets); return (now - t0 >= k.learnMs && samples.length >= 3) ? finalize(now) : null; }
      if (state !== 'armed') return null;
      win.push(dets);
      return now - lastCheck >= k.intervalMs ? check(now) : null;
    }
    return { arm, disarm, observe, get state() { return state; }, get baseline() { return base.filter(b => !b.soft); }, set(o) { Object.assign(k, o); }, opts: k };
  }
  const api = { create, same };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  return api;
})();
