"""Module 'work_activity' (Farm monitor): work is being done = people present + repetitive motion. Estimates the repeated-action rate
from motion energy around the people and from each person's box going up/down/sideways, and reports e.g.
'work in progress: ~24 repeated actions/min, 2 people'."""
from collections import deque

import numpy as np

from .base import Module, Event, PERSON, point_in_poly, denorm
from .workcycle import periodicity, resample

HZ, SPAN = 10, 12.0
MIN_AMP = 0.08
THR = {"high": 0.28, "medium": 0.4, "low": 0.55}


class WorkActivityModule(Module):
    name = "work_activity"

    def __init__(self, cfg, ctx):
        super().__init__(cfg, ctx)
        self.zones = cfg.get("zones", []) or []
        self.thr = THR.get(cfg.get("sensitivity", "medium"), 0.4)
        self.summary_s = float(cfg.get("summary_seconds", 60))
        self.energy = deque()                                  # (ts, fraction of changed pixels around the people)
        self.working, self.rate, self.people, self.total, self.work_s = False, 0.0, 0, 0.0, 0.0
        self.recent, self.recent_s = [], []
        self.since = self.last_good = self.last_a = self.last_sum = None

    def _people(self, f):
        w, h = f.size
        return [t for t in f.tracks.values() if t.cls == PERSON and (not self.zones or any(point_in_poly(t.foot, denorm(z["points"], w, h)) for z in self.zones))]

    def _energy(self, f, ppl):
        if f.motion_mask is None or not ppl:
            return
        lw, lh = f.lores_size
        w, h = f.size
        sx, sy = lw / float(w), lh / float(h)
        x0 = min(t.box[0] - t.box[2] * .15 for t in ppl) * sx
        y0 = min(t.box[1] - t.box[3] * .15 for t in ppl) * sy
        x1 = max(t.box[0] + t.box[2] * 1.15 for t in ppl) * sx
        y1 = max(t.box[1] + t.box[3] * 1.15 for t in ppl) * sy
        roi = f.motion_mask[max(0, int(y0)):min(lh, int(y1) + 1), max(0, int(x0)):min(lw, int(x1) + 1)]
        if roi.size:
            if self.energy and f.ts - self.energy[-1][0] > 2:
                self.energy.clear()
            self.energy.append((f.ts, float(np.count_nonzero(roi)) / roi.size))
            while self.energy and f.ts - self.energy[0][0] > SPAN:
                self.energy.popleft()

    def _analyse(self, f, ppl):
        cands = []
        if len(self.energy) > 15 and self.energy[-1][0] - self.energy[0][0] > 5:
            r = periodicity(resample(list(self.energy), 1 / HZ), 1 / HZ, min_strength=self.thr)
            if r:
                cands.append({**r, "src": "region"})
        for t in ppl:
            h = [p for p in t.history if f.ts - p[0] < SPAN]
            if len(h) < 10 or h[-1][0] - h[0][0] < 5:
                continue
            ref = h[-1][4] or 1.0
            for fn in (lambda p: p[2] / p[4], lambda p: p[4] / ref, lambda p: p[1] / p[4], lambda p: p[3] / ref):
                r = periodicity(resample([(p[0], fn(p)) for p in h], 1 / HZ), 1 / HZ, min_strength=self.thr)
                if r and r["amp"] >= MIN_AMP:   # detector jitter on a standing person is a few % of the box; real work swings it by >= 8 %
                    cands.append(r)
        if not cands:
            return None
        top = max(cands, key=lambda c: c["strength"])
        for k in (3, 2):   # a signal also repeats at 2x/3x its real period: a clearly-present candidate with period/k is the fundamental
            f2 = next((c for c in sorted(cands, key=lambda c: -c["strength"]) if c.get("src") != "region" and abs(c["period"] * k - top["period"]) <= 0.12 * top["period"] and c["strength"] >= max(0.6, 0.5 * top["strength"])), None)
            if f2:
                return f2
        return top

    def _msg(self, prefix):
        return f"{prefix}: ~{round(self.rate)} repeated actions/min, {self.people} {'person' if self.people == 1 else 'people'}"

    def process(self, f):
        if not self.active():
            return []
        ppl = self._people(f)
        self._energy(f, ppl)
        if self.last_a is not None and f.ts - self.last_a < 1.0:
            return []
        dt = f.ts - self.last_a if self.last_a is not None else 0.0
        self.last_a, self.people = f.ts, len(ppl)
        if self.working:
            self.work_s += dt
        if not ppl:
            self.since = None
            if self.working and f.ts - self.last_good > 8:
                return [self._stop("nobody in view")]
            return []
        self.since = self.since if self.since is not None else f.ts
        if f.ts - self.since < 4:
            return []
        best = self._analyse(f, ppl)
        if best:
            self.recent = (self.recent + [best["rate"]])[-4:]
            self.recent_s = (self.recent_s + [best["strength"]])[-4:]
        else:
            self.recent, self.recent_s = [], []
        if best and not self.working and not (len(self.recent) >= 4 and max(self.recent) <= 1.3 * min(self.recent) and sum(self.recent_s) / len(self.recent_s) >= 0.6):
            best = None   # noise has a different "rate" every second; real work keeps its rhythm
        if best:
            self.rate, self.last_good = best["rate"], f.ts
            self.total += best["rate"] / 60.0 * dt
        if best and not self.working:
            self.working, self.last_sum, self.work_s = True, f.ts, 0.0
            self.count("work_started")
            return [Event(self.name, "work_started", self._msg("Work in progress"), "info")]
        if self.working and best and f.ts - self.last_sum >= self.summary_s:
            self.last_sum = f.ts
            return [Event(self.name, "work_summary", self._msg("Work in progress") + f" | ~{round(self.total)} repeated actions so far", "info")]
        if self.working and not best and f.ts - self.last_good > 8:
            return [self._stop("no more repetitive motion")]
        return []

    def _stop(self, why):
        self.working, self.rate = False, 0.0
        return Event(self.name, "work_stopped", f"Work stopped ({why}) after {round(self.work_s)} s | ~{round(self.total)} repeated actions in total", "info")

    def summary(self):
        return {**self.counts, "status": self._msg("work in progress").split(": ", 1)[1] if self.working else "no work detected",
                "repeated_actions_total": round(self.total), "work_seconds": round(self.work_s)}

    def reset_day(self):
        super().reset_day()
        self.total, self.work_s = 0.0, 0.0
