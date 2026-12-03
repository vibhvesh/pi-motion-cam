"""Locked-state watcher (pure logic, mirror of docs/js/lockwatch.js).

arm()      -> LEARN for learn_s seconds: detections of the watched classes are clustered over many frames; objects present in most
              frames become the locked BASELINE (class + position + size). One-frame flickers are ignored.
observe()  -> collects detections; every interval_s seconds it COMPARES the window with the baseline and reports
              moved / missing / added (added only when alert_new).
A detection matches a locked object when its class is in the same group (car/truck/bus are one group) and its centre is within
tol x the object's size. Each finding is reported once until the object is back in place (or the state is re-armed)."""
import math

GROUPS = [{"car", "truck", "bus"}, {"cow", "sheep", "horse", "dog", "cat"}, {"chair", "sofa", "couch", "bench"}, {"laptop", "tvmonitor", "tv", "cell phone"},
          {"motorbike", "motorcycle"}]


def same(a, b):
    return a == b or any(a in g and b in g for g in GROUPS)


def _ctr(b):
    return (b[0] + b[2] / 2.0, b[1] + b[3] / 2.0)


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _size(b):
    return max(b[2], b[3], 1)


class LockWatch:
    def __init__(self, learn_s=2.5, interval_s=10.0, min_seen=0.4, tol=0.35, move_max=3.0, alert_new=True, classes=None, lock_people=False, min_ticks=2):
        self.learn_s, self.interval_s, self.min_seen, self.tol, self.move_max = learn_s, interval_s, min_seen, tol, move_max
        self.alert_new, self.classes, self.lock_people, self.min_ticks = alert_new, classes, lock_people, min_ticks
        self.state, self.base, self._all, self._samples, self._win, self._done, self._t0, self._last = "idle", [], [], [], [], set(), 0.0, 0.0

    def _watched(self, d):
        cls = d[0]
        return self.lock_people if cls == "person" else (self.classes is None or cls in self.classes)

    def arm(self, now):
        self.state, self._t0, self._samples, self.base, self._all, self._win, self._done = "learning", now, [], [], [], [], set()

    def disarm(self):
        self.state, self.base, self._all, self._win, self._samples, self._done = "idle", [], [], [], [], set()

    def _cluster(self, ticks, min_frac, flt):
        cl = []
        for dets in ticks:
            used = set()
            for d in dets:
                if not flt(d):
                    continue
                best, bd = None, 1e18
                for i, c in enumerate(cl):
                    if i in used or not same(c["cls"], d[0]):
                        continue
                    dd = _dist(_ctr(c["box"]), _ctr(d[1]))
                    if dd < self.tol * _size(c["box"]) and dd < bd:
                        best, bd = i, dd
                if best is None:
                    cl.append({"cls": d[0], "sum": list(d[1]), "n": 1, "box": list(d[1]), "votes": {d[0]: 1}})
                    used.add(len(cl) - 1)
                else:
                    c = cl[best]
                    c["n"] += 1
                    used.add(best)
                    c["sum"] = [s + v for s, v in zip(c["sum"], d[1])]
                    c["box"] = [s / c["n"] for s in c["sum"]]
                    c["votes"][d[0]] = c["votes"].get(d[0], 0) + 1
        out = []
        for c in cl:
            if c["n"] / max(1, len(ticks)) >= min_frac and c["n"] >= 2:
                out.append({"cls": max(c["votes"], key=c["votes"].get), "box": c["box"], "n": c["n"]})
        return out

    def _finalize(self, now):
        self._all = [{"id": f"L{i + 1}", "cls": c["cls"], "box": c["box"]} for i, c in enumerate(self._cluster(self._samples, self.min_seen, self._watched))]
        if not self.lock_people:   # people already there when locking: never moved/missing, and not "new" while near where they were
            self._all += [{"id": f"P{i + 1}", "cls": "person", "box": c["box"], "soft": True} for i, c in enumerate(self._cluster(self._samples, self.min_seen, lambda d: d[0] == "person"))]
        self.base = [b for b in self._all if not b.get("soft")]
        self.state, self._last, self._win, self._samples = "armed", now, [], []
        return {"type": "locked", "baseline": self.base}

    def _check(self, now):
        ticks, self._win, self._last = self._win, [], now
        if len(ticks) < self.min_ticks:
            return None
        res = {"type": "check", "moved": [], "missing": [], "added": [], "ok": 0, "ticks": len(ticks)}
        half = ticks[len(ticks) // 2:]
        keep = lambda d: d[0] != "person" or self.lock_people or self.alert_new
        flat = [d for t in half for d in t if keep(d)]
        matched, found = set(), []
        for b in self.base:
            hit = next((i for i, d in enumerate(flat) if same(b["cls"], d[0]) and _dist(_ctr(d[1]), _ctr(b["box"])) <= self.tol * _size(b["box"])), None)
            if hit is not None:
                matched.add(hit)
                found.append(b["id"])
                res["ok"] += 1
                self._done.discard("m" + b["id"])
                self._done.discard("x" + b["id"])
        latest = [c for c in self._cluster(half, 0.4, keep)
                  if not any(i in matched and _dist(_ctr(d[1]), _ctr(c["box"])) < self.tol * _size(c["box"]) and same(d[0], c["cls"]) for i, d in enumerate(flat))]
        taken = set()
        for b in self.base:
            if b["id"] in found:
                continue
            best, bd = None, 1e18
            for i, c in enumerate(latest):
                if i in taken or not same(b["cls"], c["cls"]):
                    continue
                dd = _dist(_ctr(c["box"]), _ctr(b["box"]))
                if dd < self.move_max * _size(b["box"]) and dd < bd:
                    best, bd = i, dd
            if best is not None:
                taken.add(best)
                if "m" + b["id"] not in self._done:
                    self._done.add("m" + b["id"])
                    res["moved"].append({"obj": b, "to": latest[best]["box"], "dist": bd, "mult": bd / _size(b["box"])})
            elif "x" + b["id"] not in self._done:
                self._done.add("x" + b["id"])
                res["missing"].append({"obj": b})
        if self.alert_new:
            for i, c in enumerate(latest):
                if i in taken or any(same(b["cls"], c["cls"]) and _dist(_ctr(b["box"]), _ctr(c["box"])) <= (self.move_max if b.get("soft") else self.tol) * _size(b["box"]) for b in self._all):
                    continue
                ctr, sz = _ctr(c["box"]), _size(c["box"])
                key = f"n{c['cls']}{round(ctr[0] / sz)},{round(ctr[1] / sz)}"
                if key not in self._done:
                    self._done.add(key)
                    res["added"].append({"cls": c["cls"], "box": c["box"]})
        return res

    def observe(self, dets, now):
        """dets: [(cls, (x, y, w, h))]. Returns None, a 'locked' dict (baseline made) or a 'check' dict."""
        if self.state == "learning":
            self._samples.append(dets)
            return self._finalize(now) if (now - self._t0 >= self.learn_s and len(self._samples) >= 3) else None
        if self.state != "armed":
            return None
        self._win.append(dets)
        return self._check(now) if now - self._last >= self.interval_s else None
