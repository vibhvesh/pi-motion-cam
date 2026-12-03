// Unit tests for docs/js/lockanon.js. Run: node tests/test_lockanon.js
const assert = require('assert'), A = require('../docs/js/lockanon.js');

function gray(W, H, bg = 200) { return { data: new Uint8Array(W * H).fill(bg), W, H }; }
function rect(g, x, y, w, h, v = 30) { for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) g.data[(y + j) * g.W + x + i] = v; }
function circle(g, cx, cy, r, v = 80) {
  for (let j = -r; j <= r; j++) for (let i = -r; i <= r; i++) if (i * i + j * j <= r * r) g.data[(cy + j) * g.W + cx + i] = v;
}
function scene(shiftPen = 0, coin = true, light = 0) {
  const g = gray(640, 360, 200 + light);
  rect(g, 120 + shiftPen, 140, 14, 110, 30 + light);          // pen-sized
  if (coin) circle(g, 480, 200, 18, 90 + light);              // coin-sized
  return g;
}

// 1. finds the pen and the coin, left-to-right = Obj 1 (pen), Obj 2 (coin); skips a huge box and tiny specks
let g = scene(), found = A.find(g.data, g.W, g.H, []);
assert.equal(found.length, 2, 'expected 2 objects, got ' + JSON.stringify(found));
assert.equal(found[0].cls, 'Obj 1'); assert.equal(found[1].cls, 'Obj 2');
assert.ok(found[0].box[2] < 40 && found[0].box[3] > 80, 'Obj 1 should be the tall pen ' + found[0].box);
assert.ok(Math.abs(found[1].box[0] + found[1].box[2] / 2 - 480) < 12, 'Obj 2 should be the coin ' + found[1].box);
// a speck (well under 0.1%) is ignored
const speck = gray(640, 360, 200); rect(speck, 20, 20, 3, 3, 0);
assert.equal(A.find(speck.data, speck.W, speck.H, []).length, 0, 'speck must be ignored');
// a box covering >40% of the frame is ignored
const huge = gray(640, 360, 200); rect(huge, 10, 10, 500, 300, 0);
assert.equal(A.find(huge.data, huge.W, huge.H, []).length, 0, 'huge region must be ignored');

// 2. a region that already has a COCO box is skipped
found = A.find(g.data, g.W, g.H, [[100, 120, 50, 150]]);      // covers the pen
assert.equal(found.length, 1, 'pen is already a COCO detection'); assert.equal(found[0].cls, 'Obj 1');
assert.ok(Math.abs(found[0].box[0] + found[0].box[2] / 2 - 480) < 12, 'the remaining one is the coin');

// 3. lock + no change (and a +25 brightness shift) -> nothing moved or missing
const e = A.create();
const base = scene(); e.lock(base.data, base.W, base.H, []);
assert.equal(e.objects.length, 2);
let r = e.check(base.data, base.W, base.H);
assert.equal(r.ok, 2); assert.equal(r.moved.length, 0); assert.equal(r.missing.length, 0);
const lit = scene(0, true, 25); r = e.check(lit.data, lit.W, lit.H);
assert.equal(r.ok, 2, 'a small brightness change must not alert: ' + JSON.stringify(r));
assert.equal(r.moved.length, 0); assert.equal(r.missing.length, 0);

// 4. the pen moves, the coin is removed -> Obj 1 moved, Obj 2 missing (once)
const changed = scene(200, false);
r = e.check(changed.data, changed.W, changed.H);
assert.equal(r.moved.length, 1, 'moved: ' + JSON.stringify(r));
assert.equal(r.moved[0].obj.cls, 'Obj 1');
assert.equal(r.missing.length, 1); assert.equal(r.missing[0].obj.cls, 'Obj 2');
r = e.check(changed.data, changed.W, changed.H);
assert.equal(r.moved.length, 0, 'do not spam'); assert.equal(r.missing.length, 0);

// 5. putting them back clears the flag, so a second move/removal alerts again
r = e.check(base.data, base.W, base.H);
assert.equal(r.ok, 2);
r = e.check(changed.data, changed.W, changed.H);
assert.equal(r.moved.length, 1); assert.equal(r.missing.length, 1);

// 6. overlapping fragments merge into one box (two close rectangles)
const ov = gray(640, 360, 200); rect(ov, 200, 100, 40, 80, 20); rect(ov, 230, 120, 40, 80, 20);
found = A.find(ov.data, ov.W, ov.H, []);
assert.equal(found.length, 1, 'overlapping regions must merge, got ' + JSON.stringify(found));

// 7. cap at 30
const many = gray(800, 600, 200);
for (let i = 0; i < 40; i++) rect(many, 20 + (i % 8) * 90, 20 + Math.floor(i / 8) * 90, 50, 50, 20);
assert.equal(A.find(many.data, many.W, many.H, []).length, 30);

console.log('lockanon OK');
