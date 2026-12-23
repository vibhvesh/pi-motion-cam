"""Feature 2, Theft watch: lock every item in the picture, keep a screenshot of each, alert when one moves, disappears or a new one
appears. Finding and comparing: itemlock.py. The dashboard shows the screenshots (live_dir/items/) and sends lock / unlock."""
import shutil
from pathlib import Path

import cv2

from .base import AMBER, GREEN, RED, Module, crop, draw_box, draw_tag, iou
from .farmlogic import ANIMALS, CATTLE
from .itemlock import ItemLock
from .tracker import same

ALIVE = {"person", *CATTLE, *ANIMALS}
SENS = {"high": dict(thr=0.78, move_tol=0.2), "medium": dict(thr=0.65, move_tol=0.35), "low": dict(thr=0.5, move_tol=0.6)}
NAME = 0.55        # less sure than this about what it is: lock it as "Unknown 1" instead of guessing a name


class TheftModule(Module):
    name = "theft"

    def __init__(self, cfg, ctx):
        super().__init__(cfg, ctx)
        live = getattr(ctx, "live_dir", None)
        self.dir = Path(live) / "items" if live else None
        self.every = max(2.0, float(self.cfg.get("interval_seconds", 10)))
        self.clear("learning" if self.cfg.get("auto_lock", True) else "off")

    def clear(self, phase):
        self.phase, self.lock, self.looks, self.next, self.news, self.scale = phase, None, [], 0.0, [], 1.0
        if self.dir:
            shutil.rmtree(self.dir, ignore_errors=True)

    def command(self, cmd):
        self.clear({"lock": "learning", "unlock": "off"}.get(cmd.get("action"), self.phase))

    def _gray(self, img):
        w = min(640, img.shape[1])
        self.scale = w / img.shape[1]
        return cv2.cvtColor(cv2.resize(img, (w, round(img.shape[0] * self.scale)), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)

    def _g(self, b):
        return [v * self.scale for v in b]

    def _s(self, b):
        return [v / self.scale for v in b]

    def _named(self, img):
        """Named items: seen in at least 2 of 3 looks, plus a closer look at four overlapping parts of the picture for small ones."""
        (H, W), named = img.shape[:2], []

        def add(d, need):
            if d.cls in ALIVE or d.box[2] * d.box[3] > 0.5 * W * H:
                return
            if need and sum(any(same(o.cls, d.cls) and iou(o.box, d.box) > 0.5 for o in look) for look in self.looks) < 2:
                return
            if not any(iou(o.box, d.box) > 0.45 for o in named):
                named.append(d)
        for d in sorted((d for look in self.looks for d in look), key=lambda d: -d.score):
            add(d, True)
        for x, y in ((0, 0), (0.4, 0), (0, 0.4), (0.4, 0.4)):
            t = (x * W, y * H, 0.6 * W, 0.6 * H)
            for d in self.ctx.nets.detect(img, 0.5, t):
                b = d.box
                cut = (b[0] < t[0] + 4 and x > 0 or b[1] < t[1] + 4 and y > 0 or b[0] + b[2] > t[0] + t[2] - 4 and x == 0 or b[1] + b[3] > t[1] + t[3] - 4 and y == 0)
                if not cut:
                    add(d, False)
        return named

    def _learn(self, f):
        self.looks.append(f.detections)
        if len(self.looks) < 3:
            return []
        named, g = self._named(f.image), self._gray(f.image)
        W, H = f.size
        self.lock = ItemLock(**SENS.get(self.cfg.get("sensitivity"), SENS["medium"]), cap=40 if self.cfg.get("small_items", True) else 0)
        manual = [(b.get("name"), self._g([b["box"][0] * W, b["box"][1] * H, b["box"][2] * W, b["box"][3] * H])) for b in self.cfg.get("boxes") or []]
        living = [self._g(d.box) for look in self.looks for d in look if d.cls in ALIVE]
        items = self.lock.lock(g, [(d.cls if d.score >= NAME else None, self._g(d.box)) for d in named], living, manual)
        if self.dir:
            self.dir.mkdir(parents=True, exist_ok=True)
        for i in items:
            i.shot = crop(f.image, self._s(i.box))
            if self.dir:
                s = min(1.0, 240 / max(i.shot.shape[:2]))
                cv2.imwrite(str(self.dir / f"{i.id}.jpg"), cv2.resize(i.shot, None, fx=s, fy=s, interpolation=cv2.INTER_AREA))
        self.phase, self.next = "locked", f.ts + self.every
        text = f"Locked {len(items)} item{'s' if len(items) != 1 else ''}: " + ", ".join(i.label for i in items) if items else 'Nothing found to lock. Use "Box an item" to add things by hand.'
        return [self.event("locked", text, data={"items": [i.label for i in items]})]

    def process(self, f):
        if not self.active() or self.phase == "off":
            return []
        if self.phase == "learning":
            return self._learn(f)
        if f.ts < self.next:
            return []
        g = self._gray(f.image)
        r = self.lock.check(g, [self._g(d.box) for d in f.detections if d.cls in ALIVE],
                            [(d.cls, self._g(d.box)) for d in f.detections if d.cls not in ALIVE and d.score > 0.45])
        self.next, out = f.ts + (1.2 if r["recheck"] else self.every), []
        if r["shifted"]:
            out.append(self.event("scene", f"{r['shifted']} of {r['judged']} items look different at once. The camera was moved, the light changed a lot, or items were taken. Check, then lock again.", "alert"))
        for i in r["moved"]:
            out.append(self.event("moved", f"{i.label} moved", "alert", crop=i.shot, data={"item": i.label}))
        for i in r["missing"]:
            out.append(self.event("missing", f"{i.label} is missing", "alert", crop=i.shot, data={"item": i.label}))
        for label, b in r["added"]:
            self.news.append((label, self._s(b)))
            out.append(self.event("added", f"New item in the picture: {label}", "alert", crop=crop(f.image, self._s(b)), data={"item": label}))
        return out

    def draw(self, img):
        if self.phase == "learning":
            draw_tag(img, "Finding every item...", 8, 0, AMBER)
        for i in self.lock.items if self.lock else []:
            bad = i.state in ("moved", "missing")
            draw_box(img, self._s(i.box), RED if bad else GREEN if i.kind == "named" else AMBER, i.label + (f" {i.state.upper()}" if bad else ""), 1.6 if bad else 1, i.state in ("moved", "covered"))
            if i.state == "moved" and i.to:
                draw_box(img, self._s(i.to), RED, i.label + " is here", 1.6)
        for label, b in self.news:
            draw_box(img, b, RED, "NEW: " + label, 1.6)

    def summary(self):
        items = self.lock.items if self.lock else []
        return {"phase": self.phase, "locked": len(items), **{k: self.counts.get(k, 0) for k in ("moved", "missing", "added")},
                "items": [{"id": i.id, "label": i.label, "state": i.state} for i in items]}
