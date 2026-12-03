// Unit tests for docs/js/lockwatch.js. Run: node tests/test_lockwatch.js
const assert = require('assert'), L = require('../docs/js/lockwatch.js');
const d = (cls, x, y, w = 100, h = 80) => ({ cls, score: .9, box: [x, y, w, h] });
function sim(scene, opt = {}) {   // scene(t_ms) -> dets ; returns all results (learn 2.5 s then 25 s)
  const e = L.create(opt); e.arm(0); const out = [];
  for (let t = 0; t <= 45000; t += 200) { const r = e.observe(scene(t), t); if (r) out.push({ t, ...r }); }
  return { out, e };
}
const jit = (t, i) => ((t / 200 + i * 7) % 3 - 1) * 4;   // +-4 px detector jitter
const base = t => [d('car', 100 + jit(t, 1), 100 + jit(t, 2)), d('bottle', 400 + jit(t, 3), 300 + jit(t, 4), 30, 60), d('chair', 600 + jit(t, 5), 200, 90, 120)];
// 1. nothing changes (with jitter and a flickering detection) -> locked baseline of 3, no alerts
let r = sim(t => base(t).filter((o, i) => !(i === 1 && t % 1000 === 0)));
assert.equal(r.out[0].type, 'locked'); assert.equal(r.out[0].baseline.length, 3);
assert.equal(r.out.filter(x => x.type === 'check' && (x.moved.length || x.missing.length || x.added.length)).length, 0, JSON.stringify(r.out.slice(1)));
// 2. bottle moves by ~3 of its heights after 5 s... -> 'moved' once
r = sim(t => t < 5000 ? base(t) : base(t).map(o => o.cls === 'bottle' ? d('bottle', 460, 300, 30, 60) : o));
let chk = r.out.filter(x => x.type === 'check'); assert.equal(chk.flatMap(x => x.moved).length, 1, JSON.stringify(chk)); assert.equal(chk.flatMap(x => x.moved)[0].obj.cls, 'bottle');
assert.equal(chk.flatMap(x => x.missing).length, 0);
// 3. object disappears -> 'missing' once
r = sim(t => t < 5000 ? base(t) : base(t).filter(o => o.cls !== 'chair'));
chk = r.out.filter(x => x.type === 'check'); assert.equal(chk.flatMap(x => x.missing).length, 1); assert.equal(chk.flatMap(x => x.missing)[0].obj.cls, 'chair');
// 4. new object appears and stays -> 'added'; person walking in counts as new too
r = sim(t => t < 5000 ? base(t) : [...base(t), d('suitcase', 300, 400, 60, 50)]);
chk = r.out.filter(x => x.type === 'check'); assert.equal(chk.flatMap(x => x.added).length, 1); assert.equal(chk.flatMap(x => x.added)[0].cls, 'suitcase');
r = sim(t => t < 5000 ? base(t) : [...base(t), d('person', 300, 300, 80, 200)]); assert.equal(r.out.flatMap(x => x.added || []).length, 1);
// 5. alertNew=false (equipment watch) ignores new objects, still reports missing
r = sim(t => t < 5000 ? base(t) : [...base(t).filter(o => o.cls !== 'car'), d('suitcase', 300, 400, 60, 50)], { alertNew: false });
assert.equal(r.out.flatMap(x => x.added || []).length, 0); assert.equal(r.out.flatMap(x => x.missing || []).length, 1);
// 6. car <-> truck class flicker is NOT a change
r = sim(t => base(t).map(o => o.cls === 'car' ? d(t % 400 ? 'truck' : 'car', o.box[0], o.box[1]) : o));
assert.equal(r.out.filter(x => x.type === 'check' && (x.moved.length || x.missing.length || x.added.length)).length, 0);
// 7. a person who was in frame while locking is not locked (people are not articles)
r = sim(t => [...base(t), d('person', 50, 300, 80, 200)]); assert.equal(r.out[0].baseline.length, 3);
assert.equal(r.out.flatMap(x => x.added || []).length, 0, 'a person who was already there is not new');
r = sim(t => [...base(t), d('person', 50 + (t > 6000 ? 60 : 0), 300, 80, 200)]); assert.equal(r.out.flatMap(x => x.added || []).length, 0, 'the same person walking a little is not new');
r = sim(t => t < 6000 ? [...base(t), d('person', 50, 300, 80, 200)] : [...base(t), d('person', 50, 300, 80, 200), d('person', 800, 350, 80, 200)]); assert.equal(r.out.flatMap(x => x.added || []).length, 1, 'a second person IS new');
// 8. restoring a moved object clears the alert, so moving it again alerts again
r = sim(t => (t > 5000 && t < 15000) ? base(t).map(o => o.cls === 'bottle' ? d('bottle', 460, 300, 30, 60) : o) : (t >= 25000 ? base(t).map(o => o.cls === 'bottle' ? d('bottle', 460, 300, 30, 60) : o) : base(t)));
assert.equal(r.out.flatMap(x => x.moved || []).length, 2, 'moved twice');
// 9. re-arm / disarm
const e = L.create(); e.arm(0); assert.equal(e.state, 'learning'); e.disarm(); assert.equal(e.state, 'idle'); assert.equal(e.observe([], 1), null);
console.log('lockwatch OK');
