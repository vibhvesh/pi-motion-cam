"""Theft watch item locker (mirror of docs/js/logic/itemlock.js; pure, unit-tested).

lock()   baseline: items the detector named + small things it could not name ("Unknown 1", found by their edges) + boxes drawn by hand.
check()  compares every item with its own baseline patch (normalized correlation, so a small light change does not matter):
         in place / moved (found again nearby) / missing. New things are regions that differ from the baseline picture.
         An item hidden behind a person is "covered" and judged again later. A finding is reported only when the next check
         confirms it (result["recheck"] asks for that check to come soon)."""
import math

import cv2
import numpy as np

from .base import iou

DEF = dict(min_frac=0.0006, max_frac=0.35, cap=40, busy=15, thr=0.65, move_tol=0.35, pad=0.25, tw=16, min_grad=16)


def inter_frac(a, b):
    """intersection / area(a)"""
    i = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return i / (a[2] * a[3]) if a[2] * a[3] > 0 else 0.0


def blur(g, r):
    return cv2.blur(g, (2 * r + 1, 2 * r + 1), borderType=cv2.BORDER_REPLICATE)


def merge(boxes):
    boxes, changed = [list(b) for b in boxes], True
    while changed:
        changed = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                if iou(a, b) > 0.25 or inter_frac(a, b) > 0.5 or inter_frac(b, a) > 0.5:
                    x, y = min(a[0], b[0]), min(a[1], b[1])
                    boxes[i] = [x, y, max(a[0] + a[2], b[0] + b[2]) - x, max(a[1] + a[3], b[1] + b[3]) - y]
                    del boxes[j]
                    changed = True
                    break
            if changed:
                break
    return boxes


def _around(bw, box):
    """share of edge pixels in a ring around the box"""
    H, W = bw.shape
    x, y, w, h = box
    m, g = max(5, round(max(w, h) * 0.4)), 2
    ring = bw[max(1, y - m):min(H - 1, y + h + m), max(1, x - m):min(W - 1, x + w + m)]
    hole = bw[max(1, y - g):min(H - 1, y + h + g), max(1, x - g):min(W - 1, x + w + g)]
    n = ring.size - hole.size
    return (int(ring.sum()) - int(hole.sum())) / n if n > 0 else 0.0


def find(gray, taken=(), k=DEF):
    """Boxes of things that stand out by their edges and are not in `taken`."""
    H, W = gray.shape
    gr = cv2.morphologyEx(blur(gray, 2), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    bw = (gr >= max(k["min_grad"], gr.mean() + gr.std())).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(bw, cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3)), iterations=2), connectivity=8)
    lo, hi = k["min_frac"] * W * H, k["max_frac"] * W * H
    known = lambda b: any(iou(b, c) > 0.3 or inter_frac(b, c) > 0.6 for c in taken)
    boxes = [[int(v) for v in s[:4]] for s in st[1:n] if s[4] >= lo and s[2] * s[3] <= hi]
    boxes = [b for b in merge([b for b in boxes if not known(b)]) if lo <= b[2] * b[3] <= hi and not known(b)]
    if len(boxes) > k["busy"]:                   # grass, gravel, leaves: keep only what stands out from its surroundings
        boxes = [b for b in boxes if _around(bw, b) < 0.12]
    return sorted(sorted(boxes, key=lambda b: -b[2] * b[3])[:k["cap"]])


def patches(gray, box, offs, k):
    """Zero-mean, unit-energy patches of the padded box at many offsets at once: (n, tw*tw)"""
    H, W = gray.shape
    x, y, w, h = box
    t, p = k["tw"], k["pad"]
    c = (np.arange(t) + 0.5) / t
    ax, ay = x - w * p + c * w * (1 + 2 * p), y - h * p + c * h * (1 + 2 * p)
    xs = np.clip(np.floor(ax[None] + offs[:, :1] + 0.5), 0, W - 1).astype(np.int32)
    ys = np.clip(np.floor(ay[None] + offs[:, 1:] + 0.5), 0, H - 1).astype(np.int32)
    v = gray[ys[:, :, None], xs[:, None, :]].reshape(len(offs), -1).astype(np.float32)
    v -= v.mean(1, keepdims=True)
    e = np.sqrt((v * v).sum(1, keepdims=True))
    return v / np.where(e > 0, e, 1)


def patch(gray, box, k=DEF):
    return patches(gray, box, np.zeros((1, 2)), k)[0]


class Item:
    def __init__(self, id_, kind, base, label, box, tmpl):
        self.id, self.kind, self.base, self.label, self.box, self.tmpl, self.state, self.bad, self.to = id_, kind, base, label, box, tmpl, "ok", None, None


class ItemLock:
    def __init__(self, **opt):
        self.k = {**DEF, **opt}
        self.items, self.base, self.next, self.unknowns, self.fresh, self.shifted = [], None, 1, 0, [], False

    def _push(self, g, box, kind, label=None, name=None):
        H, W = g.shape
        x, y = max(0, box[0]), max(0, box[1])
        box = [x, y, min(W - x, box[2]), min(H - y, box[3])]
        if label:
            n = sum(i.base == label for i in self.items)
            name = f"{label} {n + 1}" if n else label
        elif not name:
            self.unknowns += 1
            name = f"Unknown {self.unknowns}"
        self.items.append(Item(f"I{self.next}", kind, label, name, box, patch(g, box, self.k)))
        self.next += 1
        return self.items[-1]

    def lock(self, gray, named=(), ignore=(), manual=()):
        """named: [(label or None, box)] from the detector; ignore: boxes of people / animals; manual: [(name, box)] drawn by hand"""
        self.items, self.fresh, self.next, self.unknowns, self.shifted, self.base = [], [], 1, 0, False, blur(gray, 1)
        for label, box in named:
            self._push(self.base, box, "named" if label else "unknown", label)
        for name, box in manual:
            self._push(self.base, box, "manual", name=name)
        for box in find(gray, [i.box for i in self.items] + list(ignore), self.k) if self.k["cap"] else []:
            self._push(self.base, box, "unknown")
        return self.items

    def _locate(self, g, it):
        k = self.k
        s0 = float(patches(g, it.box, np.zeros((1, 2)), k)[0] @ it.tmpl)
        if s0 >= k["thr"]:
            return s0, 0, 0
        size = max(it.box[2], it.box[3])
        rad, step = min(round(0.35 * max(g.shape)), max(24, round(4 * size))), max(2, round(size / 8))

        def best(xs, ys):
            o = np.stack(np.meshgrid(xs, ys), -1).reshape(-1, 2)
            s = np.concatenate([patches(g, it.box, o[i:i + 2048], k) @ it.tmpl for i in range(0, len(o), 2048)])
            i = int(s.argmax())
            return float(s[i]), int(o[i, 0]), int(o[i, 1])
        r = np.arange(-rad, rad + 1, step)
        top = max((s0, 0, 0), best(r, r))
        return max(top, best(np.arange(top[1] - step, top[1] + step + 1), np.arange(top[2] - step, top[2] + step + 1)))

    def _verdict(self, g, it):
        s, dx, dy = self._locate(g, it)
        if s < self.k["thr"] or (dx or dy) and s < self.k["thr"] + 0.1:      # a look-alike elsewhere must match better
            return "missing", None
        if math.hypot(dx, dy) < max(4, self.k["move_tol"] * max(it.box[2], it.box[3], 1)):
            return "ok", None
        to = [it.box[0] + dx, it.box[1] + dy, it.box[2], it.box[3]]
        if any(o is not it and o.state == "ok" and iou(o.box, to) > 0.3 for o in self.items):
            return "missing", None                                          # that is its identical neighbour
        return "moved", to

    def _change(self, g, b):
        x, y, w, h = (int(v) for v in b)
        a, c = g[y:y + h + 1, x:x + w + 1], self.base[y:y + h + 1, x:x + w + 1]
        return float(cv2.absdiff(a, c).mean()) if a.size else 0.0

    def check(self, gray, people=(), dets=()):
        """people: boxes that may hide an item; dets: [(label, box)] seen now (names for new things)"""
        g = blur(gray, 1)
        res = {"moved": [], "missing": [], "added": [], "covered": 0, "ok": 0, "recheck": False, "shifted": 0, "judged": 0}
        suspects, busy = [], []
        for it in self.items:
            if any(inter_frac(it.box, p) > 0.15 for p in people):
                it.state, it.bad = "covered" if it.state in ("ok", "covered") else it.state, None
                res["covered"] += 1
                continue
            st, to = self._verdict(g, it)
            if st == "ok":
                it.state, it.bad, it.to = "ok", None, None
                res["ok"] += 1
                continue
            if to:
                busy.append([to[0] - to[2] * 0.2, to[1] - to[3] * 0.2, to[2] * 1.4, to[3] * 1.4])
            if it.state in ("moved", "missing"):                            # already reported
                it.state, it.to = st, to
                continue
            suspects.append((it, st, to))
        res["judged"] = judged = len(self.items) - res["covered"]
        if judged >= 3 and len(suspects) >= 3 and len(suspects) >= 0.6 * judged:   # everything at once: camera moved, light changed, or a clean sweep
            if all(it.bad for it, _, _ in suspects):
                if not self.shifted:
                    self.shifted, res["shifted"] = True, len(suspects)
                    for it, st, to in suspects:
                        it.state, it.to = st, to
            else:
                for it, st, _ in suspects:
                    it.bad = st
                res["recheck"] = True
            return res
        for it, st, to in suspects:
            if not it.bad:
                it.bad, res["recheck"] = st, True
                continue
            it.state, it.to, it.bad = st, to, None
            res[st].append(it)
        # new things: outlined now, different from the baseline picture, and not one of our items
        taken, cand = [i.box for i in self.items] + busy + list(people), []
        for label, b in list(dets) + [(None, b) for b in (find(gray, [d[1] for d in dets], self.k) if self.k["cap"] else [])]:
            if any(iou(b, t) > 0.1 or inter_frac(b, t) > 0.3 or inter_frac(t, b) > 0.5 for t in taken):
                continue
            if float(patch(self.base, b, self.k) @ patch(g, b, self.k)) < 0.5 and self._change(g, b) > 14:
                cand.append((label, b))
        self.fresh = [f for f in self.fresh if f["told"] or any(iou(b, f["box"]) > 0.3 for _, b in cand)]
        for label, b in cand:
            f = next((f for f in self.fresh if iou(f["box"], b) > 0.3), None)
            if f is None:
                self.fresh.append({"box": b, "told": False})
                res["recheck"] = True
            elif not f["told"]:
                f["told"] = True
                res["added"].append((label or "Unknown object", b))
        return res
