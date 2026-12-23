"""Body posture from 17 MoveNet points and the person's box (mirror of docs/js/logic/posture.js)."""
import math

OK = 0.3


def _pair(kp, a, b):
    """Midpoint of a left/right pair; one side is enough when the other is hidden (side view)."""
    p, q = kp[a], kp[b]
    if p[2] >= OK and q[2] >= OK:
        return (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
    return (p[0], p[1]) if p[2] >= OK else (q[0], q[1]) if q[2] >= OK else None


def joints(kp):
    if kp is None:
        return dict.fromkeys(("sh", "hip", "knee", "ankle"))
    return {"sh": _pair(kp, 5, 6), "hip": _pair(kp, 11, 12), "knee": _pair(kp, 13, 14), "ankle": _pair(kp, 15, 16)}


def classify(kp, box, H):
    """-> standing | bending | sitting | lying | unknown"""
    j, (_, by, bw, bh) = joints(kp), box
    sh, hip, knee, ankle, wide = j["sh"], j["hip"], j["knee"], j["ankle"], bw / bh
    if not sh or not hip:
        return "lying" if wide > 1.35 else "unknown"       # no reliable skeleton: only a clearly horizontal body can be named
    dx, dy = hip[0] - sh[0], hip[1] - sh[1]
    n = math.hypot(dx, dy) or 1
    torso = math.degrees(math.atan2(abs(dx), abs(dy)))
    low = ankle or knee
    leg = (low[1] - hip[1]) / n if low else None
    if torso > 50 or dy < 0:                               # upper body horizontal: lying, or bending over standing legs?
        if leg is not None and leg > 0.6:
            return "bending"
        return "lying" if wide > 0.9 or dy < 0 else "bending"
    if wide > 1.6 and torso > 30:
        return "lying"
    if torso > 32 and leg is not None and leg > 0.8:
        return "bending"
    if knee:                                               # standing: thigh about 0.8 torso lengths, ankles about 1.6
        return "sitting" if (knee[1] - hip[1]) / n < 0.5 or ankle and (ankle[1] - hip[1]) / n < 1.05 else "standing"
    # legs hidden (desk, counter): a short box that ends above the bottom edge of the picture is a seated person
    return "sitting" if by + bh < H * 0.96 and bh / bw < 1.5 else "unknown"
