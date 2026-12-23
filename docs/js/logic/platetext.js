/* Pi Motion Cam web — number-plate text rules and voting (pure logic, unit-tested in Node).
 * normalize(raw) -> { plate, indian } | null      vote() -> collects the reads of one vehicle and names the winner */
'use strict';
const SPlate = (() => {
  const L2D = { O: '0', Q: '0', D: '0', I: '1', L: '1', Z: '2', S: '5', B: '8', G: '6', T: '7' }, D2L = { 0: 'O', 1: 'I', 2: 'Z', 5: 'S', 8: 'B', 6: 'G', 7: 'T', 4: 'A' };
  const STATES = 'AN AP AR AS BR CG CH DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR PB PY RJ SK TG TN TR TS UK UP WB'.split(' ');
  const CONF = { N: 'WMH', W: 'NMV', M: 'NWH', H: 'NM', U: 'VW', V: 'UW', K: 'X', X: 'K', O: 'D', D: 'O', R: 'P', P: 'R', T: 'J', J: 'T', C: 'G', G: 'C', L: 'I', I: 'L' };
  function coerce(s, shape) { let o = ''; for (let i = 0; i < s.length; i++) { const c = s[i], v = shape[i] === 'D' ? (/\d/.test(c) ? c : L2D[c]) : /[A-Z]/.test(c) ? c : D2L[c]; if (!v) return null; o += v; } return o; }
  function fixState(v) {   // repair one confusable letter of the state code (NB -> WB)
    if (STATES.includes(v.slice(0, 2))) return v;
    for (let i = 0; i < 2; i++) for (const r of CONF[v[i]] || '') { const t = i ? v[0] + r + v.slice(2) : r + v.slice(1); if (STATES.includes(t.slice(0, 2))) return t; }
    return null;
  }
  // Indian: SS DD L{0,3} DDDD (MH12AB1234, DL3CAF1234) or Bharat series DD BH DDDD L{1,2}. The whole text must fit; otherwise the raw text is kept.
  function normalize(raw) {
    const s = String(raw || '').toUpperCase().replace(/[^A-Z0-9]/g, ''); if (s.length < 4 || s.length > 11) return null;
    for (const dl of [2, 1]) { const ll = s.length - 6 - dl; if (ll < 0 || ll > 3) continue; const c = coerce(s, 'LL' + 'D'.repeat(dl) + 'L'.repeat(ll) + 'DDDD'), v = c && fixState(c); if (v && s.length >= 8) return { plate: v, indian: true }; }
    if (s.length === 9 || s.length === 10) { const v = coerce(s, 'DDLLDDDD' + 'L'.repeat(s.length - 8)); if (v && v.slice(2, 4) === 'BH') return { plate: v, indian: true }; }
    return /\d/.test(s) && s.length >= 5 ? { plate: s, indian: false } : null;
  }
  // How badly a plate sits in a vehicle box (0 = perfect: in the middle, at about 70% of the height). Infinity = outside of it.
  function fit(p, v) {
    const x = (p[0] + p[2] / 2 - v[0]) / Math.max(v[2], 1), y = (p[1] + p[3] / 2 - v[1]) / Math.max(v[3], 1);
    return x >= 0 && x <= 1 && y >= 0 && y <= 1.05 ? Math.abs(x - 0.5) + Math.abs(y - 0.7) : Infinity;
  }
  // In traffic the boxes overlap: is this the plate of this vehicle, or of another one in front of or behind it?
  const belongs = (p, vehicle, others) => { const f = fit(p, vehicle); return f < Infinity && others.every(o => fit(p, o) >= f); };
  function vote({ minConf = 0.75, votes = 2, indianOnly = false } = {}) {
    const reads = new Map();
    return {
      add(raw, conf) {
        const n = normalize(raw); if (!n || conf < minConf * (n.indian ? 0.8 : 1) || indianOnly && !n.indian) return null;
        const r = reads.get(n.plate) || { ...n, n: 0, conf: 0 }; r.n++; r.conf = Math.max(r.conf, conf); reads.set(n.plate, r); return r;
      },
      // a text that is not a full Indian plate is often one with letters cut off: it needs two more equal reads
      winner() { const w = [...reads.values()].sort((a, b) => b.n * b.conf + (b.indian ? 2 : 0) - a.n * a.conf - (a.indian ? 2 : 0))[0]; return w ? { ...w, sure: w.n >= votes + (w.indian ? 0 : 2) || w.indian && w.conf >= 0.97 } : null; },
    };
  }
  const api = { normalize, vote, belongs, STATES };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  return api;
})();
