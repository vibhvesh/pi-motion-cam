"""Farm boundary entry logic (pure; mirror of docs/js/farmlogic.js). Decides outside -> inside transitions of a foot-point with
confirmation frames, edge-jitter hysteresis, id-switch hand-over and a per-zone cooldown. Animals already inside at start are not entries."""
import math

LIVESTOCK = ["cow", "sheep", "horse"]


def kind_of(cls, cattle):
    return "human" if cls == "person" else "cattle" if cls in cattle else None


def label_of(cls):
    return "human" if cls == "person" else "livestock" if cls in LIVESTOCK else "animal"


def in_poly(p, poly):
    c = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > p[1]) != (yj > p[1]) and p[0] < (xj - xi) * (p[1] - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


class FarmEngine:
    def __init__(self, confirm_in=2, confirm_out=3, new_arrival_s=1.5, gap_s=3.0, inherit_s=8.0, inherit_dist=0.15):
        self.k = dict(confirm_in=confirm_in, confirm_out=confirm_out, new_arrival_s=new_arrival_s, gap_s=gap_s, inherit_s=inherit_s, inherit_dist=inherit_dist)
        self.reset()
        self.t0 = None

    def reset(self):
        self.t0, self.last_tick = None, 0.0
        self.states, self.last_in, self.recent = {}, [], []

    def step(self, now, tracks, zones, cattle=LIVESTOCK, cooldown_s=30.0, kinds=None):
        """tracks: [(id, cls, first_seen, (nx, ny))] normalised foot-points. Returns (entries, inside{cattle,human}, per_zone)."""
        kinds = kinds or {"cattle": True, "human": True}
        k = self.k
        if self.t0 is None or now - self.last_tick > k["gap_s"]:
            self.reset()
            self.t0 = now
        self.last_tick = now
        entries, ids = [], {"cattle": set(), "human": set()}
        per_zone = [{"cattle": 0, "human": 0} for _ in zones]
        for tid, cls, first, foot in tracks:
            kind = kind_of(cls, cattle)
            if not kind:
                continue
            for zi, z in enumerate(zones):
                key, ins = (tid, zi), in_poly(foot, z["points"])
                s = self.states.get(key)
                if s is None:
                    arrived = ins and first - self.t0 > k["new_arrival_s"]
                    if arrived and any(l["zi"] == zi and l["kind"] == kind and now - l["t"] < k["inherit_s"] and math.dist(l["p"], foot) < k["inherit_dist"] for l in self.last_in):
                        arrived = False
                    s = self.states[key] = {"st": "in" if ins and not arrived else "out", "n": 0}
                if s["st"] == "out":
                    if ins:
                        s["n"] += 1
                        if s["n"] >= k["confirm_in"]:
                            s["st"], s["n"] = "in", 0
                            dup = any(r["zi"] == zi and r["kind"] == kind and now - r["t"] < cooldown_s and math.dist(r["p"], foot) < k["inherit_dist"] for r in self.recent)
                            if not dup and kinds.get(kind):
                                self.recent.append({"zi": zi, "kind": kind, "p": foot, "t": now})
                                entries.append({"id": tid, "cls": cls, "zi": zi, "kind": kind, "label": label_of(cls)})
                    else:
                        s["n"] = 0
                elif not ins:
                    s["n"] += 1
                    if s["n"] >= k["confirm_out"]:
                        s["st"], s["n"] = "out", 0
                else:
                    s["n"] = 0
                if s["st"] == "in":
                    ids[kind].add(tid)
                    per_zone[zi][kind] += 1
                    l = next((x for x in self.last_in if x["key"] == key), None)
                    if l:
                        l["p"], l["t"] = foot, now
                    else:
                        self.last_in.append({"key": key, "zi": zi, "kind": kind, "p": foot, "t": now})
        if len(self.states) > 400:
            for key in list(self.states)[:200]:
                del self.states[key]
        self.last_in = [l for l in self.last_in if now - l["t"] <= k["inherit_s"]]
        self.recent = [r for r in self.recent if now - r["t"] <= max(cooldown_s, 1.0)]
        return entries, {"cattle": len(ids["cattle"]), "human": len(ids["human"])}, per_zone
