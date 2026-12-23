"""Shared types and helpers for the features."""
import time
from dataclasses import dataclass, field
from datetime import datetime

import cv2
import numpy as np

GREEN, AMBER, RED, BLUE = (80, 200, 60), (0, 170, 255), (50, 50, 255), (255, 150, 60)   # BGR


@dataclass
class Event:
    module: str
    type: str
    message: str
    severity: str = "info"          # info | warning | alert
    track_id: int = None
    data: dict = field(default_factory=dict)
    crop: object = None             # close-up picture (plate, item, animal)
    photo: object = None            # own marked full picture; default is the current picture with all boxes


@dataclass
class Frame:
    ts: float
    image: np.ndarray               # full-res BGR
    detections: list                # [Det]
    tracks: list                    # tracks seen in this frame

    @property
    def size(self):
        h, w = self.image.shape[:2]
        return w, h


def in_schedule(spec, now=None):
    """spec: '' / None (always) or 'HH:MM-HH:MM[,HH:MM-HH:MM]' (ranges may wrap past midnight)."""
    if not spec:
        return True
    t = (now or datetime.now()).strftime("%H:%M")
    for part in str(spec).split(","):
        a, _, b = part.strip().partition("-")
        if b and ((a <= t < b) if a <= b else (t >= a or t < b)):
            return True
    return False


def in_poly(p, poly):
    """Is the normalized point p inside the normalized polygon?"""
    c, j = False, len(poly) - 1
    for i in range(len(poly)):
        (xi, yi), (xj, yj) = poly[i], poly[j]
        if (yi > p[1]) != (yj > p[1]) and p[0] < (xj - xi) * (p[1] - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


def iou(a, b):
    ix = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    i = ix * iy
    u = a[2] * a[3] + b[2] * b[3] - i
    return i / u if u > 0 else 0.0


def crop(img, box, pad=0.12):
    x, y, w, h = box
    H, W = img.shape[:2]
    x0, y0 = int(max(0, x - w * pad)), int(max(0, y - h * pad))
    x1, y1 = int(min(W, x + w * (1 + pad))), int(min(H, y + h * (1 + pad)))
    return img[y0:max(y1, y0 + 1), x0:max(x1, x0 + 1)].copy()


# ---------- drawing ----------
def _scale(img):
    return max(0.45, img.shape[1] / 1600)


def draw_box(img, box, color, text=None, thick=1.0, dash=False):
    s = _scale(img)
    x, y, w, h = (int(v) for v in box)
    t = max(1, int(round(3 * s * thick)))
    if dash:
        n = max(6, int(14 * s))
        for x0 in range(x, x + w, 2 * n):
            for yy in (y, y + h):
                cv2.line(img, (x0, yy), (min(x0 + n, x + w), yy), color, t)
        for y0 in range(y, y + h, 2 * n):
            for xx in (x, x + w):
                cv2.line(img, (xx, y0), (xx, min(y0 + n, y + h)), color, t)
    else:
        cv2.rectangle(img, (x, y), (x + w, y + h), color, t)
    if text:
        draw_tag(img, text, x, y, color)


def draw_tag(img, text, x, y, color, scale=1.0):
    """Text on a solid label whose bottom edge sits at y (or below y when there is no room above)."""
    s, text = _scale(img) * 0.8 * scale, str(text).encode("ascii", "replace").decode()
    (tw, th), b = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, s, max(1, int(2 * s)))
    x = int(max(0, min(img.shape[1] - tw - 6, x)))
    y0 = int(y - th - b - 4 if y - th - b - 4 >= 0 else y)
    cv2.rectangle(img, (x, y0), (x + tw + 6, y0 + th + b + 4), color, -1)
    light = sum(color) > 330
    cv2.putText(img, text, (x + 3, y0 + th + 2), cv2.FONT_HERSHEY_SIMPLEX, s, (0, 0, 0) if light else (255, 255, 255), max(1, int(2 * s)), cv2.LINE_AA)


def draw_zone(img, zone, color, text):
    h, w = img.shape[:2]
    pts = np.array([[int(x * w), int(y * h)] for x, y in zone["points"]], np.int32)
    cv2.polylines(img, [pts], True, color, max(1, int(3 * _scale(img))))
    draw_tag(img, text, pts[:, 0].min(), pts[:, 1].min(), color)


class Module:
    name = "base"

    def __init__(self, cfg, ctx):
        self.cfg, self.ctx = cfg or {}, ctx          # ctx.nets = the neural nets
        self.schedule = self.cfg.get("active_hours", "")
        self.counts = {}

    # ---- what a feature implements ----
    def wants(self, cls, conf):
        """Lowest detector score this feature accepts for a class, or None to ignore the class."""
        return conf

    def on_frame(self, gray, ts):
        """Every picture (cheap): the small grey picture."""

    def process(self, f: Frame):
        """Every detection: returns a list of Events."""
        return []

    def finish(self, ts):
        """The video ended or the program stops."""
        return []

    def command(self, cmd):
        """A button in the dashboard, for example {"action": "lock"}."""

    def draw(self, img):
        pass

    # ---- shared ----
    def active(self):
        return in_schedule(self.schedule)

    def zones(self):
        """Drawn zones, or the whole picture when none is drawn."""
        z = [q for q in self.cfg.get("zones") or [] if len(q.get("points") or []) >= 3]
        return z or [{"name": "Picture", "points": [[0, 0], [1, 0], [1, 1], [0, 1]], "full": True}]

    def draw_zones(self, img, texts):
        for z, t in zip(self.zones(), texts):
            if not z.get("full"):
                draw_zone(img, z, BLUE, f"{z.get('name', 'Zone')}: {t}")

    def event(self, type_, message, severity="info", **kw):
        self.counts[type_] = self.counts.get(type_, 0) + 1
        return Event(self.name, type_, message, severity, **kw)

    def summary(self):
        return dict(self.counts)

    def reset_day(self):
        self.counts = {}


def now_str(ts=None):
    return datetime.fromtimestamp(ts or time.time()).strftime("%Y-%m-%d %H:%M:%S")
