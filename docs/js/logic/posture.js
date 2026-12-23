/* Pi Motion Cam web — body posture from 17 MoveNet keypoints and the person's box (pure logic, unit-tested in Node).
 * classify(kp, box, H) -> { posture: 'standing' | 'bending' | 'sitting' | 'lying' | 'unknown', torso: degrees from vertical | null } */
'use strict';
const SPosture = (() => {
  const OK = 0.3, seen = (...k) => k.every(p => p && p.s >= OK), mid = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
  // midpoint of a left/right pair; one side is enough when the other is hidden (side view)
  const pair = (kp, l, r) => seen(kp[l], kp[r]) ? mid(kp[l], kp[r]) : seen(kp[l]) ? kp[l] : seen(kp[r]) ? kp[r] : null;
  function joints(kp) { return kp ? { sh: pair(kp, 5, 6), hip: pair(kp, 11, 12), knee: pair(kp, 13, 14), ankle: pair(kp, 15, 16) } : {}; }
  function classify(kp, [bx, by, bw, bh], H) {
    const { sh, hip, knee, ankle } = joints(kp), wide = bw / bh;
    if (!sh || !hip) return { posture: wide > 1.35 ? 'lying' : 'unknown', torso: null };   // no reliable skeleton: only a clearly horizontal body can be named
    const dx = hip.x - sh.x, dy = hip.y - sh.y, len = Math.hypot(dx, dy) || 1, torso = Math.atan2(Math.abs(dx), Math.abs(dy)) * 180 / Math.PI, r = v => v / len;
    const low = ankle || knee;   // lowest visible leg joint
    if (torso > 50 || dy < 0) {   // upper body horizontal: lying, or bending over standing legs?
      if (low && r(low.y - hip.y) > 0.6) return { posture: 'bending', torso };
      return { posture: wide > 0.9 || dy < 0 ? 'lying' : 'bending', torso };
    }
    if (wide > 1.6 && torso > 30) return { posture: 'lying', torso };
    if (torso > 32 && low && r(low.y - hip.y) > 0.8) return { posture: 'bending', torso };
    if (knee) {
      const thigh = r(knee.y - hip.y), shin = ankle ? r(ankle.y - hip.y) : null;   // standing: thigh ~0.8 torso lengths, ankles ~1.6
      if (thigh < 0.5 || (shin !== null && shin < 1.05)) return { posture: 'sitting', torso };
      return { posture: 'standing', torso };
    }
    // legs hidden (desk, counter): a short box that ends above the bottom edge of the picture is a seated person
    if (by + bh < H * 0.96 && bh / bw < 1.5) return { posture: 'sitting', torso };
    return { posture: 'unknown', torso };
  }
  const api = { classify, joints };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  return api;
})();
