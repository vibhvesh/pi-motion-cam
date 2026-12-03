"""Playwright + REAL Chrome + REAL COCO-SSD: v13/v14 web app end-to-end. Every module takes a video FILE through the same pipeline.
Synthetic clips (tests/make_synth_clips.py) have known ground truth; real clips come from /workspace/pi-vision-data/clips (informational rows).
  python tests/test_web_v13.py [--only id,id] [--url https://vibhvesh.github.io/pi-motion-cam/] [--workers 5]
Screenshots (phone 412x915 + desktop) -> $PMC_SHOTS/farm/ (default /workspace/pi-motion-cam-shots)."""
import argparse, functools, http.server, json, os, socketserver, subprocess, sys, threading, time, collections
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHOTS = Path(os.environ.get("PMC_SHOTS", "/workspace/pi-motion-cam-shots")) / "farm"
CLIPS = Path(os.environ.get("PMC_SYNTH", "/tmp/pmc_clips"))
DATA = Path("/workspace/pi-vision-data/clips")
CHROME = os.environ.get("PMC_CHROME", "/usr/bin/google-chrome")
UA = "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Mobile Safari/537.36"
VIEWS = {"phone": dict(viewport={"width": 412, "height": 915}, device_scale_factor=2, is_mobile=True, has_touch=True, user_agent=UA),
         "desktop": dict(viewport={"width": 1280, "height": 900})}
RIGHT = [[0.55, 0.3], [1, 0.3], [1, 1], [0.55, 1]]
LOW = [[0, 0.5], [1, 0.5], [1, 1], [0, 1]]
COW = ["cow", "horse", "sheep"]          # the lite detector relabels one animal cow/horse/sheep from frame to frame
R = lambda k, **kw: dict(k=k, **kw)

def case(id, clip, seed, rules=(), view="phone", shot_on=None, info=False, flow=None, extras=None, tab=False):
    return dict(id=id, clip=str(clip), seed=seed, rules=list(rules), view=view, shot_on=shot_on, info=info, flow=flow, extras=extras or {}, tab=tab)

CASES = [
    # ---- farm boundary (the t15u request) ----
    case("farm_cow_cross_phone", CLIPS / "cow_cross.mp4", {"farm": dict(zones=[dict(name="Boundary 1", points=RIGHT)], cooldown=0)}, [R("farm:cattle_entry", eq=1), R("farm:human_entry", eq=0)], shot_on="farm:cattle_entry", tab=True),
    case("farm_cow_twice_desktop", CLIPS / "cow_twice.mp4", {"farm": dict(zones=[dict(name="Boundary 1", points=RIGHT)], cooldown=0)}, [R("farm:cattle_entry", eq=2)], view="desktop", shot_on="farm:cattle_entry"),
    case("farm_cattle_toggle_off", CLIPS / "cow_cross.mp4", {"farm": dict(zones=[dict(name="Boundary 1", points=RIGHT)], cattleEntry=False, cooldown=0)}, [R("farm:cattle_entry", eq=0)]),
    case("farm_touch_draw_phone", CLIPS / "cow_cross.mp4", {}, [R("farm:cattle_entry", eq=1)], flow="touch_draw", shot_on="farm:cattle_entry"),
    case("farm_real_herding", DATA / "farm/farm_2_herding.mp4", {"farm": dict(zones=[dict(name="Boundary 1", points=LOW)], cooldown=5)}, [R("farm:cattle_entry", min=3), R("farm:human_entry", min=1)], shot_on="farm:cattle_entry", tab=True),
    case("farm_real_black_herd", DATA / "farm/farm_7_domestic.mp4", {"farm": dict(zones=[dict(name="Boundary 1", points=LOW)], cooldown=5)}, info=True),
    case("farm_real_people", DATA / "perimeter/perimeter_01_xvDXPIF8Zsk.mp4", {"farm": dict(zones=[dict(name="Boundary 1", points=LOW)], cooldown=5)}, info=True),
    case("farm_real_thermal_night", DATA / "perimeter/perimeter_03_cofSrkP44nE.mp4", {"farm": dict(zones=[dict(name="Boundary 1", points=LOW)], cooldown=5)}, info=True),
    case("farm_real_night_road_cow", DATA / "farm/farm_1_cattle_grid.mp4", {"farm": dict(zones=[dict(name="Boundary 1", points=[[0.4, 0.3], [1, 0.3], [1, 1], [0.4, 1]])], cooldown=5)}, info=True),
    case("farm_real_deer_night", DATA / "perimeter/perimeter_05_tS9nAnDKkp0.mp4", {"farm": dict(zones=[dict(name="Boundary 1", points=LOW)], cooldown=5)}, info=True),
    # ---- every module takes a file ----
    case("mod_motion_moving", CLIPS / "cow_cross.mp4", {"motion": dict(cooldown=3)}, [R("motion:motion", min=1)]),
    case("mod_motion_still", CLIPS / "work_still.mp4", {"motion": dict(cooldown=3)}, [R("motion:motion", eq=0)]),
    case("mod_counter", CLIPS / "cow_cross.mp4", {"counter": dict(line=[[0.5, 0.05], [0.5, 0.95]], classes=COW, telegram=False)}, [R(["counter:in", "counter:out"], eq=1)]),
    case("mod_zone", CLIPS / "cow_cross.mp4", {"zone": dict(zones=[dict(name="z", points=RIGHT)], classes=COW, cooldown=0)}, [R("zone:intrusion", eq=1)]),
    case("mod_perimeter", CLIPS / "cow_cross.mp4", {"perimeter": dict(line=[[0.5, 0], [0.5, 1]], classes=COW, zones=[])}, [R("perimeter:tripwire", min=1)]),
    case("mod_animal", CLIPS / "cow_cross.mp4", {"animal": dict()}, [R("animal:cow", min=0), R(["animal:cow", "animal:horse", "animal:sheep"], min=1)]),
    case("mod_loiter", CLIPS / "work_still.mp4", {"loiter": dict(maxSec=5, cooldown=0)}, [R("loiter:loitering", min=1)]),
    case("mod_occupancy", CLIPS / "work_still.mp4", {"occupancy": dict(max=1, holdSec=1)}, [R("occupancy:over_limit", eq=1)]),
    case("mod_occupancy_correct_phone", CLIPS / "work_still.mp4", {"occupancy": dict(max=99)}, [], flow="occ_correct"),
    case("mod_vehicle_both", DATA / "traffic/traffic_md355.mp4", {"vehicle": dict(line=[[0.5, 0.22], [0.5, 0.7]], dir="both", cooldown=0)}, [R(["vehicle:dir_a", "vehicle:dir_b"], min=2)], shot_on="vehicle:", tab=True),
    case("mod_vehicle_one_way_a", DATA / "traffic/traffic_md355.mp4", {"vehicle": dict(line=[[0.5, 0.22], [0.5, 0.7]], dir="pos", cooldown=0)}, [R("vehicle:dir_b", eq=0)]),
    case("mod_vehicle_one_way_b", DATA / "traffic/traffic_md355.mp4", {"vehicle": dict(line=[[0.5, 0.22], [0.5, 0.7]], dir="neg", cooldown=0)}, [R("vehicle:dir_a", eq=0)]),
    case("mod_locked_moved", CLIPS / "lock_moved.mp4", {"locked": dict(intervalSec=3)}, [R("locked:locked", eq=1), R("locked:moved", min=1), R("locked:missing", eq=0)], shot_on="locked:moved", tab=True),
    case("mod_locked_missing", CLIPS / "lock_missing.mp4", {"locked": dict(intervalSec=3)}, [R("locked:missing", min=1), R("locked:moved", eq=0)], shot_on="locked:missing"),
    case("mod_locked_added", CLIPS / "lock_added.mp4", {"locked": dict(intervalSec=3)}, [R("locked:added", min=1), R("locked:moved", eq=0), R("locked:missing", eq=0)], shot_on="locked:added"),
    case("mod_locked_quiet", CLIPS / "work_still.mp4", {"locked": dict(intervalSec=3)}, [R("locked:moved", eq=0), R("locked:missing", eq=0), R("locked:added", eq=0)]),
    case("mod_locked_anon_phone", CLIPS / "lock_anon.mp4", {"locked": dict(intervalSec=3, anon=True)}, [R("locked:moved", min=1), R("locked:missing", min=1)], shot_on="locked:moved", view="phone", tab=True, extras={"anon_msgs": "JSON.parse(localStorage.sc_events||'[]').filter(e=>e.module==='locked'&&/^Obj \\d/.test(e.msg)).map(e=>e.msg)"}),
    case("mod_equipment_moved", CLIPS / "lock_moved.mp4", {"equipment": dict(intervalSec=3, classes=["cow", "horse", "sheep"])}, [R("equipment:moved", min=1)], shot_on="equipment:moved"),
    case("mod_equipment_missing", CLIPS / "lock_missing.mp4", {"equipment": dict(intervalSec=3, classes=["cow", "horse", "sheep"])}, [R("equipment:missing", min=1)]),
    case("mod_equipment_ignores_new", CLIPS / "lock_added.mp4", {"equipment": dict(intervalSec=3, classes=["cow", "horse", "sheep"])}, [R("equipment:added", eq=0), R("equipment:moved", eq=0), R("equipment:missing", eq=0)]),
    case("mod_work_bob", CLIPS / "work_bob.mp4", {"work": dict(summarySec=15)}, [R("work:work_started", eq=1)], shot_on="work:work_started", extras={"rate": "SC.modules.find(m=>m.id==='work').rate", "people": "SC.modules.find(m=>m.id==='work').people"}, tab=True),
    case("mod_work_still", CLIPS / "work_still.mp4", {"work": dict()}, [R("work:work_started", eq=0)]),
    case("mod_tamper_real", DATA / "tamper/tamper_01_FetFl09y3Qg.mp4", {"tamper": dict()}, info=True),
    case("mod_plates_real", DATA / "plates/plates_03_dP1UQ59d0Vw.mp4", {"plates": dict()}, info=True),
    case("mod_attendance_runs", CLIPS / "work_bob.mp4", {"attendance": dict()}, info=True),
    case("mod_fall_real", DATA / "fall/fall_01_WS0iRxIGG34.mp4", {"fall": dict()}, info=True),
    case("mod_fight_real", DATA / "fight/fight_02_UHH88BZ0-no.mp4", {"fight": dict()}, info=True),
    case("presets_phone", None, {}, [], flow="presets"),
]

def serve():
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    h = functools.partial(Q, directory=str(ROOT / "docs"))
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), h); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

def seed_script(seed):
    base = {"motion": dict(enabled=False), "tamper": dict(enabled=False), "counter": dict(enabled=False)}
    for k, v in seed.items(): base[k] = dict(v, enabled=True, telegram=False)
    return "if(!sessionStorage.s){" + "".join(f"localStorage.setItem({json.dumps('mod_' + k)},{json.dumps(json.dumps(v))});" for k, v in base.items()) + "sessionStorage.s=1}"

EV = "JSON.parse(localStorage.sc_events||'[]').filter(e=>String(e.src).startsWith('file')).map(e=>({m:e.module,t:e.type,msg:e.msg,thumb:!!e.thumb}))"

def run_case(c, url):
    from playwright.sync_api import sync_playwright
    out = dict(id=c["id"], ok=True, notes=[], counts={}, shots=[], errs=[], t=0)
    t0 = time.time(); SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--autoplay-policy=no-user-gesture-required"])
        ctx = b.new_context(**VIEWS[c["view"]]); pg = ctx.new_page()
        pg.on("pageerror", lambda e: out["errs"].append(str(e))); pg.on("console", lambda m: m.type == "error" and "favicon" not in m.text and out["errs"].append(m.text))
        pg.add_init_script(seed_script(c["seed"])); pg.goto(url); pg.wait_for_timeout(800)
        shot = lambda name: (pg.screenshot(path=str(SHOTS / f"{c['id']}_{name}.png")), out["shots"].append(f"{c['id']}_{name}.png"))
        try:
            if c["flow"] == "presets": flow_presets(pg, out, shot)
            elif c["flow"] == "touch_draw": flow_touch(pg, c, out, shot)
            elif c["flow"] == "occ_correct": flow_occ(pg, c, out, shot, url)
            else: play(pg, c, out, shot)
        except Exception as e:
            out["ok"] = False; out["notes"].append("EXCEPTION " + repr(e)[:300])
        if out["errs"]: out["ok"] = False; out["notes"].append("page errors: " + "; ".join(out["errs"])[:300])
        b.close()
    out["t"] = round(time.time() - t0); return out

def finish_wait(pg, c, out, shot, timeout=240):
    shot_on, shot_done = c.get("shot_on"), False; end = time.time() + timeout
    while time.time() < end:
        evs = pg.evaluate(EV)
        if shot_on and not shot_done and any((e["m"] + ":" + e["t"]).startswith(shot_on) for e in evs):
            shot_done = True; shot("alert")
        if pg.evaluate("!!document.querySelector('#fileResults h4')"): break
        pg.wait_for_timeout(150)
    else: out["ok"] = False; out["notes"].append("timeout waiting for the video to finish")
    return pg.evaluate(EV), shot_done

def judge(c, out, evs):
    cnt = collections.Counter(e["m"] + ":" + e["t"] for e in evs); out["counts"] = dict(cnt)
    for r in c["rules"]:
        keys = r["k"] if isinstance(r["k"], list) else [r["k"]]; n = sum(v for k, v in cnt.items() if any(k == kk or (kk.endswith(":") and k.startswith(kk)) for kk in keys))
        good = (("eq" not in r or n == r["eq"]) and ("min" not in r or n >= r["min"]) and ("max" not in r or n <= r["max"]))
        if not good: out["ok"] = False; out["notes"].append(f"{r['k']} = {n}, wanted {({k: v for k, v in r.items() if k != 'k'})}")
    for e in evs:
        if e["m"] in c["seed"] and not e["thumb"]: out["ok"] = False; out["notes"].append("event without snapshot: " + e["t"]); break

def play(pg, c, out, shot):
    pg.set_input_files("#testFile", c["clip"])
    evs, shot_done = finish_wait(pg, c, out, shot)
    for name, js in c["extras"].items(): out.setdefault("extra", {})[name] = pg.evaluate(js)
    if c["id"] == "mod_locked_anon_phone":
        msgs = (out.get("extra") or {}).get("anon_msgs") or []
        if not any(str(m).endswith("moved") for m in msgs) or not any(str(m).endswith("missing") for m in msgs):
            out["ok"] = False; out["notes"].append("Obj moved/missing messages: " + repr(msgs))
    if c["id"] == "mod_work_bob":
        import re
        first = next((e["msg"] for e in evs if e["t"] == "work_started"), ""); m = re.search(r"~(\d+) repeated", first)
        if not (m and 20 <= int(m.group(1)) <= 40 and "people" in first): out["ok"] = False; out["notes"].append(f"rate in first message wrong: {first!r}")
    judge(c, out, evs)
    if c["info"]: out["ok"] = not out["errs"]
    if not shot_done and (evs or c["shot_on"]): shot("final")
    if c["tab"] and evs:
        pg.click("[data-tab=tabEvents]"); pg.wait_for_timeout(500); shot("events"); pg.click("[data-tab=tabModules]")
    out["events"] = [e["msg"] for e in evs][:12]
    return evs

def flow_presets(pg, out, shot):
    want = {"farm": {"farm", "equipment", "work", "tamper"}, "home": {"zone", "locked", "loiter", "motion", "tamper"}, "shop": {"counter", "occupancy", "loiter", "fall", "fight", "tamper"}, "traffic": {"vehicle", "plates", "tamper"}}
    for k, w in want.items():
        pg.select_option("#presetSel", k); pg.wait_for_timeout(300)
        on = set(pg.evaluate("SC.modules.filter(m=>m.cfg.enabled).map(m=>m.id)")); vis = set(pg.evaluate("[...document.querySelectorAll('details.mod')].filter(e=>!e.hidden).map(e=>e.id.slice(4))"))
        if on != w or vis != w: out["ok"] = False; out["notes"].append(f"preset {k}: on={sorted(on)} visible={sorted(vis)} want={sorted(w)}")
        if k == "farm": shot("farm_package")
    pg.select_option("#presetSel", "all"); pg.wait_for_timeout(300)
    ids = pg.evaluate("SC.modules.map(m=>m.id)")
    if "fire" in ids or "afterhours" in ids or pg.evaluate("!!document.getElementById('mod_fire') || !!document.getElementById('mod_afterhours')"): out["ok"] = False; out["notes"].append("fire / afterhours still present")
    for need in ("locked", "equipment", "vehicle", "farm", "work", "occupancy", "motion"):
        if need not in ids: out["ok"] = False; out["notes"].append("missing module " + need)
    pg.select_option("#presetSel", "farm"); pg.click("[data-tab=tabSettings]"); pg.wait_for_timeout(300)
    if not (pg.is_visible("#gFarmCattle") and pg.is_visible("#gFarmHuman")): out["ok"] = False; out["notes"].append("farm toggles missing in Settings")
    pg.click("#gFarmCattle"); off = pg.evaluate("SC.modules.find(m=>m.id==='farm').cfg.cattleEntry")
    pg.click("[data-tab=tabModules]"); card = pg.evaluate("document.getElementById('f_farm_cattleEntry').checked")
    if off is not False or card is not False: out["ok"] = False; out["notes"].append(f"settings toggle not synced: cfg={off} card={card}")
    shot("settings_toggles")

def flow_touch(pg, c, out, shot):
    pg.select_option("#presetSel", "farm")
    pg.set_input_files("#testFile", c["clip"])
    pg.wait_for_function("SC.S.running && SC.S.source.startsWith('file')", timeout=120000); pg.wait_for_timeout(2500)
    if not pg.evaluate("document.getElementById('video').paused"): out["ok"] = False; out["notes"].append("video did not pause on frame 1 (no boundary yet)")
    (pg.evaluate("document.getElementById('mod_farm').open") or pg.click("#mod_farm summary")); pg.wait_for_selector("#mod_farm [data-g=zone]"); pg.click("#mod_farm [data-g=zone]"); pg.wait_for_timeout(400)
    box = pg.evaluate("(()=>{const r=document.getElementById('overlay').getBoundingClientRect();return [r.left,r.top,r.width,r.height]})()")
    if not pg.is_visible("#editBar"): out["ok"] = False; out["notes"].append("edit bar not visible")
    def tap(nx, ny):   # normalised in the video frame (object-fit: contain)
        W, H = pg.evaluate("[SC.S.W, SC.S.H]"); sc = min(box[2] / W, box[3] / H); ox = box[0] + (box[2] - W * sc) / 2; oy = box[1] + (box[3] - H * sc) / 2
        pg.touchscreen.tap(ox + nx * W * sc, oy + ny * H * sc); pg.wait_for_timeout(250)
    for nx, ny in [(0.56, 0.3), (0.99, 0.3), (0.99, 0.98)]: tap(nx, ny)
    shot("drawing")
    tap(0.56, 0.98); tap(0.56, 0.3)           # 4th corner, then tap the first dot (closes the polygon)
    pg.wait_for_timeout(500)
    z = pg.evaluate("SC.modules.find(m=>m.id==='farm').cfg.zones")
    if len(z) != 1 or len(z[0]["points"]) != 4: out["ok"] = False; out["notes"].append(f"zone not drawn by touch: {z}")
    if pg.is_visible("#editBar"): out["ok"] = False; out["notes"].append("edit bar still open after closing the polygon")
    pg.evaluate("SC.modules.find(m=>m.id==='farm').cfg.cooldown=0"); shot("boundary_set")
    pg.click("#vidPlay")
    evs, shot_done = finish_wait(pg, c, out, shot); judge(c, out, evs)
    out["events"] = [e["msg"] for e in evs][:6]

def flow_occ(pg, c, out, shot, url):
    pg.select_option("#presetSel", "shop"); pg.click("#mod_occupancy summary")
    pg.set_input_files("#testFile", c["clip"])
    pg.wait_for_function("SC.modules.find(m=>m.id==='occupancy').raw > 0", timeout=120000); pg.wait_for_timeout(1500)
    raw = pg.evaluate("SC.modules.find(m=>m.id==='occupancy').raw")
    pg.fill("#mp_occupancy [data-actual]", str(raw + 2)); pg.click("#mp_occupancy [data-save]"); pg.wait_for_timeout(1800)
    cor = pg.evaluate("SC.modules.find(m=>m.id==='occupancy').now"); raw2 = pg.evaluate("SC.modules.find(m=>m.id==='occupancy').raw")
    shown = pg.inner_text("#mp_occupancy .occnums").replace("\n", " ")
    out["notes"].append(f"raw {raw} -> typed {raw + 2} -> raw now {raw2}, corrected {cor}; panel: {shown}")
    if cor != raw2 + 2 and not (raw2 != raw and cor > raw2): out["ok"] = False; out["notes"].append("corrected count did not follow the correction")
    n = pg.evaluate("JSON.parse(localStorage.occ_corrections).length")
    if n != 1: out["ok"] = False; out["notes"].append(f"corrections stored: {n}")
    shot("corrected")
    pg.reload(); pg.wait_for_timeout(1000)
    if pg.evaluate("SC.modules.find(m=>m.id==='occupancy').model.n") != 1 or "learned" not in pg.evaluate("SOcc.describe(SC.modules.find(m=>m.id==='occupancy').model)"): out["ok"] = False; out["notes"].append("correction not remembered after reload")

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--only"); ap.add_argument("--url"); ap.add_argument("--workers", type=int, default=5); a = ap.parse_args()
    if not CLIPS.exists() or not (CLIPS / "work_bob.mp4").exists() or not (CLIPS / "lock_anon.mp4").exists(): subprocess.run([sys.executable, str(ROOT / "tests/make_synth_clips.py"), str(CLIPS)], check=True)
    srv = serve(); url = a.url or f"http://127.0.0.1:{srv.server_address[1]}/index.html"
    todo = [c for c in CASES if not a.only or c["id"] in a.only.split(",") or any(c["id"].startswith(o) for o in a.only.split(","))]
    todo = [c for c in todo if c["clip"] == "None" or Path(c["clip"]).exists() or print("SKIP (clip missing):", c["id"])]
    res = []
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for r in ex.map(functools.partial(run_case, url=url), todo): res.append(r); print(("PASS " if r["ok"] else "FAIL ") + r["id"].ljust(32), f"{r['t']:>3}s", json.dumps(r["counts"]), "|", "; ".join(r["notes"])[:300], flush=True)
    (SHOTS / "results.json").write_text(json.dumps(res, indent=1))
    bad = [r["id"] for r in res if not r["ok"]]; print(f"\n{len(res) - len(bad)}/{len(res)} passed", "FAILED: " + ", ".join(bad) if bad else ""); sys.exit(1 if bad else 0)

if __name__ == "__main__": main()
