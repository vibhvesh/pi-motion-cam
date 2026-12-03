"""Module 'vehicle_log': count vehicles crossing a line, one way (A or B) or both ways, logging the direction (mirror of the web module)."""
import cv2

from .base import Module, Event, side_of_line, denorm, put_label, VEHICLES


def dir_name(line, sgn):
    """Screen direction of a crossing INTO side `sgn` of the line a->b; the normal towards the + side is (-dy, dx)."""
    dx, dy = line[1][0] - line[0][0], line[1][1] - line[0][1]
    nx, ny = -dy * sgn, dx * sgn
    return ("-> right" if nx > 0 else "<- left") if abs(nx) > abs(ny) else ("v down" if ny > 0 else "^ up")


class VehicleLogModule(Module):
    name = "vehicle_log"

    def __init__(self, cfg, ctx):
        super().__init__(cfg, ctx)
        self.line = cfg.get("line")
        self.direction = cfg.get("direction", "both")          # both | a | b
        self.classes = set(cfg.get("classes", sorted(VEHICLES - {"bicycle"})))
        self.a = self.b = 0

    def process(self, f):
        if not self.active():
            return []
        ev, w, h = [], *f.size
        for t in f.tracks.values():
            if t.cls not in self.classes:
                continue
            if not self.line:
                if not t.flags.get("veh_seen"):
                    t.flags["veh_seen"] = True
                    self.count("seen")
                    ev.append(Event(self.name, "seen", f"Vehicle: {t.cls} #{t.id}", "info", t.id))
                continue
            p1, p2 = denorm(self.line, w, h)
            s, prev = side_of_line(t.foot, p1, p2), t.flags.get("veh_side")
            if s:
                t.flags["veh_side"] = s
            if not (prev and s and s != prev):
                continue
            key = "a" if s > 0 else "b"                         # A = crossing into the + side, B = into the - side
            if self.direction != "both" and self.direction != key:
                continue
            if key == "a":
                self.a += 1
            else:
                self.b += 1
            self.count("cross_" + key)
            ev.append(Event(self.name, "cross_" + key, f"{t.cls} #{t.id} crossed {key.upper()} ({dir_name(self.line, 1 if s > 0 else -1)}) | A {self.a} | B {self.b} | total {self.a + self.b}", "info", t.id))
        return ev

    def draw(self, img):
        if not self.line:
            return
        h, w = img.shape[:2]
        p1, p2 = [tuple(map(int, p)) for p in denorm(self.line, w, h)]
        cv2.line(img, p1, p2, (255, 200, 0), 3)
        put_label(img, f"Vehicles A {self.a}  B {self.b}", (20, 140), (255, 200, 0), 1.0)

    def summary(self):
        return {"crossed_a": self.a, "crossed_b": self.b, "total": self.a + self.b, **{k: v for k, v in self.counts.items() if k == "seen"}}

    def reset_day(self):
        super().reset_day()
        self.a = self.b = 0
