"""What is each person in the zone doing? (mirror of docs/js/logic/personstate.js; pure, times in seconds)

feed(id, now, patch)  often: a 16x16 grey patch of the person's region -> stillness + repetition
step(now, people)     every detection: [{id, box, kp, posture}] -> (events, people)
States: working, walking, active, standing, sitting, sitting_idle, standing_idle, lying, sleeping."""
import math
from collections import Counter

import numpy as np

from .posture import joints
from .workcycle import periodicity

HZ, SPAN, N = 10, 12.0, 16
LABEL = {"working": "Working", "walking": "Walking / moving", "active": "Active", "standing": "Standing", "sitting": "Sitting",
         "sitting_idle": "Sitting idle", "standing_idle": "Standing idle", "lying": "Lying down", "sleeping": "Sleeping"}
SENS = {"high": (0.4, 2.5, 0.025), "medium": (0.5, 3.5, 0.04), "low": (0.65, 6, 0.07)}      # strength, rms, movement
BEND, ARM, HAND = "Bending / lifting work", "Repeated tool / arm work", "Hand / bench work"


def spread(a):
    s = sorted(a)
    return s[int(0.9 * (len(s) - 1))] - s[int(0.1 * (len(s) - 1))] if len(s) >= 4 else 0.0


def work_type(poses, rows):
    """From how the body moved in the last seconds (body points), or from how much of the region moved (no body points)."""
    J = [(joints(kp), kp) for kp in poses]
    J = [(j, kp) for j, kp in J if j["sh"] and j["hip"]]
    if len(J) < 4:
        return BEND if rows > 0.7 else ARM if rows > 0.35 else HAND
    torso = sorted(math.dist(j["sh"], j["hip"]) for j, _ in J)[len(J) // 2] or 1
    lean = spread([math.degrees(math.atan2(abs(j["sh"][0] - j["hip"][0]), j["hip"][1] - j["sh"][1])) for j, _ in J])
    if lean > 22 or spread([j["sh"][1] for j, _ in J]) / torso > 0.45:
        return BEND
    arm = 0.0
    for i in (9, 10):
        w = [(kp[i][0] - j["sh"][0], kp[i][1] - j["sh"][1]) for j, kp in J if kp[i][2] > 0.3]
        if len(w) >= 4:
            arm = max(arm, math.hypot(spread([p[0] for p in w]), spread([p[1] for p in w])) / torso)
    return ARM if arm > 0.3 else HAND


class Person:
    def __init__(self, id_, no, now, box):
        self.id, self.no, self.first, self.last, self.box, self.region = id_, no, now, now, box, None
        self.buf, self.boxes, self.poses, self.votes, self.rates, self.told = [], [], [], [], [], set()
        self.state, self.posture, self.still, self.lying, self.moving, self.work = "active", "unknown", None, None, None, None
        self.work_s = self.idle_s = self.idle_now = self.last_a = 0.0
        self.move_t, self.walking = now, False

    def cx(self):
        return self.box[0] + self.box[2] / 2, self.box[1] + self.box[3] / 2

    def _reanchor(self, box, now):
        self.region, self.buf, self.move_t = list(box), [], now

    def follow(self, box, now):
        """The watched region is the union of recent boxes, so bending down does not shift it."""
        self.boxes = [b for b in self.boxes if now - b[0] <= 6] + [(now, box)]
        r = self.region
        if r is None:
            return self._reanchor(box, now)
        if abs(box[0] + box[2] / 2 - r[0] - r[2] / 2) > 0.45 * r[2] or abs(box[1] + box[3] / 2 - r[1] - r[3] / 2) > 0.45 * r[3]:
            self.boxes = [(now, box)]
            return self._reanchor(box, now)
        bs, m = [b for _, b in self.boxes], 0.12
        x0, y0, x1, y1 = min(b[0] for b in bs), min(b[1] for b in bs), max(b[0] + b[2] for b in bs), max(b[1] + b[3] for b in bs)
        grow = x0 < r[0] - m * r[2] or y0 < r[1] - m * r[3] or x1 > r[0] + r[2] * (1 + m) or y1 > r[1] + r[3] * (1 + m)
        if grow or (x1 - x0) * (y1 - y0) < 0.45 * r[2] * r[3]:
            self.region, self.buf = [x0, y0, x1 - x0, y1 - y0], []

    def movement(self, now):
        """Share of the region that changed within half a second, last 2 s. Works at any picture rate above about 3 per second."""
        b = [q for q in self.buf if now - q[0] < 2.1]
        if len(b) < 4 or b[-1][0] - b[0][0] < 0.8:
            return None
        t, v = np.array([q[0] for q in b]), []
        for i in range(1, len(b)):
            if t[i] - t[0] >= 0.45:
                j = int(np.abs(t[:i] - (t[i] - 0.5)).argmin())
                v.append(float((np.abs(b[i][1] - b[j][1]) > 9).mean()))
        return sum(v) / len(v) if v else None

    def resample(self):
        """Evenly spaced samples, blended between the two nearest pictures (the picture rate is rarely a multiple of HZ)."""
        t, v = np.array([q[0] for q in self.buf]), np.stack([q[1] for q in self.buf])
        want = np.arange(t[0], t[-1] + 1e-6, 1 / HZ)
        i = np.clip(np.searchsorted(t, want), 1, len(t) - 1)
        f = ((want - t[i - 1]) / np.maximum(t[i] - t[i - 1], 1e-6)).clip(0, 1)[:, None]
        return v[i - 1] * (1 - f) + v[i] * f


class PersonEngine:
    def __init__(self, idle=20.0, sleep=10.0, sensitivity="medium"):
        self.idle, self.sleep, self.q, self.all, self.count = idle, sleep, SENS.get(sensitivity, SENS["medium"]), {}, 0

    def feed(self, id_, now, patch):
        s = self.all.get(id_)
        if s is None:
            return
        if s.buf and now - s.buf[-1][0] > 1.5:
            s.buf = []
        s.buf.append((now, (patch - patch.mean()).ravel()))          # brightness changes are not movement
        while now - s.buf[0][0] > SPAN:
            s.buf.pop(0)

    def _person(self, p, now, ids):
        s = self.all.get(p["id"])
        if s is None:
            x, y = p["box"][0] + p["box"][2] / 2, p["box"][1] + p["box"][3] / 2
            # the tracker lost this person for a moment and gave a new number: keep the timers
            for o in self.all.values():
                if o.id not in ids and now - o.last < 12 and abs(o.cx()[0] - x) < 0.5 * max(o.box[2], p["box"][2]) and abs(o.cx()[1] - y) < 0.5 * max(o.box[3], p["box"][3]):
                    s = self.all.pop(o.id)
                    s.id = p["id"]
                    break
            else:
                self.count += 1
                s = Person(p["id"], self.count, now, p["box"])
            self.all[p["id"]] = s
        return s

    def _activity(self, s, now, ev):
        strength, rms, mov = self.q
        s.last_a, mv = now, s.movement(now)
        if mv is not None:
            if mv >= mov:
                s.moving = now if s.moving is None else s.moving
                if now - s.moving >= 0.9:
                    s.still = None                                   # one twitch does not reset the idle time
            else:
                s.moving, s.still = None, now if s.still is None else s.still
        if s.walking:
            s.still = None
        r = None
        if not s.walking and s.still is None and len(s.buf) > 12 and s.buf[-1][0] - s.buf[0][0] > 4.5:
            ser = s.resample()
            r = periodicity(ser, 1 / HZ, min_strength=strength)
            if r and (r["rms"] < rms or r["cycles"] < 3):
                r = None
            if r:
                r["rows"] = float(((ser.std(0).reshape(N, N) > 8).sum(1) >= 2).mean())
        s.rates = s.rates[-3:] + [r["rate"] if r else 0]
        hit = [v for v in s.rates if v]
        if r and (s.work or len(hit) >= 3 and max(hit) <= 1.35 * min(hit)):
            kind = work_type([k for _, k in s.poses], r["rows"])
            if not s.work:
                s.work = {"since": now, "good": now, "rate": r["rate"], "type": kind, "types": Counter(), "actions": 0.0}
                ev.append(("work_started", s, s.work))
            w = s.work
            w["rate"], w["good"] = w["rate"] * 0.6 + r["rate"] * 0.4, now
            w["types"][kind] += 1
            w["type"] = w["types"].most_common(1)[0][0]
        if s.work and now - s.work["good"] > (3 if s.still is not None or s.walking else 7):
            ev.append(("work_stopped", s, s.work))
            s.work = None

    def step(self, now, people):
        ev, ids, out = [], {p["id"] for p in people}, []
        for p in people:
            s = self._person(p, now, ids)
            dt, s.last, s.box = min(3.0, now - s.last), now, p["box"]
            s.follow(p["box"], now)
            if p.get("kp") is not None:
                s.poses = [q for q in s.poses if now - q[0] <= 10] + [(now, p["kp"])]
            s.votes = [v for v in s.votes if now - v[0] <= 3] + [(now, p.get("posture") or "unknown")]
            n = Counter(v for _, v in s.votes if v != "unknown")
            s.posture = n.most_common(1)[0][0] if n else "unknown"
            s.lying = (now if s.lying is None else s.lying) if s.posture == "lying" else None
            was = next((b for t, b in s.boxes if now - t < 2.6), p["box"])       # walking: the whole person travelled
            trav = math.hypot(p["box"][0] + p["box"][2] / 2 - was[0] - was[2] / 2, (p["box"][1] + p["box"][3] / 2 - was[1] - was[3] / 2) * 0.6) / max(1, p["box"][2])
            s.walking = trav > 0.6 and s.posture != "lying" or now - s.move_t < 1.2 and now - s.first > 1.5 and s.still is None
            if now - s.last_a >= 0.9:
                self._activity(s, now, ev)
            if s.work:
                s.work_s += dt
                s.work["actions"] += s.work["rate"] / 60 * dt
            still = now - s.still if s.still is not None else 0.0
            idle, s.idle_now, lie = still >= self.idle, still, now - s.lying if s.lying is not None else 0.0
            if still > 3:
                s.idle_s += dt
            s.state = (("sleeping" if min(lie, still) >= self.sleep else "lying") if lie > 1.5 else "working" if s.work else "walking" if s.walking
                       else ("sitting_idle" if idle else "sitting") if s.posture == "sitting" else "standing_idle" if idle else "standing" if still > 1.5 else "active")
            # one event per episode; an episode ends when the person moves / gets up
            if s.still is None:
                s.told -= {"sitting_idle", "standing_idle"}
            if not lie and s.posture != "unknown":
                s.told -= {"lying_down", "sleeping"}
            for kind, on in (("lying_down", lie > 2.5), ("sleeping", s.state == "sleeping"), ("sitting_idle", s.state == "sitting_idle"), ("standing_idle", s.state == "standing_idle")):
                if on and kind not in s.told:
                    s.told.add(kind)
                    ev.append((kind, s, s.work))
            out.append(s)
        for i, s in list(self.all.items()):
            if now - s.last > 12:
                if s.work:
                    ev.append(("work_stopped", s, s.work))
                del self.all[i]
        return ev, out
