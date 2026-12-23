"""The neural nets, run with ONNX Runtime on the CPU. Same model files as the web app (docs/models/), so nothing else to download.
  detect   YOLOX-Tiny or YOLOX-Nano (COCO, 80 classes)      pose    MoveNet Lightning (17 body points)
  plates   YOLOv9-t plate finder                            ocr     CCT-XS plate reader
All boxes are [x, y, w, h] in pixels of the picture that was passed in."""
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger("motioncam")
DIR = Path(__file__).resolve().parent.parent / "docs" / "models"
FILES = {"tiny": "yolox_tiny", "nano": "yolox_nano", "pose": "movenet_lightning", "plate": "plate_det_384", "ocr": "plate_ocr_xs"}
COCO = ("person bicycle car motorcycle airplane bus train truck boat traffic_light fire_hydrant stop_sign parking_meter bench bird cat dog horse "
        "sheep cow elephant bear zebra giraffe backpack umbrella handbag tie suitcase frisbee skis snowboard sports_ball kite baseball_bat "
        "baseball_glove skateboard surfboard tennis_racket bottle wine_glass cup fork knife spoon bowl banana apple sandwich orange broccoli "
        "carrot hot_dog pizza donut cake chair couch potted_plant bed dining_table toilet tv laptop mouse remote keyboard cell_phone microwave "
        "oven toaster sink refrigerator book clock vase scissors teddy_bear hair_drier toothbrush").replace("_", "\0").split()
COCO = [c.replace("\0", " ") for c in COCO]
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_"


@dataclass
class Det:
    cls: str
    score: float
    box: list
    id: int = None


def decode_yolox(o, size, thr):
    """Raw YOLOX output (anchor-free, strides 8/16/32) -> [Det] in network pixels, best first, overlaps removed per class."""
    grid, stride = [], []
    for s in (8, 16, 32):
        n = size // s
        gy, gx = np.mgrid[0:n, 0:n]
        grid.append(np.stack([gx.ravel(), gy.ravel()], 1))
        stride.append(np.full(n * n, s))
    grid, stride = np.concatenate(grid), np.concatenate(stride)[:, None]
    cls = o[:, 5:].argmax(1)
    score = o[:, 4] * o[np.arange(len(o)), 5 + cls]
    k = score >= thr
    if not k.any():
        return []
    wh = np.exp(o[k, 2:4]) * stride[k]
    xy = (o[k, :2] + grid[k]) * stride[k] - wh / 2
    boxes, score, cls = np.concatenate([xy, wh], 1), score[k], cls[k]
    out = []
    for c in np.unique(cls):
        m = np.flatnonzero(cls == c)
        for i in np.asarray(cv2.dnn.NMSBoxes(boxes[m].tolist(), score[m].tolist(), float(thr), 0.5)).ravel():
            out.append(Det(COCO[c], float(score[m[i]]), boxes[m[i]].tolist()))
    return sorted(out, key=lambda d: -d.score)


def decode_ocr(o):
    """10 slots x 37 characters -> (text, confidence)"""
    o = o.reshape(10, 37)
    k = o.argmax(1)
    keep = [(CHARS[c], o[i, c]) for i, c in enumerate(k) if CHARS[c] != "_"]
    return "".join(c for c, _ in keep), float(np.mean([p for _, p in keep])) if keep else 0.0


def night_enhance(img):
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    lab[..., 0] = cv2.createCLAHE(3.0, (8, 8)).apply(lab[..., 0])
    return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)


class Nets:
    def __init__(self, detector="auto", threads=0, model_dir=None, slow_ms=450):
        self.dir, self.threads, self.want, self.slow_ms = Path(model_dir or DIR), int(threads or min(4, os.cpu_count() or 1)), detector, slow_ms
        self.sessions, self.detector, self.ms = {}, None, []

    def _run(self, name, x):
        s = self.sessions.get(name)
        if s is None:
            import onnxruntime as ort
            p = self.dir / f"{FILES[name]}.onnx"
            if not p.exists():
                raise FileNotFoundError(f"model file missing: {p} (it is part of the repo: git pull, or git checkout docs/models)")
            o = ort.SessionOptions()
            o.intra_op_num_threads, o.log_severity_level = self.threads, 3
            s = self.sessions[name] = ort.InferenceSession(str(p), o, providers=["CPUExecutionProvider"])
        return s.run(None, {s.get_inputs()[0].name: x})[0]

    def _pick(self):
        """auto: the accurate model, unless this computer needs more than slow_ms for one picture."""
        if self.want in ("fast", "nano"):
            return "nano"
        if self.want in ("accurate", "tiny"):
            return "tiny"
        x = np.full((1, 3, 416, 416), 114, np.float32)
        self._run("tiny", x)
        t = time.perf_counter()
        for _ in range(2):
            self._run("tiny", x)
        ms = (time.perf_counter() - t) * 500
        log.info("YOLOX-Tiny needs %.0f ms per picture here -> %s", ms, "accurate model" if ms <= self.slow_ms else "fast model")
        return "tiny" if ms <= self.slow_ms else "nano"

    @staticmethod
    def _letterbox(img, size, centre=False):
        h, w = img.shape[:2]
        s = min(size / w, size / h)
        dw, dh = max(1, round(w * s)), max(1, round(h * s))
        ox, oy = ((size - dw) // 2, (size - dh) // 2) if centre else (0, 0)
        out = np.full((size, size, 3), 114, np.uint8)
        out[oy:oy + dh, ox:ox + dw] = cv2.resize(img, (dw, dh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
        return out, s, ox, oy

    @staticmethod
    def _part(img, rect):
        H, W = img.shape[:2]
        x, y = int(max(0, min(W - 1, rect[0]))), int(max(0, min(H - 1, rect[1])))
        x1, y1 = int(max(x + 1, min(W, rect[0] + rect[2]))), int(max(y + 1, min(H, rect[1] + rect[3])))
        return img[y:y1, x:x1], x, y

    @staticmethod
    def _clip(b, W, H):
        x, y = max(0.0, b[0]), max(0.0, b[1])
        return [x, y, max(1.0, min(W, b[0] + b[2]) - x), max(1.0, min(H, b[1] + b[3]) - y)]

    def detect(self, img, thr=0.35, rect=None):
        if self.detector is None:
            self.detector = self._pick()
        t0, H, W = time.perf_counter(), *img.shape[:2]
        part, x0, y0 = self._part(img, rect) if rect else (img, 0, 0)
        lb, s, _, _ = self._letterbox(part, 416)
        dets = decode_yolox(self._run(self.detector, lb.transpose(2, 0, 1)[None].astype(np.float32))[0], 416, thr)
        for d in dets:
            d.box = self._clip([x0 + d.box[0] / s, y0 + d.box[1] / s, d.box[2] / s, d.box[3] / s], W, H)
        self.ms = self.ms[-19:] + [(time.perf_counter() - t0) * 1000]
        return dets

    def pose(self, img, box):
        """-> 17 x (x, y, score)"""
        x, y, w, h = box
        s = max(w, h) * 1.2
        x0, y0 = x + w / 2 - s / 2, y + h / 2 - s / 2
        m = np.float32([[192 / s, 0, -x0 * 192 / s], [0, 192 / s, -y0 * 192 / s]])
        c = cv2.warpAffine(img, m, (192, 192), flags=cv2.INTER_LINEAR)
        k = self._run("pose", cv2.cvtColor(c, cv2.COLOR_BGR2RGB)[None].astype(np.int32)).reshape(17, 3)
        return np.stack([x0 + k[:, 1] * s, y0 + k[:, 0] * s, k[:, 2]], 1)

    def plates(self, img, rect, thr=0.3):
        """-> [(score, box)] best first"""
        H, W = img.shape[:2]
        part, x0, y0 = self._part(img, rect)
        lb, s, ox, oy = self._letterbox(part, 384, centre=True)
        o = self._run("plate", cv2.cvtColor(lb, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)[None].astype(np.float32) / 255).reshape(-1, 7)
        return sorted(((float(r[6]), self._clip([x0 + (r[1] - ox) / s, y0 + (r[2] - oy) / s, (r[3] - r[1]) / s, (r[4] - r[2]) / s], W, H))
                       for r in o if r[6] >= thr), key=lambda q: -q[0])

    def ocr(self, img, box):
        part, _, _ = self._part(img, box)
        c = cv2.cvtColor(cv2.resize(part, (128, 64), interpolation=cv2.INTER_AREA if part.shape[1] > 128 else cv2.INTER_LINEAR), cv2.COLOR_BGR2RGB)
        return decode_ocr(self._run("ocr", c[None].astype(np.uint8)))

    def speed(self):
        return round(float(np.median(self.ms))) if self.ms else 0
