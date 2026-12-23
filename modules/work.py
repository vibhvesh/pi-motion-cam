"""Feature 3, Person & work: people in a zone, repeated work with its type and rate, sitting, sleeping, idle time.
Rules: posture.py (body position), personstate.py (activity and timers), workcycle.py (repetition)."""
import cv2
import numpy as np

from .base import AMBER, BLUE, GREEN, RED, Module, crop, draw_box, draw_tag, in_poly
from .personstate import LABEL, N, PersonEngine
from .posture import classify

COLOR = {"working": GREEN, "walking": BLUE, "active": BLUE, "standing": BLUE, "sitting": AMBER}      # everything else is red
BONES = [(5, 6), (5, 7), (7, 9), (6, 8), (8, 10), (5, 11), (6, 12), (11, 12), (11, 13), (13, 15), (12, 14), (14, 16)]


def dur(s):
    s = round(s)
    return f"{s} s" if s < 60 else f"{s // 60} min {s % 60} s"


class WorkModule(Module):
    name = "work"

    def __init__(self, cfg, ctx):
        super().__init__(cfg, ctx)
        self.eng = PersonEngine(float(self.cfg.get("idle_seconds", 20)), float(self.cfg.get("sleep_seconds", 10)), self.cfg.get("sensitivity", "medium"))
        self.live, self.turn, self.size, self.fed, self.kp, self.now = [], 0, (1, 1), 0.0, {}, 0.0

    def wants(self, cls, conf):
        return min(conf, 0.35) if cls == "person" else None

    def on_frame(self, gray, ts):
        if ts - self.fed < 0.06:
            return
        self.fed = ts
        kx, ky = gray.shape[1] / self.size[0], gray.shape[0] / self.size[1]
        for s in list(self.eng.all.values()):
            if ts - s.last < 2.5 and s.region:
                x, y, w, h = s.region
                x0, y0 = int(max(0, x * kx)), int(max(0, y * ky))
                p = gray[y0:max(y0 + 2, int((y + h) * ky)), x0:max(x0 + 2, int((x + w) * kx))]
                if p.size:
                    self.eng.feed(s.id, ts, cv2.resize(p, (N, N), interpolation=cv2.INTER_AREA).astype(np.float32))

    def process(self, f):
        self.now, self.size = f.ts, f.size
        if not self.active():
            return []
        (W, H), zones = f.size, self.zones()

        def inside(t):
            x, y = t.foot(W, H)
            return any(in_poly((x, min(y, 0.999)), z["points"]) or in_poly((x, y - t.box[3] / H * 0.35), z["points"]) for z in zones)
        ppl = sorted((t for t in f.tracks if t.cls == "person" and t.hits > 1 and t.box[3] > H * 0.08 and inside(t)), key=lambda t: -t.box[2] * t.box[3])
        # body points for at most 3 people per round; with more people they take turns
        pick = ppl if len(ppl) <= 3 else [ppl[(self.turn + i) % len(ppl)] for i in range(3)]
        self.turn += 3
        kps = {t.id: self.ctx.nets.pose(f.image, t.box) for t in pick}
        self.kp = {i: v for i, v in {**self.kp, **{i: (f.ts, k) for i, k in kps.items()}}.items() if f.ts - v[0] < 1.5}
        events, self.live = self.eng.step(f.ts, [{"id": t.id, "box": t.box, "kp": kps.get(t.id), "posture": classify(kps[t.id], t.box, H) if t.id in kps else "unknown"} for t in ppl])
        return [self._event(f.image, *e) for e in events]

    def _event(self, img, kind, s, work):
        who, idle, sleep = f"Person {s.no}", self.cfg.get("alert_idle", True), self.cfg.get("alert_sleep", True)
        msg, sev = {
            "work_started": lambda: (f"{who} started repeated work: {work['type']}, about {work['rate']:.0f} per minute", "info"),
            "work_stopped": lambda: (f"{who} stopped working after {dur(work['good'] - work['since'])}: {work['type']}, about {work['actions']:.0f} repeats", "info"),
            "sitting_idle": lambda: (f"{who} is sitting idle for {dur(s.idle_now)}", "alert" if idle else "info"),
            "standing_idle": lambda: (f"{who} is standing idle for {dur(s.idle_now)}", "warning" if idle else "info"),
            "lying_down": lambda: (f"{who} is lying down", "warning" if sleep else "info"),
            "sleeping": lambda: (f"{who} is sleeping (lying still for {dur(s.idle_now)})", "alert" if sleep else "info")}[kind]()
        return self.event(kind, msg, sev, track_id=s.id, crop=crop(img, s.box),
                          data={"person": s.no, "state": s.state, "work": work["type"] if work else None, "rate": round(work["rate"]) if work else None})

    def finish(self, ts):
        return []

    def draw(self, img):
        self.draw_zones(img, [f"{len(self.live)} {'person' if len(self.live) == 1 else 'people'}"] * 99)
        for s in self.live:
            if self.now - s.last > 2.5:
                continue
            if s.id in self.kp:
                k = self.kp[s.id][1]
                for a, b in BONES:
                    if k[a][2] > 0.3 and k[b][2] > 0.3:
                        cv2.line(img, tuple(int(v) for v in k[a][:2]), tuple(int(v) for v in k[b][:2]), (250, 139, 167), max(1, img.shape[1] // 500))
            idle = f" {dur(s.idle_now)}" if s.idle_now > 3 and s.state != "working" else ""
            draw_box(img, s.box, COLOR.get(s.state, RED), f"{s.no}: {LABEL[s.state]}{idle}", 1.3)
            if s.state == "working":
                draw_tag(img, f"{s.work['type']}, about {s.work['rate']:.0f} per minute", s.box[0], s.box[1] + s.box[3], GREEN)

    def summary(self):
        return {**self.counts, "people": [{"no": s.no, "state": LABEL[s.state], "work": s.work["type"] if s.work else None, "rate": round(s.work["rate"]) if s.work else None,
                                           "still_s": round(s.idle_now), "worked_s": round(s.work_s), "idle_s": round(s.idle_s)} for s in self.live]}
