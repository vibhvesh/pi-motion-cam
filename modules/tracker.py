"""Multi-object tracker: overlap + distance matching, stable numbers (mirror of docs/js/logic/tracker.js). Times in seconds."""
import math

from .base import iou

# labels the detector mixes up on one and the same object
GROUPS = [{"car", "truck", "bus"}, {"cow", "sheep", "horse", "dog", "cat", "elephant", "bear", "zebra", "giraffe"},
          {"motorcycle", "bicycle"}, {"chair", "couch", "bench"}, {"laptop", "tv", "cell phone", "remote", "book"}]


def same(a, b):
    return a == b or any(a in g and b in g for g in GROUPS)


def dedupe(dets):
    """One animal reported as cow AND horse is one object."""
    out = []
    for d in sorted(dets, key=lambda d: -d.score):
        if not any(same(o.cls, d.cls) and iou(o.box, d.box) > 0.5 for o in out):
            out.append(d)
    return out


class Track:
    def __init__(self, id_, d, now):
        self.id, self.cls, self.votes, self.first, self.hits, self.kp, self.kp_t = id_, d.cls, {}, now, 0, None, 0.0
        self.assign(d, now)

    def assign(self, d, now):
        self.votes[d.cls] = self.votes.get(d.cls, 0) + d.score
        if self.votes[d.cls] > self.votes.get(self.cls, 0):
            self.cls = d.cls                     # majority label
        self.box, self.score, self.last = d.box, d.score, now
        self.hits += 1
        d.id = self.id

    def foot(self, W, H):
        return (self.box[0] + self.box[2] / 2) / W, (self.box[1] + self.box[3]) / H


class Tracker:
    def __init__(self, lost=4.0, max_dist=0.2):
        self.lost, self.max_dist, self.tracks, self.next = lost, max_dist, {}, 1

    def update(self, raw, now, W):
        """-> (detections without doubles, tracks seen now)"""
        dets, pairs = dedupe(raw), []
        for di, d in enumerate(dets):
            for t in self.tracks.values():
                if not same(t.cls, d.cls):
                    continue
                dist = math.hypot(d.box[0] + d.box[2] / 2 - t.box[0] - t.box[2] / 2, d.box[1] + d.box[3] / 2 - t.box[1] - t.box[3] / 2)
                ov = iou(d.box, t.box)
                if not ov and dist > min(self.max_dist * W, 1.5 * max(t.box[2], t.box[3]) + 0.03 * W):
                    continue
                pairs.append((ov - dist / W, di, t.id))
        ud, ut = set(), set()
        for _, di, tid in sorted(pairs, reverse=True):
            if di not in ud and tid not in ut:
                ud.add(di)
                ut.add(tid)
                self.tracks[tid].assign(dets[di], now)
        for di, d in enumerate(dets):
            if di not in ud:
                self.tracks[self.next] = Track(self.next, d, now)
                self.next += 1
        self.tracks = {i: t for i, t in self.tracks.items() if now - t.last <= self.lost}
        return dets, [t for t in self.tracks.values() if t.last == now]
