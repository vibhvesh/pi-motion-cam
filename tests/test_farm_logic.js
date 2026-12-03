// Unit tests for docs/js/farmlogic.js (farm boundary entry state machine). Run: node tests/test_farm_logic.js
const assert = require('assert'), L = require('../docs/js/farmlogic.js');
const Z = [{ name: 'B', points: [[0.4, 0.4], [0.9, 0.4], [0.9, 0.9], [0.4, 0.9]] }];
const tr = (id, cls, x, y, first = 0) => ({ id, cls, first, foot: [x, y] });
function run(seq, opt = {}, o = {}) {   // seq: [[tracks...], ...] one entry per tick (150 ms apart)
  const e = L.create(opt), out = []; let now = 10000;
  for (const tracks of seq) { const r = e.step({ now, tracks, zones: Z, ...o }); out.push(...r.entries); now += 150; }
  return out;
}
const path = (id, cls, pts, first = 0) => pts.map(([x, y]) => [tr(id, cls, x, y, first)]);
// 1. cow walks from outside to inside -> exactly one cattle entry, labelled livestock
let ev = run(path(1, 'cow', [[0.1, 0.5], [0.2, 0.5], [0.3, 0.5], [0.45, 0.6], [0.5, 0.6], [0.55, 0.6], [0.6, 0.6]]));
assert.equal(ev.length, 1); assert.equal(ev[0].kind, 'cattle'); assert.equal(ev[0].label, 'livestock');
// 2. already inside at start -> no entry
assert.equal(run(path(1, 'cow', [[0.5, 0.6], [0.52, 0.6], [0.55, 0.6], [0.6, 0.6]])).length, 0);
// 3. jitter on the fence line (in/out/in/out) -> one entry at most, not a spam
ev = run(path(1, 'cow', [[0.1, 0.6], [0.45, 0.6], [0.45, 0.6], [0.38, 0.6], [0.45, 0.6], [0.38, 0.6], [0.45, 0.6], [0.45, 0.6], [0.45, 0.6]]));
assert.equal(ev.length, 1, 'jitter: ' + ev.length);
// 4. person -> human entry, separate kind; cattle toggle off still logs human, human toggle off drops it
ev = run(path(2, 'person', [[0.1, 0.5], [0.2, 0.5], [0.5, 0.6], [0.5, 0.6], [0.5, 0.6]]));
assert.equal(ev.length, 1); assert.equal(ev[0].kind, 'human'); assert.equal(ev[0].label, 'human');
assert.equal(run(path(2, 'person', [[0.1, 0.5], [0.2, 0.5], [0.5, 0.6], [0.5, 0.6]]), {}, { kinds: { cattle: true, human: false } }).length, 0);
assert.equal(run(path(1, 'cow', [[0.1, 0.5], [0.2, 0.5], [0.5, 0.6], [0.5, 0.6]]), {}, { kinds: { cattle: false, human: true } }).length, 0);
// 5. id switch inside the boundary (tracker lost the animal, new id in the same place) -> no second alert
const seq = [...path(1, 'cow', [[0.1, 0.5], [0.2, 0.5], [0.5, 0.6], [0.5, 0.6], [0.5, 0.6]]), [], [], ...path(7, 'cow', [[0.52, 0.6], [0.52, 0.6], [0.52, 0.6], [0.52, 0.6]], 11000)];
assert.equal(run(seq).length, 1, 'id switch');
// 6. a second, different animal entering elsewhere IS reported (herd)
ev = run([[tr(1, 'cow', 0.1, 0.5), tr(2, 'cow', 0.1, 0.8)], [tr(1, 'cow', 0.5, 0.5), tr(2, 'cow', 0.1, 0.8)], [tr(1, 'cow', 0.5, 0.5), tr(2, 'cow', 0.1, 0.8)], [tr(1, 'cow', 0.5, 0.5), tr(2, 'cow', 0.8, 0.85)], [tr(1, 'cow', 0.5, 0.5), tr(2, 'cow', 0.8, 0.85)]]);
assert.equal(ev.length, 2, 'herd ' + ev.length);
// 7. leaves and re-enters after cooldown -> second alert; within cooldown at the same spot -> suppressed
const reent = path(1, 'cow', [[0.1, 0.5], [0.5, 0.6], [0.5, 0.6], [0.1, 0.5], [0.1, 0.5], [0.1, 0.5], [0.5, 0.6], [0.5, 0.6]]);
assert.equal(run(reent, {}, { cooldownMs: 0 }).length, 2); assert.equal(run(reent, {}, { cooldownMs: 30000 }).length, 1);
// 8. dog is only cattle/animal when listed; sheep/horse are livestock, dog is "animal"
assert.equal(run(path(3, 'dog', [[0.1, 0.5], [0.5, 0.6], [0.5, 0.6]])).length, 0);
ev = run(path(3, 'dog', [[0.1, 0.5], [0.5, 0.6], [0.5, 0.6]]), {}, { cattle: ['cow', 'dog'] }); assert.equal(ev.length, 1); assert.equal(ev[0].label, 'animal');
assert.equal(L.labelOf('sheep'), 'livestock'); assert.equal(L.labelOf('horse'), 'livestock');
// 9. non-farm classes ignored
assert.equal(run(path(4, 'car', [[0.1, 0.5], [0.5, 0.6], [0.5, 0.6]])).length, 0);
// 10. a track that first appears inside the boundary after start (animal walked in from the frame edge) is an entry
ev = run([[], [], [], [], [], [], [], [], [], [], [], ...path(5, 'cow', [[0.6, 0.6], [0.6, 0.6], [0.6, 0.6]], 12000)]);
assert.equal(ev.length, 1, 'arrival inside');
console.log('farmlogic OK');
