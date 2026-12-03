"""Unnamed-object locker (mirror of docs/js/lockanon.js).

The detector misses small things (a pen, a coin, a tool). find_regions() locates those in a blurred grayscale
frame (edge / contour segmentation) and labels them Obj 1, Obj 2, …. LockAnon.lock() stores a brightness-
normalized patch of each; LockAnon.check() compares in place (normalized cross-correlation) and, if that
fails, searches a local window for a shift. Results: ok / moved / missing.
Boxes and the gray image are in the SAME pixel space.
"""
import math

import cv2
import numpy as np

DEF = dict(min_frac=0.001, max_frac=0.4, cap=30, thr=0.65, move_tol=0.35, pad=0.25, tw=16, min_grad=16)


def _iou(a, b):
    x, y = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    inter = max(0, x2 - x) * max(0, y2 - y)
    ua = a[2] * a[3] + b[2] * b[3] - inter
    return inter / ua if ua > 0 else 0.0


def _inter_frac(a, b):
    x, y = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    inter = max(0, x2 - x) * max(0, y2 - y)
    return inter / (a[2] * a[3]) if a[2] * a[3] > 0 else 0.0


def _merge(boxes):
    lst, changed = [list(b) for b in boxes], True
    while changed:
        changed = False
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                a, b = lst[i], lst[j]
                if _iou(a, b) > 0.25 or _inter_frac(a, b) > 0.5 or _inter_frac(b, a) > 0.5:
                    x, y = min(a[0], b[0]), min(a[1], b[1])
                    lst[i] = [x, y, max(a[0] + a[2], b[0] + b[2]) - x, max(a[1] + a[3], b[1] + b[3]) - y]
                    lst.pop(j)
                    changed = True
                    break
            if changed:
                break
    return lst


def find_regions(gray, coco_boxes=None, opt=None):
    """gray: HxW uint8. coco_boxes: [x,y,w,h] in the same space. -> [{id, cls, box, anon}]"""
    k = {**DEF, **(opt or {})}
    H, W = gray.shape[:2]
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    grad = cv2.morphologyEx(blur, cv2.MORPH_GRADIENT, kernel)
    th = max(k["min_grad"], float(grad.mean()) + float(grad.std()))
    _, bw = cv2.threshold(grad, th, 255, cv2.THRESH_BINARY)
    bw = cv2.dilate(bw, kernel, iterations=2)
    cnts, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    n, min_a, max_a = W * H, k["min_frac"] * (W * H), k["max_frac"] * (W * H)
    coco = list(coco_boxes or [])
    boxes = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        area = int(cv2.contourArea(c)) or w * h
        box = [x, y, w, h]
        if area < min_a or w * h > max_a:
            continue
        if any(_iou(box, cbox) > 0.3 or _inter_frac(box, cbox) > 0.6 for cbox in coco):
            continue
        boxes.append(box)
    boxes = [b for b in _merge(boxes) if b[2] * b[3] >= min_a and b[2] * b[3] <= max_a
             and not any(_iou(b, cbox) > 0.3 or _inter_frac(b, cbox) > 0.6 for cbox in coco)]
    boxes.sort(key=lambda b: b[2] * b[3], reverse=True)
    boxes = boxes[: k["cap"]]
    boxes.sort(key=lambda b: (b[0], b[1]))
    return [{"id": f"O{i + 1}", "cls": f"Obj {i + 1}", "box": b, "anon": True} for i, b in enumerate(boxes)]


def _zpatch(gray, box, pad, tw):
    x, y, w, h = box
    H, W = gray.shape[:2]
    x0, y0 = x - w * pad, y - h * pad
    ww, hh = w + 2 * w * pad, h + 2 * h * pad
    xs = np.clip(np.round(x0 + (np.arange(tw) + 0.5) * ww / tw).astype(int), 0, W - 1)
    ys = np.clip(np.round(y0 + (np.arange(tw) + 0.5) * hh / tw).astype(int), 0, H - 1)
    p = gray[np.ix_(ys, xs)].astype(np.float32)
    p -= p.mean()
    p /= (np.sqrt((p * p).sum()) or 1.0)
    return p


def _score(gray, obj, dx, dy, k):
    b = obj["box"]
    return float(np.sum(obj["tmpl"] * _zpatch(gray, [b[0] + dx, b[1] + dy, b[2], b[3]], k["pad"], k["tw"])))


def _locate(gray, obj, k):
    s0 = _score(gray, obj, 0, 0, k)
    if s0 >= k["thr"]:
        return s0, 0, 0
    H, W = gray.shape[:2]
    rad = min(int(0.35 * max(W, H)), max(24, 4 * max(obj["box"][2], obj["box"][3])))
    step = max(2, int(round(max(obj["box"][2], obj["box"][3]) / 8)))
    best, bx, by = s0, 0, 0
    for dy in range(-rad, rad + 1, step):
        for dx in range(-rad, rad + 1, step):
            if dx == 0 and dy == 0:
                continue
            s = _score(gray, obj, dx, dy, k)
            if s > best:
                best, bx, by = s, dx, dy
    for dy in range(by - step, by + step + 1):
        for dx in range(bx - step, bx + step + 1):
            s = _score(gray, obj, dx, dy, k)
            if s > best:
                best, bx, by = s, dx, dy
    return best, bx, by


def _verdict(score, dx, dy, obj, k):
    if score < k["thr"]:
        return {"status": "missing", "score": score, "dx": dx, "dy": dy}
    dist = math.hypot(dx, dy)
    lim = max(4, k["move_tol"] * max(obj["box"][2], obj["box"][3], 1))
    if dist >= lim:
        return {"status": "moved", "score": score, "dx": dx, "dy": dy, "dist": dist, "mult": dist / max(obj["box"][2], obj["box"][3], 1)}
    return {"status": "ok", "score": score, "dx": dx, "dy": dy}


class LockAnon:
    def __init__(self, **opt):
        self.k = {**DEF, **opt}
        self.objects, self._done = [], set()

    def lock(self, gray, coco_boxes=None):
        self.objects = find_regions(gray, coco_boxes, self.k)
        for o in self.objects:
            o["tmpl"] = _zpatch(gray, o["box"], self.k["pad"], self.k["tw"])
        self._done = set()
        return [{k: o[k] for k in ("id", "cls", "box", "anon")} for o in self.objects]

    def check(self, gray):
        res = {"type": "check", "moved": [], "missing": [], "ok": 0}
        for o in self.objects:
            hit = _verdict(*_locate(gray, o, self.k), o, self.k)
            if hit["status"] == "ok":
                res["ok"] += 1
                self._done.discard("m" + o["id"])
                self._done.discard("x" + o["id"])
            elif hit["status"] == "moved":
                if "m" + o["id"] not in self._done:
                    self._done.add("m" + o["id"])
                    res["moved"].append({"obj": {k: o[k] for k in ("id", "cls", "box", "anon")}, "to": [o["box"][0] + hit["dx"], o["box"][1] + hit["dy"], o["box"][2], o["box"][3]],
                                         "dist": hit["dist"], "mult": hit["mult"], "score": hit["score"]})
            elif "x" + o["id"] not in self._done:
                self._done.add("x" + o["id"])
                res["missing"].append({"obj": {k: o[k] for k in ("id", "cls", "box", "anon")}, "score": hit["score"]})
        return res

    def disarm(self):
        self.objects, self._done = [], set()
