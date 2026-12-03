"""v13 Pi modules: locked state, equipment watch, farm boundary, vehicle log, size-relative motion, occupancy learning, work activity, presets."""
import json, math, pathlib, sys, types
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import modules
from modules import occlearn
from modules.farm import FarmBoundaryModule
from modules.farmlogic import FarmEngine
from modules.locked import EquipmentWatchModule, LockedStateModule
from modules.lockwatch import LockWatch
from modules.motion_alert import MotionAlertModule
from modules.presets import apply_preset
from modules.tracker import Detection, Track
from modules.vehicle import VehicleLogModule
from modules.work import WorkActivityModule
from modules.workcycle import periodicity, resample
from modules.zones import OccupancyModule

ctx = types.SimpleNamespace(base=pathlib.Path("/tmp/pmc_v13test"), min_motion_area=1)
W, H = 1000, 800


def D(cls, x, y, w=100, h=80):
    return Detection(cls, 0.9, (x, y, w, h))


def jit(t, i):
    return ((round(t * 5) + i * 7) % 3 - 1) * 4


def frame(ts, dets=(), tracks=None, mask=None):
    return types.SimpleNamespace(ts=ts, size=(W, H), detections=list(dets), tracks=tracks or {}, motion_mask=mask, lores_size=(160, 120), image=None)


def run_locked(mod, scene, secs=40):
    ev, t = [], 0.0
    while t <= secs:
        ev += mod.process(frame(t, scene(t)))
        t += 0.2
    return ev


def base(t):
    return [D("car", 100 + jit(t, 1), 100 + jit(t, 2)), D("bottle", 400 + jit(t, 3), 300, 30, 60), D("chair", 600, 200 + jit(t, 5), 90, 120)]


def test_locked_state():
    ev = run_locked(LockedStateModule({}, ctx), base)
    assert [e.type for e in ev] == ["locked"] and "3 object" in ev[0].message, ev
    ev = run_locked(LockedStateModule({}, ctx), lambda t: base(t) if t < 5 else [D("bottle", 460, 300, 30, 60) if d.cls == "bottle" else d for d in base(t)])
    assert [e.type for e in ev if e.type != "locked"] == ["moved"] and ev[-1].severity == "alert"
    ev = run_locked(LockedStateModule({}, ctx), lambda t: base(t) if t < 5 else [d for d in base(t) if d.cls != "chair"])
    assert [e.type for e in ev if e.type != "locked"] == ["missing"]
    ev = run_locked(LockedStateModule({}, ctx), lambda t: base(t) if t < 5 else base(t) + [D("suitcase", 300, 400, 60, 50)])
    assert [e.type for e in ev if e.type != "locked"] == ["added"]
    ev = run_locked(LockedStateModule({}, ctx), lambda t: [D("truck" if int(t * 5) % 2 else "car", d.box[0], d.box[1]) if d.cls == "car" else d for d in base(t)])
    assert [e.type for e in ev] == ["locked"], "car/truck flicker must not alert"


def test_locked_people_soft():
    ev = run_locked(LockedStateModule({}, ctx), lambda t: base(t) + [D("person", 50, 300, 80, 200)])
    assert [e.type for e in ev] == ["locked"], "a person already there is not new"
    ev = run_locked(LockedStateModule({}, ctx), lambda t: base(t) + [D("person", 50, 300, 80, 200)] + ([D("person", 800, 350, 80, 200)] if t > 6 else []))
    assert [e.type for e in ev if e.type != "locked"] == ["added"]


def test_equipment_watch_ignores_new():
    ev = run_locked(EquipmentWatchModule({}, ctx), lambda t: [D("truck", 100, 100, 200, 120), D("person", 500, 300, 60, 160)] if t < 5 else [D("suitcase", 300, 400, 60, 50), D("person", 520, 300, 60, 160)])
    assert [e.type for e in ev] == ["locked", "missing"], ev


def test_farm_engine_and_module():
    z = [{"name": "B", "points": [[0.4, 0.4], [0.9, 0.4], [0.9, 0.9], [0.4, 0.9]]}]
    m = FarmBoundaryModule({"zones": z}, ctx)
    tr = {}
    ev = []
    for k, (x, y) in enumerate([(0.1, 0.5), (0.2, 0.5), (0.3, 0.5), (0.5, 0.6), (0.55, 0.6), (0.6, 0.6)]):
        t = Track(1, "cow", (int(x * W) - 50, int(y * H) - 100, 100, 100), 0.0, k * 0.15)
        tr = {1: t}
        ev += m.process(frame(k * 0.15, tracks=tr))
    assert len(ev) == 1 and ev[0].type == "cattle_entry" and ev[0].severity == "alert" and "Livestock entry" in ev[0].message, ev
    m2 = FarmBoundaryModule({"zones": z, "cattle_entry": False}, ctx)
    ev = []
    for k, (cls, x) in enumerate([("person", 0.1), ("person", 0.2), ("person", 0.5), ("person", 0.55), ("person", 0.6)]):
        ev += m2.process(frame(k * .15, tracks={2: Track(2, cls, (int(x * W) - 20, 300, 40, 160), 0.0, k * .15)}))
    assert [e.type for e in ev] == ["human_entry"]
    e = FarmEngine()
    out = []
    for k in range(7):                    # already inside at start -> no entry
        out += e.step(k * .15, [(1, "cow", 0.0, (0.6, 0.6))], z)[0]
    assert not out


def test_vehicle_log_directions():
    line = [[0.5, 0.0], [0.5, 1.0]]                                # vertical: a=(500,0) b=(500,800)
    def drive(direction, xs):
        m, ev, t = VehicleLogModule({"line": line, "direction": direction}, ctx), [], Track(1, "car", (0, 400, 100, 60), 0, 0)
        for k, x in enumerate(xs):
            t.box = (int(x * W) - 50, 400, 100, 60)
            ev += m.process(frame(k, tracks={1: t}))
        return m, ev
    m, ev = drive("both", [0.2, 0.4, 0.6, 0.8])
    assert len(ev) == 1 and ev[0].type in ("cross_a", "cross_b")
    first = ev[0].type
    m, ev = drive("both", [0.8, 0.6, 0.4, 0.2])
    assert len(ev) == 1 and ev[0].type != first, "opposite direction is the other letter"
    assert drive("a" if first == "cross_a" else "b", [0.2, 0.4, 0.6, 0.8])[1] and not drive("b" if first == "cross_a" else "a", [0.2, 0.4, 0.6, 0.8])[1]
    m, ev = drive("both", [0.2, 0.6, 0.2, 0.6])
    assert m.summary()["total"] == 3 and "total 3" in ev[-1].message


def test_motion_size_relative():
    def go(w, h, dx, who="all"):
        m, ev = MotionAlertModule({"multiplier": 1.0, "cooldown_seconds": 0, "who": who}, ctx), []
        t = Track(1, "person", (100, 100, w, h), 0, 0)
        for k in range(8):
            t.box = (100 + dx * k / 7, 100, w, h)
            t.history.append((k * 0.3, t.box[0] + w / 2, t.box[1] + h / 2, w, h))
            ev += m.process(frame(k * 0.3, tracks={1: t}))
        return ev
    assert go(40, 80, 50), "small object moved more than its width -> alert"
    assert not go(300, 500, 50), "big object moved a fraction of its size -> no alert"
    assert go(300, 500, 320), "big object moved its own width -> alert"
    assert not go(40, 80, 30), "0.75x width"


def test_occupancy_learning(tmp_path):
    f = tmp_path / "c.json"
    m = OccupancyModule({"corrections_file": str(f), "max_people": 3, "hold_seconds": 0}, ctx)
    tracks = {i: Track(i, "person", (i * 100, 100, 50, 150), 0, 0) for i in range(4)}
    m.process(frame(0, tracks=tracks))
    assert (m.raw, m.current) == (4, 4)
    occlearn.add(f, 4, 6); occlearn.add(f, 2, 3)
    m._checked = 0; m.process(frame(10, tracks=tracks))
    assert (m.raw, m.current) == (4, 6) and m.summary()["corrected"] == 6 and "learned" in m.summary()["correction"]
    assert json.loads(f.read_text())[0]["actual"] == 6
    assert occlearn.apply(5, occlearn.fit([{"raw": 3, "actual": 5}, {"raw": 5, "actual": 7}, {"raw": 1, "actual": 3}])) == 7


def test_periodicity_and_work():
    rng = np.random.default_rng(1)
    for p in (0.8, 1.5, 2.5):
        s = np.sin(2 * np.pi * np.arange(150) * 0.1 / p) + 0.15 * rng.standard_normal(150)
        r = periodicity(s)
        assert r and abs(r["period"] - p) < 0.15 * p, (p, r)
    assert periodicity(rng.random(150)) is None
    # a person digging: box height oscillates every 2 s -> work in progress, ~30 actions/min
    m = WorkActivityModule({"summary_seconds": 15}, ctx)
    t = Track(1, "person", (300, 200, 80, 200), 0, 0)
    ev = []
    for k in range(260):                                          # 26 s at 10 Hz
        ts = k * 0.1
        h = 200 + 40 * math.sin(2 * math.pi * ts / 2.0)
        t.box = (300, 400 - h, 80, h)
        t.history.append((ts, 340, 400 - h / 2, 80, h)); t.last_seen = ts
        ev += m.process(frame(ts, tracks={1: t}))
    assert ev and ev[0].type == "work_started", ev
    assert "repeated actions/min, 1 person" in ev[0].message and 22 <= m.rate <= 38, (m.rate, ev[0].message)
    assert any(e.type == "work_summary" for e in ev)
    standing = Track(2, "person", (300, 200, 80, 200), 0, 0); m2 = WorkActivityModule({}, ctx); ev2 = []
    for k in range(260):
        standing.history.append((k * .1, 340, 300, 80, 200)); ev2 += m2.process(frame(k * .1, tracks={2: standing}))
    assert not ev2, "a person standing still is not work"


def test_registry_and_presets():
    assert "fire_smoke" not in modules.REGISTRY and "after_hours" not in modules.REGISTRY
    for n in ("locked_state", "equipment_watch", "farm_boundary", "vehicle_log", "work_activity"):
        assert n in modules.REGISTRY
    c = apply_preset({"preset": "farm_monitor", "modules": {"farm_boundary": {"enabled": False, "cattle_entry": False}}})
    on = sorted(k for k, v in c["modules"].items() if v.get("enabled"))
    assert on == ["equipment_watch", "farm_boundary", "tamper", "work_activity"] and c["modules"]["farm_boundary"]["cattle_entry"] is False
    loaded = modules.load_modules(c["modules"], ctx)
    assert sorted(m.name for m in loaded) == on
