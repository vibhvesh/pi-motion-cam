"""Pipeline: picture source -> detector -> tracker -> the features that are switched on -> event log + live picture."""
import logging
import time
from types import SimpleNamespace

import numpy as np

from . import load_modules
from .base import Frame, draw_tag
from .events import DailySummary, EventBus
from .live import LiveLink
from .nets import Nets, night_enhance
from .tracker import Tracker

log = logging.getLogger("motioncam")


class Pipeline:
    def __init__(self, cfg, base):
        self.base, self.modules, self.nets, self.tracker, self.last_det, self.started = base, [], None, Tracker(), -1e9, time.time()
        self.configure(cfg)

    def configure(self, cfg):
        """First start and every config reload. Features whose settings did not change keep running untouched."""
        old = getattr(self, "cfg", {}).get("detector")
        self.cfg, d = cfg, cfg.get("detector") or {}
        if self.nets is None or d != old:
            self.nets = Nets(d.get("model", "auto"), d.get("threads", 0))
        self.live = LiveLink(cfg.get("web") or {}, self.base)
        self.ctx = SimpleNamespace(base=self.base, nets=self.nets, live_dir=self.live.dir)
        self.modules = load_modules(cfg.get("modules") or {}, self.ctx, self.modules)
        for m in self.modules:
            m.ctx = self.ctx
        self.bus = EventBus(cfg.get("events") or {}, self.base, cfg.get("modules") or {})
        self.summary = DailySummary(cfg.get("summary") or {}, self.base, self.bus)
        self.every, self.conf, self.night = float(d.get("interval_seconds", 0.3)), float(d.get("confidence", 0.4)), d.get("night") or {}
        if not self.modules:
            log.warning("No feature is switched on. Set enabled: true for farm, theft, work or plates in config.yaml.")

    def status(self, ts, source):
        return {"ts": ts, "started": self.started, "modules": [m.name for m in self.modules], "counts": {m.name: m.summary() for m in self.modules},
                "detector": {"tiny": "YOLOX-Tiny", "nano": "YOLOX-Nano"}.get(self.nets.detector), "detect_ms": self.nets.speed(), "progress": getattr(source, "progress", None)}

    def annotate(self, img):
        for m in self.modules:
            m.draw(img)
        draw_tag(img, time.strftime("%Y-%m-%d %H:%M:%S"), 8, img.shape[0] - 4, (40, 40, 40), 0.8)
        return img

    def tick(self, gray, ts, picture, source=None):
        """gray: small grey picture of now · picture(): the full picture of now (only fetched when needed)"""
        for m in self.modules:
            m.on_frame(gray, ts)
        self.summary.tick(self.modules)
        if ts - self.last_det < self.every:
            if self.live.due(ts):
                self.live.publish(self.annotate(np.ascontiguousarray(picture())), ts, self.status(ts, source))
            return []
        self.last_det, events = ts, []
        for c in self.live.commands():
            for m in self.modules:
                if m.name == c.get("module"):
                    m.command(c)
        img = np.ascontiguousarray(picture())
        if self.modules:
            dark = float(gray.mean()) < self.night.get("dark_brightness", 50)
            conf = float(self.night.get("confidence", 0.3)) if dark else self.conf
            seen = self.nets.detect(night_enhance(img) if dark and self.night.get("enhance", True) else img, min(conf, 0.3))
            wants = {(m.name, d.cls): m.wants(d.cls, conf) for m in self.modules for d in seen}
            ok = lambda m, d: wants[m.name, d.cls] is not None and d.score >= wants[m.name, d.cls]
            dets, tracks = self.tracker.update([d for d in seen if any(ok(m, d) for m in self.modules)], ts, img.shape[1])
            for m in self.modules:
                try:
                    mine = [d for d in dets if ok(m, d)]
                    ids = {d.id for d in mine}
                    events += m.process(Frame(ts, img, mine, [t for t in tracks if t.id in ids]))
                except Exception:
                    log.exception("Feature %s failed on a picture", m.name)
        if events or self.live.due(ts):
            shown = self.annotate(img.copy())
            self.bus.emit(events, shown)
            if self.live.due(ts):
                self.live.publish(shown, ts, self.status(ts, source))
        return events

    def finish(self, ts, source=None):
        """End of a file / stream, or the program stops: features report what is still open."""
        for m in self.modules:
            self.bus.emit(m.finish(ts), None)
