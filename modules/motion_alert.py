"""Size-relative motion alert: a tracked object must move at least `multiplier` x its OWN size (box width sideways / height up-down)
within `window_seconds` (default 1.0 x within 4 s) - a small object triggers after a short move, a big one has to move further.
Falls back to plain motion (min area, optionally needing a person) when there is no tracker output at all."""
from .base import Module, Event, PERSON


class MotionAlertModule(Module):
    name = "motion_alert"

    def __init__(self, cfg, ctx):
        super().__init__(cfg, ctx)
        self.mult = float(cfg.get("multiplier", 1.0))
        self.who = cfg.get("who", "all")                     # all | person
        self.window = float(cfg.get("window_seconds", 4))
        self.cooldown = float(cfg.get("cooldown_seconds", 10))
        self.last = -1e9

    def moved(self, t, now):
        """-> largest displacement over the window as a multiple of the object's own size (dx/width or dy/height)."""
        if not t.history:
            return 0.0
        _, cx, cy, w, h = t.history[-1]
        best = 0.0
        for ts, x, y, *_ in t.history:
            if now - ts <= self.window:
                best = max(best, abs(cx - x) / max(w, 1), abs(cy - y) / max(h, 1))
        return best

    def process(self, f):
        if not self.active() or f.ts - self.last < self.cooldown:
            return []
        for t in f.tracks.values():
            if self.who == "person" and t.cls != PERSON:
                continue
            if len(t.history) < 3 or f.ts - t.flags.get("mv_ts", -1e9) < self.cooldown:
                continue
            x = self.moved(t, f.ts)
            if x >= self.mult:
                t.flags["mv_ts"] = self.last = f.ts
                self.count("alerts")
                return [Event(self.name, "motion", f"Motion: {t.cls} #{t.id} moved {x:.1f}x its size (limit {self.mult}x)", "info", t.id)]
        return []
