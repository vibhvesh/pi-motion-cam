"""Decision logic of the four features (same cases as tests/test_logic.js). Run: python -m pytest tests"""
import numpy as np
import pytest

from modules.farmlogic import FarmEngine
from modules.itemlock import ItemLock
from modules.nets import Det
from modules.personstate import PersonEngine
from modules.platetext import Vote, belongs, normalize
from modules.posture import classify
from modules.tracker import Tracker
from modules.workcycle import periodicity

ZONE = [{"name": "Z", "points": [[.5, 0], [1, 0], [1, 1], [.5, 1]]}]


def walk(xs, cls="cow"):
    f, out, already = FarmEngine(), [], None
    for i, x in enumerate(xs):
        r = f.step(i * .3, [{"id": 1, "cls": cls, "first": 0, "foot": (x, .5)}], ZONE)
        out += r["entries"]
        already = r["already"] or already
    return out, already


@pytest.mark.parametrize("cls,kind", [("cow", "cattle"), ("sheep", "cattle"), ("horse", "cattle"), ("dog", "animal"), ("elephant", "animal"), ("person", "human")])
def test_farm_entry_by_kind(cls, kind):
    e, _ = walk([.2, .3, .4, .6, .7, .7, .8], cls)
    assert [q["kind"] for q in e] == [kind]


def test_farm_jitter_return_and_start_inside():
    assert len(walk([.2, .3, .6, .6], "car")[0]) == 0
    assert len(walk([.4, .51, .52, .49, .51, .49, .52, .53])[0]) == 1
    assert len(walk([.3, .6, .7, .7, .3] + [.2] * 13 + [.6, .7, .7])[0]) == 2
    e, already = walk([.8] * 14)
    assert not e and already["cattle"] == 1


W, H = 320, 180
A, B, C = (40, 40, 22, 14, 20), (150, 100, 16, 24, 40), (250, 50, 14, 14, 10)


def scene(items, light=1.0):
    g = 170 + np.random.default_rng(1).integers(0, 7, (H, W)).astype(float)
    for x, y, w, h, v in items:
        g[y:y + h, x:x + w] = v + np.arange(w) * 60 // w
    return (g * light).astype(np.uint8)


def twice(lock, g):
    out = {"moved": [], "missing": [], "added": []}
    for _ in range(2):
        r = lock.check(g)
        for k in out:
            out[k] += r[k]
    return out


def locked(*items, **kw):
    lock = ItemLock()
    lock.lock(scene(items), **kw)
    return lock


def test_theft_locks_unknown_named_and_drawn_items():
    assert [i.label for i in locked(A, B, C).items] == ["Unknown 1", "Unknown 2", "Unknown 3"]
    lock = locked(A, B, C, named=[("cup", list(A[:4]))], manual=[("Cash box", [100, 20, 30, 20])])
    assert [i.label for i in lock.items] == ["cup", "Cash box", "Unknown 1", "Unknown 2"]


def test_theft_light_change_is_quiet():
    assert twice(locked(A, B, C), scene([A, B, C], .8)) == {"moved": [], "missing": [], "added": []}


def test_theft_moved_missing_new():
    moved, gone, more = [(A[0] + 40, *A[1:]), B, C], [A, C], [A, B, C, (60, 130, 40, 12, 30)]
    for items, kind, names in ((moved, "moved", ["Unknown 1"]), (gone, "missing", ["Unknown 2"]), (more, "added", None)):
        lock = locked(A, B, C)
        r = twice(lock, scene(items))
        assert {k: len(v) for k, v in r.items()} == {"moved": 0, "missing": 0, "added": 0, kind: 1}, (kind, r)
        assert names is None or [i.label for i in r[kind]] == names
        assert not any(twice(lock, scene(items)).values())          # each finding once


def test_theft_item_behind_a_person_is_not_missing():
    lock = locked(A, B)
    for _ in range(3):
        r = lock.check(scene([B]), people=[[20, 10, 80, 150]])
        assert not r["missing"] and r["covered"] == 1


def test_work_period():
    for T in (.8, 1, 2, 3.5):
        assert periodicity(np.sin(2 * np.pi * np.arange(120) / 10 / T) * 20)["period"] == pytest.approx(T, abs=.12)
    assert periodicity(np.random.default_rng(3).random(120)) is None and periodicity(np.arange(120)) is None


def pose(sh, hip, knee, ank):
    k = np.zeros((17, 3))
    for a, (x, y) in zip((5, 11, 13, 15), (sh, hip, knee, ank)):
        k[a], k[a + 1] = (x, y, .9), (x + 8, y, .9)
    return k


def test_posture():
    assert classify(pose((100, 60), (100, 130), (100, 180), (100, 230)), [80, 25, 50, 215], 400) == "standing"
    assert classify(pose((100, 60), (100, 130), (145, 135), (145, 185)), [80, 25, 85, 170], 400) == "sitting"
    assert classify(pose((60, 200), (130, 205), (180, 205), (230, 205)), [30, 185, 215, 40], 400) == "lying"


def flat(t):
    return np.full((16, 16), 100.0)


def swing(t):
    p = np.full((16, 16), 100.0)
    p[4:10, :8] += 60 * np.sin(2 * np.pi * t) * (np.arange(8) % 3)
    return p


@pytest.mark.parametrize("fps", [10, 5])            # a busy Pi gives fewer pictures per second
@pytest.mark.parametrize("posture,patch,secs,state,events", [
    ("sitting", flat, 10, "sitting", []), ("sitting", flat, 30, "sitting_idle", ["sitting_idle"]), ("standing", flat, 30, "standing_idle", ["standing_idle"]),
    ("lying", flat, 25, "sleeping", ["lying_down", "sleeping"]), ("standing", swing, 25, "working", ["work_started"])])
def test_work_states(posture, patch, secs, state, events, fps):
    e, ev = PersonEngine(20, 10), []
    for i in range(secs * fps + 1):
        t = i / fps
        if i % 2 == 0:
            new, ppl = e.step(t, [{"id": 1, "box": [80, 25, 60, 210], "kp": None, "posture": posture}])
            ev += [k for k, _, _ in new]
        e.feed(1, t, patch(t))
    assert ppl[0].state == state and ev == events
    if state == "working":
        assert ppl[0].work["rate"] == pytest.approx(60, abs=4)


def test_plate_text():
    for a, b in (("GJ 06 AB 1234", "GJ06AB1234"), ("6J06AB1234", "GJ06AB1234"), ("MH12A81234", "MH12AB1234"), ("DL3CAF1234", "DL3CAF1234"), ("22BH1234AA", "22BH1234AA"), ("NB02X1234", "WB02X1234")):
        assert normalize(a) == (b, True)
    assert normalize("AB") is None and normalize("TRUCK") is None and normalize("KX58OAA")[1] is False


def test_plate_belongs_to_the_right_vehicle():
    back, front = (100, 100, 200, 200), (150, 230, 200, 200)             # the front car hides the lower part of the back one
    assert belongs((225, 360, 50, 15), front, [back]) and not belongs((225, 360, 50, 15), back, [front])
    assert belongs((175, 235, 50, 15), back, [front]) and not belongs((175, 235, 50, 15), front, [back])
    assert not belongs((10, 10, 20, 8), back, [])


def test_plate_vote():
    v = Vote()
    v.add("GJ06AB1234", .8)
    assert not v.winner()["sure"]
    v.add("GJ06AB1284", .8)
    v.add("GJ06AB1234", .82)
    assert v.winner()["plate"] == "GJ06AB1234" and v.winner()["sure"]
    v = Vote()                                      # letters cut off must not win against the full plate
    for t in ("TS09UA26", "TS09UA26", "TS09UA2646"):
        v.add(t, .85)
    assert v.winner()["plate"] == "TS09UA2646"
    v = Vote(indian_only=True)
    v.add("KX58OAA", .99)
    assert v.winner() is None


def test_tracker_keeps_one_number():
    t = Tracker()
    assert {q.id for i in range(12) for q in t.update([Det("cow" if i % 3 else "horse", .9, [i * 12, 50, 80, 60])], i * .3, 640)[1]} == {1}
