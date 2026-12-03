"""Modules 'locked_state' (replaces after-hours) and 'equipment_watch' (Farm monitor): lock the scene, alert on moved / missing / new."""
import cv2

from .base import Module, Event, put_label
from .lockwatch import LockWatch
from .lockanon import LockAnon

STRICT = {"high": 0.2, "medium": 0.35, "low": 0.6}
EQUIP = ["truck", "car", "bus", "motorbike", "motorcycle", "bicycle"]


ANON_THR = {"high": 0.8, "medium": 0.65, "low": 0.5}


class LockedStateModule(Module):
    """Arms (auto_lock, or POST /api/locked/lock from the dashboard): snapshot + lock every object in frame (class + position).
    Every interval_seconds compare with the baseline; alert if a locked object moved or went missing, or a new object appeared.
    Unnamed regions the detector missed are locked as Obj 1, Obj 2, … (anon=true, Locked state only)."""
    name = "locked_state"
    alert_new = True
    default_classes = None
    use_anon_default = True

    def __init__(self, cfg, ctx):
        super().__init__(cfg, ctx)
        self.auto_lock = cfg.get("auto_lock", True)
        self.classes = cfg.get("classes", self.default_classes)
        strict = cfg.get("strictness", "medium")
        self.engine = LockWatch(interval_s=float(cfg.get("interval_seconds", 10)), tol=STRICT.get(strict, 0.35),
                                alert_new=self.alert_new, classes=set(self.classes) if self.classes else None)
        self.use_anon = bool(cfg.get("anon", self.use_anon_default))
        self.anon = LockAnon(thr=float(cfg.get("anon_threshold", ANON_THR.get(strict, 0.65))), move_tol=STRICT.get(strict, 0.35))
        self._anon_scale = (1.0, 1.0)
        self.flagged, self.manual_off, self.last_ts, self.started = set(), False, None, False

    def lock(self, ts):
        self.engine.arm(ts)
        self.anon.disarm()
        self.flagged.clear()
        self.manual_off = False

    def _gray(self, f):
        img = getattr(f, "image", None)
        if img is None:
            return None
        h, w = img.shape[:2]
        sc = min(1.0, 640.0 / max(w, 1))
        if sc < 1:
            img = cv2.resize(img, (max(1, int(w * sc)), max(1, int(h * sc))))
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        gh, gw = gray.shape[:2]
        return gray, (w / gw, h / gh)

    def _coco_gray(self, f, gray):
        gh, gw = gray.shape[:2]
        fw, fh = f.size
        sx, sy = gw / max(fw, 1), gh / max(fh, 1)
        return [[d.box[0] * sx, d.box[1] * sy, d.box[2] * sx, d.box[3] * sy] for d in f.detections]

    def process(self, f):
        if not self.active():
            return []
        if (not self.started or (self.last_ts is not None and f.ts - self.last_ts > 4)) and self.auto_lock and not self.manual_off:
            self.lock(f.ts)
        self.started, self.last_ts = True, f.ts
        r = self.engine.observe([(d.cls, d.box) for d in f.detections], f.ts)
        if not r:
            return []
        ev = []
        if r["type"] == "locked":
            names = [b["cls"] for b in r["baseline"]]
            if self.use_anon:
                g = self._gray(f)
                if g:
                    gray, self._anon_scale = g
                    names += [o["cls"] for o in self.anon.lock(gray, self._coco_gray(f, gray))]
            ev.append(Event(self.name, "locked", f"Locked {len(names)} object(s): " + (", ".join(names) or "none found"), "info"))
            return ev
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
        if self.use_anon and self.anon.objects:
            g = self._gray(f)
            if g:
                a = self.anon.check(g[0])
                for x in a["moved"]:
                    self.flagged.add(x["obj"]["id"])
                    self.count("moved")
                    ev.append(Event(self.name, "moved", f"{x['obj']['cls']} moved", "alert"))
                for x in a["missing"]:
                    self.flagged.add(x["obj"]["id"])
                    self.count("missing")
                    ev.append(Event(self.name, "missing", f"{x['obj']['cls']} missing", "alert"))
        return ev

    def draw(self, img):
        if self.engine.state != "armed":
            return
        def paint(b, box):
            x, y, w, h = [int(v) for v in box]
            bad = b["id"] in self.flagged
            col = (0, 0, 255) if bad else (255, 200, 0)
            cv2.rectangle(img, (x, y), (x + w, y + h), col, 4 if bad else 2)
            put_label(img, f"{'!' if bad else 'LOCK'} {b['cls']}", (x, max(25, y - 8)), col, 0.6)
        for b in self.engine.base:
            paint(b, b["box"])
        sx, sy = self._anon_scale
        for b in self.anon.objects:
            x, y, w, h = b["box"]
            paint(b, [x * sx, y * sy, w * sx, h * sy])

    def summary(self):
        return {**self.counts, "state": self.engine.state, "locked_objects": len(self.engine.base) + len(self.anon.objects), "unnamed": len(self.anon.objects)}


class EquipmentWatchModule(LockedStateModule):
    """Farm monitor: lock tractors / vehicles / equipment, alert if one is moved or missing (new things are ignored)."""
    name = "equipment_watch"
    alert_new = False
    default_classes = EQUIP
    use_anon_default = False
