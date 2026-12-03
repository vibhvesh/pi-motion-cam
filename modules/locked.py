"""Modules 'locked_state' (replaces after-hours) and 'equipment_watch' (Farm monitor): lock the scene, alert on moved / missing / new."""
import cv2

from .base import Module, Event, put_label
from .lockwatch import LockWatch

STRICT = {"high": 0.2, "medium": 0.35, "low": 0.6}
EQUIP = ["truck", "car", "bus", "motorbike", "motorcycle", "bicycle"]


class LockedStateModule(Module):
    """Arms (auto_lock, or POST /api/locked/lock from the dashboard): snapshot + lock every object in frame (class + position).
    Every interval_seconds compare with the baseline; alert if a locked object moved or went missing, or a new object appeared."""
    name = "locked_state"
    alert_new = True
    default_classes = None

    def __init__(self, cfg, ctx):
        super().__init__(cfg, ctx)
        self.auto_lock = cfg.get("auto_lock", True)
        self.classes = cfg.get("classes", self.default_classes)
        self.engine = LockWatch(interval_s=float(cfg.get("interval_seconds", 10)), tol=STRICT.get(cfg.get("strictness", "medium"), 0.35),
                                alert_new=self.alert_new, classes=set(self.classes) if self.classes else None)
        self.flagged, self.manual_off, self.last_ts, self.started = set(), False, None, False

    def lock(self, ts):
        self.engine.arm(ts)
        self.flagged.clear()
        self.manual_off = False

    def process(self, f):
        if not self.active():
            return []
        if (not self.started or (self.last_ts is not None and f.ts - self.last_ts > 4)) and self.auto_lock and not self.manual_off:
            self.lock(f.ts)
        self.started, self.last_ts = True, f.ts
        r = self.engine.observe([(d.cls, d.box) for d in f.detections], f.ts)
        if not r:
            return []
        if r["type"] == "locked":
            return [Event(self.name, "locked", f"Locked {len(r['baseline'])} object(s): " + (", ".join(b["cls"] for b in r["baseline"]) or "none found"), "info")]
        ev = []
        for x in r["moved"]:
            self.flagged.add(x["obj"]["id"])
            self.count("moved")
            ev.append(Event(self.name, "moved", f"Locked object MOVED: {x['obj']['cls']} ({x['obj']['id']}) shifted ~{x['mult']:.1f}x its size", "alert"))
        for x in r["missing"]:
            self.flagged.add(x["obj"]["id"])
            self.count("missing")
            ev.append(Event(self.name, "missing", f"Locked object MISSING: {x['obj']['cls']} ({x['obj']['id']}) is gone", "alert"))
        for x in r["added"]:
            self.count("added")
            ev.append(Event(self.name, "added", f"NEW object appeared: {x['cls']}", "alert"))
        return ev

    def draw(self, img):
        if self.engine.state != "armed":
            return
        for b in self.engine.base:
            x, y, w, h = [int(v) for v in b["box"]]
            bad = b["id"] in self.flagged
            col = (0, 0, 255) if bad else (255, 200, 0)
            cv2.rectangle(img, (x, y), (x + w, y + h), col, 4 if bad else 2)
            put_label(img, f"{'!' if bad else 'LOCK'} {b['cls']}", (x, max(25, y - 8)), col, 0.6)

    def summary(self):
        return {**self.counts, "state": self.engine.state, "locked_objects": len(self.engine.base)}


class EquipmentWatchModule(LockedStateModule):
    """Farm monitor: lock tractors / vehicles / equipment, alert if one is moved or missing (new things are ignored)."""
    name = "equipment_watch"
    alert_new = False
    default_classes = EQUIP
