// Unit tests for docs/js/occlearn.js and docs/js/workcycle.js. Run: node tests/test_occ_work.js
const assert = require('assert'), O = require('../docs/js/occlearn.js'), W = require('../docs/js/workcycle.js');
// --- occupancy correction ---
assert.equal(O.apply(5, O.fit([])), 5);
let m = O.fit([{ raw: 4, actual: 6 }, { raw: 2, actual: 3 }, { raw: 6, actual: 9 }]); assert.equal(m.mode, 'factor'); assert.ok(Math.abs(m.factor - 1.5) < 0.01); assert.equal(O.apply(8, m), 12);
m = O.fit([{ raw: 3, actual: 5 }, { raw: 5, actual: 7 }, { raw: 1, actual: 3 }, { raw: 8, actual: 10 }]); assert.equal(m.mode, 'offset'); assert.equal(O.apply(4, m), 6); assert.equal(O.apply(0, m), 2);
m = O.fit([{ raw: 6, actual: 3 }]); assert.equal(O.apply(6, m), 3); assert.equal(O.apply(0, m), 0);                 // over-counting, never negative
m = O.fit([{ raw: 4, actual: 8 }, { raw: 4, actual: 4 }, { raw: 4, actual: 4 }, { raw: 4, actual: 4 }, { raw: 4, actual: 4 }, { raw: 4, actual: 4 }, { raw: 4, actual: 4 }]); assert.equal(O.apply(4, m), 4);  // newer samples win
assert.ok(/learned/.test(O.describe(O.fit([{ raw: 1, actual: 2 }]))));
// --- periodicity ---
const sine = (period, n = 150, dt = 0.1, noise = 0.15, seed = 1) => { let r = seed; const rnd = () => (r = (r * 16807) % 2147483647) / 2147483647 - 0.5; return Array.from({ length: n }, (_, i) => Math.sin(2 * Math.PI * i * dt / period) + noise * rnd()); };
for (const p of [0.8, 1.5, 2.5, 4]) { const r = W.periodicity(sine(p, p > 3 ? 200 : 150)); assert.ok(r, 'period ' + p); assert.ok(Math.abs(r.period - p) < 0.15 * p, `period ${p} got ${r.period}`); assert.ok(Math.abs(r.rate - 60 / p) < 0.15 * 60 / p); }
let r = W.periodicity(sine(1.5).map((v, i) => v + i * 0.02)); assert.ok(r && Math.abs(r.period - 1.5) < 0.25, 'trend');       // slow drift removed
let seed = 7; const noise = Array.from({ length: 150 }, () => (seed = (seed * 16807) % 2147483647) / 2147483647); assert.equal(W.periodicity(noise), null, 'noise is not periodic');
assert.equal(W.periodicity(new Array(150).fill(3)), null); assert.equal(W.periodicity([1, 2, 3]), null);
// resample irregular timestamps
const pts = []; for (let t = 0; t < 12000; t += 130 + (t % 3) * 30) pts.push([t, Math.sin(2 * Math.PI * t / 1000 / 2)]); r = W.periodicity(W.resample(pts, 0.1)); assert.ok(r && Math.abs(r.period - 2) < 0.3, 'resampled ' + JSON.stringify(r));
console.log('occ+work OK');
