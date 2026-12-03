"""Module 'farm_boundary': cattle / livestock ENTRY alert + human entry log inside a boundary polygon (bottom-centre of the box)."""
import cv2
import numpy as np

from .base import Module, Event, denorm, put_label
from .farmlogic import FarmEngine, LIVESTOCK, kind_of, label_of


class FarmBoundaryModule(Module):
    name = "farm_boundary"

    def __init__(self, cfg, ctx):
        super().__init__(cfg, ctx)
        self.zones = cfg.get("zones", []) or []
        self.cattle = list(cfg.get("cattle_classes", LIVESTOCK))
        self.kinds = {"cattle": cfg.get("cattle_entry", True), "human": cfg.get("human_entry", True)}
        self.cooldown = float(cfg.get("cooldown_seconds", 30))
        self.engine = FarmEngine()
        self.inside, self.per_zone, self.hit = {"cattle": 0, "human": 0}, [], {}

    def process(self, f):
        if not self.active() or not self.zones:
            return []
        w, h = f.size
        tracks = [(t.id, t.cls, t.first_seen, (t.foot[0] / w, t.foot[1] / h)) for t in f.tracks.values() if kind_of(t.cls, self.cattle)]
        entries, self.inside, self.per_zone = self.engine.step(f.ts, tracks, self.zones, self.cattle, self.cooldown, self.kinds)
        ev = []
        for e in entries:
            zn, now = self.zones[e["zi"]].get("name", "Boundary"), f"now inside: {self.inside['cattle']} cattle, {self.inside['human']} people"
            self.hit[e["id"]] = f.ts
            if e["kind"] == "cattle":
                self.count("cattle_entry")
                ev.append(Event(self.name, "cattle_entry", f"{e['label'].capitalize()} entry: {e['cls']} #{e['id']} entered \"{zn}\" ({now})", "alert", e["id"]))
            else:
                self.count("human_entry")
                ev.append(Event(self.name, "human_entry", f"Human entry: person #{e['id']} entered \"{zn}\" ({now})", "warning", e["id"]))
        return ev

    def draw(self, img):
        h, w = img.shape[:2]
        for i, z in enumerate(self.zones):
            pts = np.array(denorm(z["points"], w, h), np.int32)
            cv2.polylines(img, [pts], True, (0, 176, 255), 3)
            pz = self.per_zone[i] if i < len(self.per_zone) else {"cattle": 0, "human": 0}
            put_label(img, f"{z.get('name', 'Boundary')} cattle {pz['cattle']} people {pz['human']}", tuple(pts[0]), (0, 176, 255), 0.7)
        put_label(img, f"Boundary: {self.inside['cattle']} cattle inside, {self.inside['human']} people inside", (20, img.shape[0] - 60), (255, 255, 255), 0.7)

    def summary(self):
        return {**self.counts, "cattle_inside": self.inside["cattle"], "people_inside": self.inside["human"]}
