/* Pi Motion Cam web — pre/post-processing of the neural nets (pure functions: used by the worker, unit-tested in Node). */
'use strict';
const SNets = (() => {
  const COCO = ['person', 'bicycle', 'car', 'motorcycle', 'airplane', 'bus', 'train', 'truck', 'boat', 'traffic light', 'fire hydrant', 'stop sign', 'parking meter', 'bench', 'bird', 'cat', 'dog', 'horse', 'sheep', 'cow', 'elephant', 'bear', 'zebra', 'giraffe', 'backpack', 'umbrella', 'handbag', 'tie', 'suitcase', 'frisbee', 'skis', 'snowboard', 'sports ball', 'kite', 'baseball bat', 'baseball glove', 'skateboard', 'surfboard', 'tennis racket', 'bottle', 'wine glass', 'cup', 'fork', 'knife', 'spoon', 'bowl', 'banana', 'apple', 'sandwich', 'orange', 'broccoli', 'carrot', 'hot dog', 'pizza', 'donut', 'cake', 'chair', 'couch', 'potted plant', 'bed', 'dining table', 'toilet', 'tv', 'laptop', 'mouse', 'remote', 'keyboard', 'cell phone', 'microwave', 'oven', 'toaster', 'sink', 'refrigerator', 'book', 'clock', 'vase', 'scissors', 'teddy bear', 'hair drier', 'toothbrush'];
  const PLATE_CHARS = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_';

  function iou(a, b) {
    const ix = Math.max(0, Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0])), iy = Math.max(0, Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1]));
    const i = ix * iy, u = a[2] * a[3] + b[2] * b[3] - i; return u > 0 ? i / u : 0;
  }
  function nms(dets, thr = 0.5) {   // per class; best score first
    const out = [];
    for (const d of [...dets].sort((a, b) => b.score - a.score)) if (!out.some(o => o.cls === d.cls && iou(o.box, d.box) > thr)) out.push(d);
    return out;
  }
  // RGBA bytes -> planar float tensor. YOLOX wants BGR 0..255, the plate detector RGB 0..1.
  function planar(rgba, S, { bgr = false, scale = 1 } = {}) {
    const n = S * S, x = new Float32Array(3 * n), a = bgr ? 2 : 0, c = bgr ? 0 : 2;
    for (let i = 0, p = 0; i < n; i++, p += 4) { x[i] = rgba[p + a] * scale; x[n + i] = rgba[p + 1] * scale; x[2 * n + i] = rgba[p + c] * scale; }
    return x;
  }
  function packed(rgba, n, T) { const x = new T(3 * n); for (let i = 0, p = 0, o = 0; i < n; i++, p += 4) { x[o++] = rgba[p]; x[o++] = rgba[p + 1]; x[o++] = rgba[p + 2]; } return x; }
  // YOLOX raw output (anchor-free, strides 8/16/32) -> [{cls, score, box: [x,y,w,h]}] in network pixels
  function yolox(o, S, thr) {
    const out = []; let r = 0;
    for (const s of [8, 16, 32]) for (let gy = 0, n = S / s; gy < n; gy++) for (let gx = 0; gx < n; gx++, r += 85) {
      const obj = o[r + 4]; if (obj < thr) continue;
      let best = 0, ci = 0; for (let k = 0; k < 80; k++) if (o[r + 5 + k] > best) { best = o[r + 5 + k]; ci = k; }
      const score = obj * best; if (score < thr) continue;
      const w = Math.exp(o[r + 2]) * s, h = Math.exp(o[r + 3]) * s;
      out.push({ cls: COCO[ci], score, box: [(o[r] + gx) * s - w / 2, (o[r + 1] + gy) * s - h / 2, w, h] });
    }
    return nms(out);
  }
  function plateBoxes(o, thr) {   // end-to-end YOLOv9 rows: [batch, x1, y1, x2, y2, class, score]
    const out = []; for (let i = 0; i + 6 < o.length; i += 7) if (o[i + 6] >= thr) out.push({ score: o[i + 6], box: [o[i + 1], o[i + 2], o[i + 3] - o[i + 1], o[i + 4] - o[i + 2]] });
    return out.sort((a, b) => b.score - a.score);
  }
  function plateText(o) {   // 10 slots x 37 characters
    let text = '', sum = 0, n = 0;
    for (let s = 0; s < 10; s++) { let b = 0, k = 36; for (let c = 0; c < 37; c++) if (o[s * 37 + c] > b) { b = o[s * 37 + c]; k = c; } if (PLATE_CHARS[k] !== '_') { text += PLATE_CHARS[k]; sum += b; n++; } }
    return { text, conf: n ? sum / n : 0 };
  }
  function pose(o) { const k = []; for (let i = 0; i < 17; i++) k.push({ x: o[i * 3 + 1], y: o[i * 3], s: o[i * 3 + 2] }); return k; }   // 0..1 of the crop
  const api = { COCO, iou, nms, planar, packed, yolox, plateBoxes, plateText, pose };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  return api;
})();
