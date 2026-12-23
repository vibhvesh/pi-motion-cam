"""Farm boundary entry logic (mirror of docs/js/logic/farmlogic.js). Pure, times in seconds.

An entry is a tracked animal or person whose feet go from outside a zone to inside. It needs confirm_in looks inside, and going out
needs confirm_out looks outside, so jitter on the line counts once. A new track number at the same place inherits "already inside".
Whoever is inside at the start did not enter: that is returned once as `already`."""
import math

from .base import in_poly

CATTLE = ("cow", "sheep", "horse")     # buffalo and goats are reported as cow / sheep by the detector
ANIMALS = ("dog", "cat", "bird", "bear", "elephant", "zebra", "giraffe")
KINDS = ("cattle", "animal", "human")


def kind_of(cls):
    return "human" if cls == "person" else "cattle" if cls in CATTLE else "animal" if cls in ANIMALS else None


def zero():
    return {k: 0 for k in KINDS}


class FarmEngine:
    def __init__(self, confirm_in=2, confirm_out=3, arrival=2.5, gap=5.0, inherit=6.0, inherit_dist=0.1):
        self.k = dict(confirm_in=confirm_in, confirm_out=confirm_out, arrival=arrival, gap=gap, inherit=inherit, dist=inherit_dist)
        self.reset()

    def reset(self):
        self.t0, self.tick, self.told, self.states, self.last_in, self.recent = None, 0.0, False, {}, {}, []

    def step(self, now, tracks, zones, cooldown=4.0):
        """tracks: [{id, cls, first, foot: (x, y)}] normalized -> {entries: [{track, zi, kind}], already, inside, per_zone}"""
        k = self.k
        if self.t0 is None or now - self.tick > k["gap"]:
            self.reset()
            self.t0 = now
        self.tick = now
        entries, ids, per = [], {q: set() for q in KINDS}, [zero() for _ in zones]
        for t in tracks:
            kind = kind_of(t["cls"])
            if not kind:
                continue
            for zi, z in enumerate(zones):
                key, ins = (t["id"], zi), in_poly(t["foot"], z["points"])
                near = lambda p: math.dist(p, t["foot"]) < k["dist"]
                s = self.states.get(key)
                if s is None:
                    arrived = ins and t["first"] - self.t0 > k["arrival"]
                    if arrived and any(q == zi and kd == kind and now - tt < k["inherit"] and near(p) for (_, q), (kd, p, tt) in self.last_in.items()):
                        arrived = False          # same animal, new number
                    s = self.states[key] = {"in": bool(ins and not arrived), "n": 0}
                if not s["in"]:
                    s["n"] = s["n"] + 1 if ins else 0
                    if s["n"] >= k["confirm_in"]:
                        s.update({"in": True, "n": 0})
                        if not any(q == zi and kd == kind and now - tt < cooldown and near(p) for q, kd, p, tt in self.recent):
                            self.recent.append((zi, kind, t["foot"], now))
                            entries.append({"track": t, "zi": zi, "kind": kind})
                else:
                    s["n"] = 0 if ins else s["n"] + 1
                    if s["n"] >= k["confirm_out"]:
                        s.update({"in": False, "n": 0})
                if s["in"]:
                    ids[kind].add(t["id"])
                    per[zi][kind] += 1
                    self.last_in[key] = (kind, t["foot"], now)
        for key in list(self.states)[:-400]:
            del self.states[key]
        self.last_in = {q: v for q, v in self.last_in.items() if now - v[2] <= k["inherit"]}
        self.recent = [r for r in self.recent if now - r[3] <= max(cooldown, 1)]
        inside, already = {q: len(v) for q, v in ids.items()}, None
        if not self.told and now - self.t0 >= k["arrival"]:
            self.told = True
            if sum(inside.values()) > len(entries):
                already = inside
        return {"entries": entries, "already": already, "inside": inside, "per_zone": per}
