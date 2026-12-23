"""Dashboard in a real browser (phone size) with the camera program running on a table picture. By hand:
  python tests/test_dashboard_browser.py [screenshot folder]      env PMC_PY = python with OpenCV / ONNX Runtime"""
import os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
FAKE = (ROOT / "tests/test_camera_service.py").read_text().split("FAKE = '''")[1].split("'''")[0] % str(ROOT / "tests/samples/gen_table.jpg")
PY, SHOTS, tmp = os.environ.get("PMC_PY", sys.executable), Path(sys.argv[1]) if len(sys.argv) > 1 else None, Path(tempfile.mkdtemp())
(tmp / "picamera2").mkdir(); (tmp / "picamera2/__init__.py").write_text(FAKE)
text = (ROOT / "config.yaml").read_text().replace("/dev/shm/pi-motion-cam", str(tmp / "live")).replace("events_dir: events", f"events_dir: {tmp}/events").replace("snapshot_dir: captures", f"snapshot_dir: {tmp}/captures")
(tmp / "config.yaml").write_text(text)
env = {**os.environ, "PYTHONPATH": str(tmp), "PMC_CONFIG": str(tmp / "config.yaml"), "PMC_BASE": str(tmp), "PMC_TEST_DIR": str(tmp / "tests")}
procs = [subprocess.Popen([PY, "main.py"], cwd=ROOT, env=env, stdout=open(tmp / "cam.log", "w"), stderr=subprocess.STDOUT), subprocess.Popen([PY, "-m", "webui.server", "--host", "127.0.0.1", "--port", "8097"], cwd=ROOT, env=env, stdout=open(tmp / "web.log", "w"), stderr=subprocess.STDOUT)]
try:
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("PMC_CHROME", "/usr/bin/google-chrome")); pg = b.new_page(viewport={"width": 412, "height": 915}, has_touch=True, is_mobile=True, device_scale_factor=2)
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("response", lambda r: r.status >= 400 and errs.append(f"{r.status} {r.url}"))
        for _ in range(50):
            try: pg.goto("http://127.0.0.1:8097/"); break
            except Exception: time.sleep(.3)
        tab = lambda t: pg.click(f"[data-t={t}]"); wait = lambda js, s=40: pg.wait_for_function(js, timeout=s * 1000)
        def shot(n): SHOTS and pg.screenshot(path=str(SHOTS / f"pi_dashboard_{n}.png"))
        wait("document.getElementById('svc').textContent === 'Camera running'")
        tab("features"); wait("document.querySelectorAll('.feature').length === 4"); pg.click("[data-f=theft] [data-on]"); time.sleep(.5); shot("features")
        tab("live"); wait("document.querySelectorAll('#theftItems img').length >= 8"); wait("[...document.querySelectorAll('#theftItems img')].every(i => i.naturalWidth > 0)"); time.sleep(.5); shot("theft")
        tab("draw"); wait("document.getElementById('snap').naturalWidth > 0"); pg.select_option("#drawMod", "theft"); box = pg.locator("#drawCv").bounding_box()
        for x, y in ((.45, .82), (.56, .96)): pg.touchscreen.tap(box["x"] + box["width"] * x, box["y"] + box["height"] * y)
        pg.fill("#zoneName", "My corner"); pg.click("#drawSave"); wait("document.getElementById('geomList').textContent.includes('My corner')")
        pg.select_option("#drawMod", "farm")
        for x, y in ((.2, .2), (.8, .2), (.8, .8)): pg.touchscreen.tap(box["x"] + box["width"] * x, box["y"] + box["height"] * y)
        pg.click("#drawSave"); wait("document.getElementById('geomList').textContent.includes('Zone 1')"); shot("zones")
        tab("live"); wait("document.getElementById('theftItems').textContent.includes('My corner')")
        tab("events"); wait("document.querySelectorAll('.ev').length >= 2"); shot("events")
        tab("test"); wait("document.querySelectorAll('#sSample option').length > 3"); pg.select_option("#tFeature", "work"); pg.set_input_files("#tFile", str(ROOT / "tests/samples/people.mp4")); pg.click("#tRun"); wait("document.getElementById('tProg').textContent === 'Finished' && document.querySelector('#tRes h3')", 90)
        tab("settings"); wait("document.getElementById('camSrc').value === 'picamera'"); wait("document.querySelectorAll('#sys div').length >= 5")
        for t in ("live", "features", "draw", "events", "test", "settings"): tab(t); assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), t
        assert not errs, errs; b.close(); print("dashboard browser test PASS")
finally:
    for q in procs: q.terminate(); q.wait(20)
    log = (tmp / "cam.log").read_text(); assert "Traceback" not in log, log[-2000:]
    shutil.rmtree(tmp, ignore_errors=True)
