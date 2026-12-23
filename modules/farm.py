"""Feature 1, Farm: cattle, other animals and people entering a zone. Rules: farmlogic.py"""
from .base import AMBER, GREEN, RED, Module, crop, draw_box, draw_tag
from .farmlogic import KINDS, FarmEngine, kind_of, zero

COLOR = {"cattle": AMBER, "animal": (180, 126, 255), "human": GREEN}


def people_text(c):
    words = {"cattle": ("cattle", "cattle"), "animal": ("animal", "animals"), "human": ("person", "people")}
    return ", ".join(f"{c[k]} {words[k][c[k] > 1]}" for k in KINDS if c[k]) or "nobody"


class FarmModule(Module):
    name = "farm"

    def __init__(self, cfg, ctx):
        super().__init__(cfg, ctx)
        self.engine, self.inside, self.per, self.hits, self.seen, self.now = FarmEngine(), zero(), [], {}, [], 0.0
        self.banner = ("", 0.0)

    def wants(self, cls, conf):
        k = kind_of(cls)
        return None if k is None else conf if k == "human" else min(conf, 0.3)   # animals: still right most of the time at 0.3, and finds more

    def process(self, f):
        self.now, self.seen = f.ts, [t for t in f.tracks if kind_of(t.cls)]
        if not self.active():
            return []
        zones = self.zones()
        r = self.engine.step(f.ts, [{"id": t.id, "cls": t.cls, "first": t.first, "foot": t.foot(*f.size), "t": t} for t in self.seen], zones,
                             float(self.cfg.get("cooldown_seconds", 4)))
        self.inside, self.per, out = r["inside"], r["per_zone"], []
        if r["already"]:
            out.append(self.event("already_inside", "Already inside at the start: " + people_text(r["already"])))
        for e in r["entries"]:
            t, z, kind = e["track"], zones[e["zi"]], e["kind"]
            what = "Person" if kind == "human" else f"{kind.capitalize()} ({t['cls']})"
            self.hits[t["id"]], self.banner = f.ts, (f"{kind.upper()} ENTRY", f.ts + 3.5)
            out.append(self.event(f"{kind}_entry", f"{what} entered {'the picture' if z.get('full') else z.get('name', 'the zone')}. Inside now: {people_text(self.inside)}",
                                  "alert" if self.cfg.get(f"alert_{kind}", True) else "info", track_id=t["id"], crop=crop(f.image, t["t"].box),
                                  data={"cls": t["cls"], "zone": z.get("name")}))
        self.hits = {i: t for i, t in self.hits.items() if f.ts - t < 10}
        return out

    def draw(self, img):
        self.draw_zones(img, [f"{c['cattle']} cattle, {c['animal']} animals, {c['human']} people" for c in self.per or [zero()] * 99])
        for t in self.seen:
            hit = self.now - self.hits.get(t.id, -99) < 4
            draw_box(img, t.box, RED if hit else COLOR[kind_of(t.cls)], f"{t.cls} {t.score * 100:.0f}%", 1.6 if hit else 1)
        if self.now < self.banner[1]:
            draw_tag(img, self.banner[0], img.shape[1] * 0.38, 0, RED, 1.8)

    def summary(self):
        return {**{f"{k}_entries": self.counts.get(f"{k}_entry", 0) for k in KINDS}, "inside": self.inside}
