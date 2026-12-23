"""Feature 4, Car plates: every passing vehicle gets a marked photo. The plate is found and read; when that fails the photo is still
saved, marked "PLATE NOT DETECTED" or "UNREADABLE PLATE". Text rules: platetext.py"""
import re

import cv2

from .base import AMBER, BLUE, GREEN, RED, Module, crop, draw_box, draw_tag
from .platetext import Vote, belongs

VEHICLES, TRIES = ("car", "truck", "bus", "motorcycle"), 12


class Car:
    def __init__(self, t, now, indian_only):
        self.id, self.first, self.tries, self.next, self.vote = t.id, now, 0, 0.0, Vote(indian_only=indian_only)
        self.best, self.area, self.crop, self.crop_q, self.seen, self.done, self.done_area, self.text = None, 0.0, None, 0.0, False, None, 0.0, None


class PlatesModule(Module):
    name = "plates"

    def __init__(self, cfg, ctx):
        super().__init__(cfg, ctx)
        self.cars, self.recent, self.now = {}, {}, 0.0
        self.min_w = float(self.cfg.get("min_vehicle_percent", 10)) / 100
        self.watch = {re.sub(r"[^A-Z0-9]", "", str(p).upper()) for p in self.cfg.get("watchlist") or []} - {""}
        self.total = {"vehicles": 0, "read": 0, "photo_only": 0}

    def wants(self, cls, conf):
        return conf if cls in VEHICLES else None

    def process(self, f):
        self.now, now, (W, H), out = f.ts, f.ts, f.size, []
        self.boxes = [(t.id, t.box) for t in f.tracks if t.cls in VEHICLES]
        if not self.active():
            return []
        for t in f.tracks:
            if t.cls not in VEHICLES or t.box[2] < W * self.min_w:
                continue
            c = self.cars.get(t.id) or self.cars.setdefault(t.id, Car(t, now, bool(self.cfg.get("indian_only"))))
            c.cls, c.last, c.box, c.hits, b = t.cls, now, t.box, t.hits, t.box
            edges = (b[0] < 4) + (b[1] < 4) + (b[0] + b[2] > W - 4) + (b[1] + b[3] > H - 4)
            q = b[2] * b[3] * (1 - 0.3 * edges)
            if c.best is None or c.best["plate"] is None and q > c.area * 1.1:      # biggest complete view so far
                c.area, c.best = q, {"pic": f.image.copy(), "box": b, "plate": None, "q": 0}
        area = lambda c: c.box[2] * c.box[3]
        todo = [c for c in self.cars.values() if c.last == now and now >= c.next and (not c.done or c.done != "plate_read" and area(c) > 1.25 * c.done_area)]
        for c in sorted(todo, key=lambda c: (c.tries, -area(c)))[:2]:
            out += self._look(c, f)
        for c in list(self.cars.values()):
            gone = now - c.last
            if not c.done and (gone > 1.5 or c.tries >= TRIES and now - c.first > 6):
                out += self._close(c)
            if gone > 5:
                del self.cars[c.id]
        return out

    def _look(self, c, f):
        c.tries, c.next, (x, y, w, h) = c.tries + 1, f.ts + 0.25, c.box
        found = self.ctx.nets.plates(f.image, (x - w * 0.04, y - h * 0.04, w * 1.08, h * 1.1))
        found = [r for r in found if belongs(r[1], c.box, [b for i, b in self.boxes if i != c.id])]
        if not found:
            return []
        score, p = found[0]
        q = score * p[2]
        c.seen = c.seen or score >= 0.45
        if q > c.best["q"]:
            c.best = {"pic": f.image.copy(), "box": c.box, "plate": p, "q": q}
        if p[2] < 28:                                                    # under about 28 pixels wide no letter can be read
            return []
        text, conf = self.ctx.nets.ocr(f.image, (p[0] - p[2] * 0.02, p[1] - p[3] * 0.04, p[2] * 1.04, p[3] * 1.08))
        cut = crop(f.image, p, 0.08)
        if q * conf > c.crop_q:
            c.crop_q, c.crop = q * conf, cut
        r = c.vote.add(text, conf)
        if r and q * conf > r.get("q", 0):                                 # the photo of a read must show that very plate
            r.update(q=q * conf, crop=cut, view={"pic": f.image.copy(), "box": c.box, "plate": p, "q": q})
        win = c.vote.winner()
        c.text = win["plate"] if win else c.text
        return self._close(c) if win and win["sure"] else []

    def _close(self, c):
        if c.done == "plate_read" or c.best is None or c.hits < 2:
            return []
        w = c.vote.winner()
        ok = bool(w and (w["sure"] or w["conf"] >= 0.85 and len(w["plate"]) >= 6))
        if c.done and not ok:
            return []
        again, c.done = bool(c.done), "plate_read" if ok else "plate_unreadable" if c.seen else "plate_missing"
        c.done_area, c.text, name = c.box[2] * c.box[3], w["plate"] if ok else None, c.cls.capitalize()
        if ok:
            c.best, c.crop = w.get("view", c.best), w.get("crop", c.crop)
            if self.now - self.recent.get(w["plate"], -99) < 60:         # same car, new track number
                return []
            self.recent[w["plate"]] = self.now
        self.total["vehicles"] += not again
        self.total["read"] += ok
        self.total["photo_only"] += -1 if ok and again else not ok
        if ok:
            hit = w["plate"] in self.watch
            return [self.event("plate_read", f"{'WATCHLIST: ' if hit else ''}{name} {w['plate']}{'' if w['sure'] else ' (please check)'}", "alert" if hit else "info",
                               track_id=c.id, photo=self._photo(c, w["plate"], True), crop=c.crop, data={"plate": w["plate"], "conf": round(w["conf"] * 100), "vehicle": c.cls})]
        text = "UNREADABLE PLATE" if c.seen else "PLATE NOT DETECTED"
        return [self.event(c.done, f"{name}: {text.lower()}. Photo saved.", "warning", track_id=c.id, photo=self._photo(c, text, False), crop=c.crop, data={"plate": None, "vehicle": c.cls})]

    def _photo(self, c, text, ok):
        """The marked picture of this vehicle, with the plate enlarged in the corner."""
        b, col = c.best, GREEN if ok else RED
        img = b["pic"].copy()
        draw_box(img, b["box"], col, None, 1.8)
        if b["plate"]:
            draw_box(img, b["plate"], AMBER, None, 1.2, dash=not ok)
        draw_tag(img, text, b["box"][0], b["box"][1], col, 1.5)
        if c.crop is not None:
            H, W = img.shape[:2]
            w = int(W * 0.28)
            h = min(H // 2, max(1, int(w * c.crop.shape[0] / c.crop.shape[1])))
            img[H - h - 6:H - 6, 6:6 + w] = cv2.resize(c.crop, (w, h))
            cv2.rectangle(img, (6, H - h - 6), (6 + w, H - 6), col, 3)
        return img

    def finish(self, ts):
        out = [e for c in list(self.cars.values()) for e in self._close(c)]
        self.cars = {}
        return out

    def draw(self, img):
        for c in self.cars.values():
            if self.now - c.last > 1.2:
                continue
            bad = c.done and c.done != "plate_read"
            label = c.text or (("UNREADABLE PLATE" if c.seen else "PLATE NOT DETECTED") if bad else f"{c.cls}: looking for plate")
            draw_box(img, c.box, RED if bad else GREEN if c.text else BLUE, label, 1.3)

    def summary(self):
        return dict(self.total)
