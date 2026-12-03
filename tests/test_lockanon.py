"""Unit tests for modules/lockanon.py (unnamed Obj 1, Obj 2, … locker)."""
import pathlib, sys
import numpy as np
import cv2
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from modules.lockanon import LockAnon, find_regions


def gray(W=640, H=360, bg=200):
    return np.full((H, W), bg, np.uint8)


def rect(g, x, y, w, h, v=30):
    g[y:y + h, x:x + w] = v


def circle(g, cx, cy, r, v=80):
    cv2.circle(g, (cx, cy), r, int(v), -1)


def scene(shift_pen=0, coin=True, light=0):
    g = gray(bg=200 + light)
    rect(g, 120 + shift_pen, 140, 14, 110, 30 + light)
    if coin:
        circle(g, 480, 200, 18, 90 + light)
    return g


def test_finds_pen_and_coin():
    found = find_regions(scene())
    assert len(found) == 2, found
    assert found[0]["cls"] == "Obj 1" and found[1]["cls"] == "Obj 2"
    assert found[0]["box"][2] < 40 and found[0]["box"][3] > 80, found[0]
    assert abs(found[1]["box"][0] + found[1]["box"][2] / 2 - 480) < 12, found[1]


def test_filters_speck_huge_and_coco():
    g = gray(); rect(g, 20, 20, 3, 3, 0)
    assert find_regions(g) == []
    g = gray(); rect(g, 10, 10, 500, 300, 0)
    assert find_regions(g) == []
    found = find_regions(scene(), coco_boxes=[[100, 120, 50, 150]])
    assert len(found) == 1 and abs(found[0]["box"][0] + found[0]["box"][2] / 2 - 480) < 12


def test_lighting_move_missing_no_spam():
    e = LockAnon()
    base = scene()
    assert len(e.lock(base)) == 2
    r = e.check(base)
    assert r["ok"] == 2 and not r["moved"] and not r["missing"]
    r = e.check(scene(0, True, 25))
    assert r["ok"] == 2 and not r["moved"] and not r["missing"], r
    r = e.check(scene(200, False))
    assert [x["obj"]["cls"] for x in r["moved"]] == ["Obj 1"] and [x["obj"]["cls"] for x in r["missing"]] == ["Obj 2"], r
    r = e.check(scene(200, False))
    assert not r["moved"] and not r["missing"]
    assert e.check(base)["ok"] == 2
    r = e.check(scene(200, False))
    assert len(r["moved"]) == 1 and len(r["missing"]) == 1


def test_merge_and_cap():
    g = gray(); rect(g, 200, 100, 40, 80, 20); rect(g, 230, 120, 40, 80, 20)
    assert len(find_regions(g)) == 1
    g = gray(800, 600)
    for i in range(40):
        rect(g, 20 + (i % 8) * 90, 20 + i // 8 * 90, 50, 50, 20)
    assert len(find_regions(g)) == 30


def test_locked_module_anon_images():
    """LockedStateModule on real frames: a pen-sized bar moves, a coin-sized disc is removed."""
    import types
    from modules.locked import LockedStateModule
    ctx = types.SimpleNamespace(base=pathlib.Path("/tmp/pmc_anon"), min_motion_area=1)
    m = LockedStateModule({"interval_seconds": 3, "anon": True}, ctx)

    def img(shift=0, coin=True, light=0):
        g = scene(shift, coin, light)
        return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)

    ev, ts = [], 0.0
    while ts <= 20:
        shifted, coin = (200, False) if ts >= 8 else (0, True)
        im = img(shifted, coin)
        H, W = im.shape[:2]
        f = types.SimpleNamespace(ts=ts, size=(W, H), detections=[], tracks={}, motion_mask=None, lores_size=(160, 120), image=im)
        ev += m.process(f)
        ts += 0.2
    types_ = [e.type for e in ev]
    msgs = [e.message for e in ev]
    assert "locked" in types_ and any("Obj" in m for m in msgs if "Locked" in m), msgs
    assert any(e.type == "moved" and e.message.startswith("Obj") and e.message.endswith("moved") for e in ev), msgs
    assert any(e.type == "missing" and e.message.startswith("Obj") and e.message.endswith("missing") for e in ev), msgs


def test_equipment_watch_skips_anon():
    import types
    from modules.locked import EquipmentWatchModule
    ctx = types.SimpleNamespace(base=pathlib.Path("/tmp/pmc_anon"), min_motion_area=1)
    m = EquipmentWatchModule({"interval_seconds": 3}, ctx)
    im = cv2.cvtColor(scene(), cv2.COLOR_GRAY2BGR)
    H, W = im.shape[:2]
    ev = []
    for ts in [i * 0.2 for i in range(80)]:
        ev += m.process(types.SimpleNamespace(ts=ts, size=(W, H), detections=[], tracks={}, motion_mask=None, lores_size=(160, 120), image=im))
    assert m.anon.objects == []
    assert all("Obj" not in e.message for e in ev)
