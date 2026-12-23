/* Pi Motion Cam web — farm boundary entry logic (pure, no DOM, unit-tested in Node and in the browser).
 *
 * Decides when a tracked animal / person goes from OUTSIDE a boundary polygon to INSIDE it (foot-point = bottom-centre of
 * the box). Robust against detector flicker: an entry needs `confirmIn` consecutive inside observations, going back out
 * needs `confirmOut` outside observations (so a box jittering on the fence line fires once), and when the tracker loses an
 * animal and gives it a new id a moment later in the same place, the new id inherits "already inside" instead of firing
 * again (position hand-over + per-zone cooldown).
 *
 * Whoever is already inside when the video / camera starts did not "enter": they are returned once in `already` instead.
 */
'use strict';
const SFarmLogic = (() => {
  const CATTLE = ['cow', 'sheep', 'horse'];   // buffalo and goats are reported as cow / sheep by the detector
  const ANIMALS = ['dog', 'cat', 'bird', 'bear', 'elephant', 'zebra', 'giraffe'];
  const KINDS = ['cattle', 'animal', 'human'];
  const kindOf = cls => cls === 'person' ? 'human' : CATTLE.includes(cls) ? 'cattle' : ANIMALS.includes(cls) ? 'animal' : null;
  const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);

  function inPoly(p, poly) { let c = false; for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) { const [xi, yi] = poly[i], [xj, yj] = poly[j]; if ((yi > p[1]) !== (yj > p[1]) && p[0] < (xj - xi) * (p[1] - yi) / (yj - yi) + xi) c = !c; } return c; }

  function create(opt = {}) {
    const k = Object.assign({ confirmIn: 2, confirmOut: 3, newArrivalMs: 2500, gapMs: 5000, inheritMs: 6000, inheritDist: 0.1 }, opt);
    let t0 = null, lastTick = 0, told = false;
    const states = new Map(), lastIn = [], recent = [];
    function reset() { t0 = null; told = false; states.clear(); lastIn.length = 0; recent.length = 0; }
    /* tracks: [{id, cls, first, foot:[nx,ny]}] (normalised foot-point, `first` on the same clock as `now`)
       zones: [{name, points}] · cooldownMs: the same kind entering at the same place again within this time counts once
       returns { entries: [{track, zi, kind}], already: null | {cattle, animal, human}, inside: {cattle, animal, human}, perZone: [same] } */
    function step({ now, tracks, zones, cooldownMs = 4000 }) {
      if (t0 === null || now - lastTick > k.gapMs) reset();
      if (t0 === null) t0 = now;
      lastTick = now;
      const entries = [], ids = { cattle: new Set(), animal: new Set(), human: new Set() }, perZone = zones.map(() => ({ cattle: 0, animal: 0, human: 0 }));
      for (const tr of tracks) {
        const kind = kindOf(tr.cls); if (!kind) continue;
        zones.forEach((z, zi) => {
          const key = tr.id + '|' + zi, ins = inPoly(tr.foot, z.points);
          let s = states.get(key);
          if (!s) {                                                    // first sighting of this track in this zone
            let arrived = ins && tr.first - t0 > k.newArrivalMs;       // appeared after start => a real arrival
            if (arrived && lastIn.some(l => l.zi === zi && l.kind === kind && now - l.t < k.inheritMs && dist(l.p, tr.foot) < k.inheritDist)) arrived = false;   // same animal, new id
            s = { st: ins && !arrived ? 'in' : 'out', n: 0 }; states.set(key, s);
          }
          if (s.st === 'out') {
            if (ins) {
              if (++s.n >= k.confirmIn) {
                s.st = 'in'; s.n = 0;
                const dup = recent.some(r => r.zi === zi && r.kind === kind && now - r.t < cooldownMs && dist(r.p, tr.foot) < k.inheritDist);
                if (!dup) { recent.push({ zi, kind, p: tr.foot, t: now }); entries.push({ track: tr, zi, kind }); }
              }
            } else s.n = 0;
          } else if (!ins) { if (++s.n >= k.confirmOut) { s.st = 'out'; s.n = 0; } } else s.n = 0;
          if (s.st === 'in') {
            ids[kind].add(tr.id); perZone[zi][kind]++;
            const l = lastIn.find(x => x.key === key); if (l) { l.p = tr.foot; l.t = now; } else lastIn.push({ key, zi, kind, p: tr.foot, t: now });
          }
        });
      }
      if (states.size > 400) for (const key of [...states.keys()].slice(0, 200)) states.delete(key);
      for (let i = lastIn.length - 1; i >= 0; i--) if (now - lastIn[i].t > k.inheritMs) lastIn.splice(i, 1);
      for (let i = recent.length - 1; i >= 0; i--) if (now - recent[i].t > Math.max(cooldownMs, 1000)) recent.splice(i, 1);
      const inside = { cattle: ids.cattle.size, animal: ids.animal.size, human: ids.human.size };
      let already = null; if (!told && now - t0 >= k.newArrivalMs) { told = true; if (inside.cattle + inside.animal + inside.human > entries.length) already = inside; }
      return { entries, already, inside, perZone };
    }
    return { step, reset };
  }
  const api = { CATTLE, ANIMALS, KINDS, kindOf, inPoly, create };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  return api;
})();
