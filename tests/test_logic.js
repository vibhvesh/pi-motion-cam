// Unit tests for the web app's decision logic. Run: node tests/test_logic.js
'use strict';
const assert = require('node:assert'), test = require('node:test'), L = '../docs/js/logic/';
const Farm = require(L + 'farmlogic.js'), Track = require(L + 'tracker.js'), Lock = require(L + 'itemlock.js'), Work = require(L + 'workcycle.js'), Post = require(L + 'posture.js'), Person = require(L + 'personstate.js'), Plate = require(L + 'platetext.js');

const zone = [{ name: 'Z', points: [[.5, 0], [1, 0], [1, 1], [.5, 1]] }];
function walk(xs, cls = 'cow', id = 1) { const f = Farm.create(), out = []; xs.forEach((x, i) => { const r = f.step({ now: i * 300, tracks: x === null ? [] : [{ id, cls, first: 0, foot: [x, .5] }], zones: zone }); out.push(...r.entries); if (r.already) out.already = r.already; }); return out; }
test('farm: one entry per crossing, by kind', () => {
  for (const [cls, kind] of [['cow', 'cattle'], ['sheep', 'cattle'], ['horse', 'cattle'], ['dog', 'animal'], ['elephant', 'animal'], ['person', 'human']]) { const e = walk([.2, .3, .4, .6, .7, .7, .8], cls); assert.equal(e.length, 1); assert.equal(e[0].kind, kind); }
  assert.equal(walk([.2, .3, .6, .6, .6], 'car').length, 0);
});
test('farm: jitter on the line counts once; leaving and coming back counts again', () => {
  assert.equal(walk([.4, .51, .52, .49, .51, .49, .52, .53]).length, 1);
  assert.equal(walk([.3, .6, .7, .7, .3, .2, .2, .2, .2, .2, .2, .2, .2, .2, .2, .2, .2, .2, .6, .7, .7]).length, 2);
});
test('farm: whoever is inside at the start is reported once, not as an entry', () => { const e = walk(Array(14).fill(.8)); assert.equal(e.length, 0); assert.equal(e.already.cattle, 1); });

const W = 320, H = 180;
function scene(items, light = 1, seed = 1) { const g = new Uint8Array(W * H); let s = seed; for (let i = 0; i < g.length; i++) { s = s * 16807 % 2147483647; g[i] = (170 + s % 7) * light; } for (const [x, y, w, h, v] of items) for (let j = y; j < y + h; j++) for (let i = x; i < x + w; i++) g[j * W + i] = (v + ((i - x) * 60 / w | 0)) * light; return g; }
const A = [40, 40, 22, 14, 20], B = [150, 100, 16, 24, 40], C = [250, 50, 14, 14, 10];
const run = (lock, g, n = 2) => { const all = { moved: [], missing: [], added: [] }; for (let i = 0; i < n; i++) { const r = lock.check(g); for (const k in all) all[k].push(...r[k]); } return all; };
test('theft: small unnamed items are locked as Unknown 1, 2, 3', () => { const l = Lock.create(); assert.deepEqual(l.lock(scene([A, B, C]), W, H).map(i => i.label), ['Unknown 1', 'Unknown 2', 'Unknown 3']); });
test('theft: named items keep their name, a drawn box becomes the next Unknown', () => {
  const l = Lock.create(); l.lock(scene([A, B]), W, H, [{ label: 'cup', box: A.slice(0, 4) }, { label: null, box: B.slice(0, 4) }]); assert.deepEqual(l.items.map(i => i.label), ['cup', 'Unknown 1']);
  assert.equal(l.add(scene([A, B]), [200, 20, 20, 20]).label, 'Unknown 2'); l.rename(l.items[2].id, 'Key box'); assert.equal(l.items[2].label, 'Key box');
});
test('theft: light changes are not an alert', () => { const l = Lock.create(); l.lock(scene([A, B, C]), W, H); for (const light of [.9, .75, 1.15]) { const r = run(l, scene([A, B, C], light, 5)); assert.equal(r.moved.length + r.missing.length + r.added.length, 0); } });
test('theft: moved, missing and new are each reported once, after a second look', () => {
  const l = Lock.create(); l.lock(scene([A, B, C]), W, H); const now = scene([[80, 60, 22, 14, 20], B, [200, 145, 44, 8, 0]]);
  const first = l.check(now); assert.equal(first.moved.length + first.missing.length, 0); assert.ok(first.recheck);
  const r = run(l, now, 3); assert.deepEqual([r.moved.length, r.missing.length, r.added.length], [1, 1, 1]); assert.equal(r.moved[0].item.label, 'Unknown 1');
});
test('theft: an item behind a person is not missing', () => { const l = Lock.create(); l.lock(scene([A, B]), W, H); for (let i = 0; i < 3; i++) { const r = l.check(scene([B]), { people: [[20, 10, 80, 150]] }); assert.equal(r.missing.length, 0); assert.equal(r.covered, 1); } });

test('work: period of a repeated movement', () => {
  for (const T of [.8, 1, 2, 3.5]) { const s = Array.from({ length: 120 }, (_, i) => Math.sin(2 * Math.PI * i / 10 / T) * 20); const p = Work.periodicity(s, .1); assert.ok(p, 'T=' + T); assert.ok(Math.abs(p.period - T) < .12, T + ' -> ' + p.period); }
  let s = 3; const rnd = Array.from({ length: 120 }, () => (s = s * 16807 % 2147483647) % 100); assert.equal(Work.periodicity(rnd, .1), null);
  assert.equal(Work.periodicity(Array.from({ length: 120 }, (_, i) => i), .1), null);
});
function pose(p) { const k = Array.from({ length: 17 }, () => ({ x: 0, y: 0, s: 0 })), set = (a, b, x, y) => { k[a] = { x, y, s: .9 }; k[b] = { x: x + 8, y, s: .9 }; }; k[0] = { x: p.sh[0], y: p.sh[1] - 25, s: .9 }; set(5, 6, ...p.sh); set(11, 12, ...p.hip); set(13, 14, ...p.knee); set(15, 16, ...p.ank); return k; }
const STAND = { sh: [100, 60], hip: [100, 130], knee: [100, 180], ank: [100, 230] }, SIT = { sh: [100, 60], hip: [100, 130], knee: [145, 135], ank: [145, 185] }, LIE = { sh: [60, 200], hip: [130, 205], knee: [180, 205], ank: [230, 205] };
test('work: standing, sitting and lying from the skeleton', () => {
  assert.equal(Post.classify(pose(STAND), [80, 25, 50, 215], 400).posture, 'standing'); assert.equal(Post.classify(pose(SIT), [80, 25, 85, 170], 400).posture, 'sitting'); assert.equal(Post.classify(pose(LIE), [30, 185, 215, 40], 400).posture, 'lying');
});
function live(posture, patch, secs, box = [80, 25, 60, 210]) { const e = Person.create({ idleSec: 20, sleepSec: 10 }), ev = []; let last; for (let t = 0; t <= secs * 1000; t += 100) { if (t % 400 === 0) { const r = e.step(t, [{ id: 1, box, kp: null, posture }]); ev.push(...r.events.map(x => x.type)); last = r.people[0]; } e.feed(1, t, patch(t / 1000)); } return { ev, state: last.state, p: last }; }
const flat = () => new Float32Array(256).fill(100), swing = t => Float32Array.from({ length: 256 }, (_, i) => 100 + ((i % 16) < 8 && i > 64 && i < 160 ? 60 * Math.sin(2 * Math.PI * t) * (i % 3) : 0));
test('work: idle, sleeping and repeated work', () => {
  let r = live('sitting', flat, 10); assert.equal(r.state, 'sitting'); assert.deepEqual(r.ev, []);
  r = live('sitting', flat, 30); assert.equal(r.state, 'sitting_idle'); assert.deepEqual(r.ev, ['sitting_idle']); assert.ok(r.p.idleNow > 20000);
  r = live('lying', flat, 25); assert.equal(r.state, 'sleeping'); assert.deepEqual(r.ev, ['lying_down', 'sleeping']);
  r = live('standing', swing, 25); assert.equal(r.state, 'working'); assert.deepEqual(r.ev, ['work_started']); assert.ok(Math.abs(r.p.work.rate - 60) < 4);
});

test('plates: Indian formats, look-alike letters, junk', () => {
  for (const [a, b] of [['GJ 06 AB 1234', 'GJ06AB1234'], ['6J06AB1234', 'GJ06AB1234'], ['MH12A81234', 'MH12AB1234'], ['DL3CAF1234', 'DL3CAF1234'], ['22BH1234AA', '22BH1234AA'], ['NB02X1234', 'WB02X1234']]) { const n = Plate.normalize(a); assert.ok(n, a); assert.equal(n.plate, b); assert.equal(n.indian, true); }
  assert.equal(Plate.normalize('AB'), null); assert.equal(Plate.normalize('TRUCK'), null); assert.equal(Plate.normalize('KX58OAA').indian, false);
});
test('plates: right vehicle', () => { const a = [100, 100, 200, 200], b = [150, 230, 200, 200]; assert.ok(Plate.belongs([225, 360, 50, 15], b, [a])); assert.ok(!Plate.belongs([225, 360, 50, 15], a, [b])); assert.ok(Plate.belongs([175, 235, 50, 15], a, [b])); assert.ok(!Plate.belongs([10, 10, 20, 8], a, [])); });
test('plates: voting', () => { const v = Plate.vote(); v.add('GJ06AB1234', .8); assert.equal(v.winner().sure, false); v.add('GJ06AB1284', .8); v.add('GJ06AB1234', .82); assert.equal(v.winner().plate, 'GJ06AB1234'); assert.equal(v.winner().sure, true); assert.equal(Plate.vote({ indianOnly: true }).add('KX58OAA', .99), null); });
test('tracker keeps one id for one moving object', () => { const t = Track.create ? Track.create() : new Track(), ids = new Set(); for (let i = 0; i < 12; i++) for (const o of t.update([{ cls: 'cow', score: .9, box: [i * 12, 50, 80, 60] }], i * 300, 640).seen) ids.add(o.id); assert.equal(ids.size, 1); });
