"""Browser test of the web app: all four features, on a phone (412x915, touch) and on a desktop.
  python tests/make_synth_clips.py /tmp/pmc_clips        (first, makes the clips)
  python tests/test_web_app.py [farm theft work plates sources layout]
env: PMC_WEB_URL=https://vibhvesh.github.io/pi-motion-cam/ tests the live site · PMC_SHOTS=DIR saves screenshots · PMC_ONLY=phone|desktop
     PMC_CHROME=/usr/bin/google-chrome (needs H.264)"""
import functools, http.server, os, sys, threading, time
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parent.parent; CLIPS = Path("/tmp/pmc_clips"); SHOTS = os.environ.get("PMC_SHOTS")
REAL = Path("/workspace/pi-vision-data/clips/plates/plates_01_dyf5c1iX5Xc.mp4")
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(ROOT / "docs"))); threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = os.environ.get("PMC_WEB_URL") or f"http://127.0.0.1:{srv.server_port}/"

class App:
    def __init__(self, br, phone, query=""):
        self.phone = phone; self.errs = []
        self.ctx = br.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=2, has_touch=True, is_mobile=True) if phone else br.new_context(viewport={"width": 1366, "height": 860})
        self.ctx.grant_permissions(["camera"]); pg = self.pg = self.ctx.new_page()
        pg.on("pageerror", lambda e: self.errs.append("page error " + str(e))); pg.on("console", lambda m: m.type == "error" and self.errs.append(m.text)); pg.on("response", lambda r: r.status >= 400 and self.errs.append(f"{r.status} {r.url}"))
        pg.goto(URL + query); pg.wait_for_function("UI.ready"); assert pg.text_content("#ver") == "v15"
    def js(self, x): return self.pg.evaluate(x)
    def tap(self, sel): self.pg.tap(sel) if self.phone else self.pg.click(sel)
    def at(self, x, y):   # a point of the picture (0..1) on the screen
        b = self.pg.locator("#stage").bounding_box(); return b["x"] + b["width"] * x, b["y"] + b["height"] * y
    def touch(self, x, y): self.pg.touchscreen.tap(*self.at(x, y)) if self.phone else self.pg.mouse.click(*self.at(x, y))
    def drag(self, a, b):
        p, q = self.at(*a), self.at(*b)
        if not self.phone: m = self.pg.mouse; m.move(*p); m.down(); m.move(*q, steps=6); m.up(); return
        c = self.ctx.new_cdp_session(self.pg); send = lambda t, xy: c.send("Input.dispatchTouchEvent", {"type": t, "touchPoints": [{"x": xy[0], "y": xy[1]}] if xy else []})
        send("touchStart", p)
        for i in range(1, 7): send("touchMove", [p[k] + (q[k] - p[k]) * i / 6 for k in (0, 1)])
        send("touchEnd", None)
    def feature(self, f): self.tap(f"[data-f={f}]"); assert self.js("SC.active().id") == f
    def open(self, clip): self.pg.set_input_files("#testFile", str(clip)); self.pg.wait_for_function("SC.S.running && SC.S.dets.t !== 0", timeout=120000)
    def wait(self, js, secs): self.pg.wait_for_function(js, timeout=secs * 1000)
    def finish(self, secs=120): self.wait("!SC.S.running", secs)
    def events(self): return self.js("SC.S.events.map(e => ({f: e.f, type: e.type, msg: e.msg, data: e.data, thumb: !!e.thumb, crop: !!e.crop}))")
    def types(self): return [e["type"] for e in self.events()]
    def shot(self, name, top=None):
        if not SHOTS: return
        if top: self.js(f"document.querySelector('{top}').scrollIntoView()")
        else: self.js("scrollTo(0,0)")
        time.sleep(.3); Path(SHOTS).mkdir(parents=True, exist_ok=True); self.pg.screenshot(path=f"{SHOTS}/{'phone' if self.phone else 'desktop'}_{name}.png")
    def photo(self, typ, name):   # open the full saved photo of the newest event of this type
        i = self.js(f"[...document.querySelectorAll('.ev')].findIndex(b => SC.S.events.find(e => e.id === b.dataset.id).type === '{typ}')"); assert i >= 0
        self.pg.locator(".ev").nth(i).click(); self.wait("document.getElementById('photoImg').naturalWidth > 300", 10); self.shot(name); self.pg.click("#photoClose")
    def close(self): assert not self.errs, self.errs; self.ctx.close()

def farm(a):
    a.feature("farm"); a.open(CLIPS / "cow_twice.mp4"); a.tap("[data-draw]")
    for p in ((.55, .25), (.97, .25), (.97, .97), (.55, .97)): a.touch(*p)
    a.shot("farm_1_draw_zone"); a.tap("#editDone"); assert a.js("SC.active().cfg.zones.length") == 1
    a.tap("#stopBtn"); a.js("SC.S.events.length = 0"); a.open(CLIPS / "cow_twice.mp4"); a.wait("SC.S.events.length > 0", 60); time.sleep(.6); a.shot("farm_2_cattle_entry"); a.finish()
    t = a.types(); assert t.count("cattle_entry") == 2 and set(t) == {"cattle_entry"}, a.events(); assert all(e["thumb"] and e["crop"] for e in a.events())
    a.photo("cattle_entry", "farm_3_photo"); assert a.js("[...document.querySelectorAll('.kpis b')].map(b => b.textContent).join()") == "2,0,0"
    a.tap("[data-k=alertCattle]"); assert a.js("SC.active().cfg.alertCattle") is False; a.tap("[data-wipe]"); assert a.js("SC.active().cfg.zones.length") == 0

def theft(a):
    a.feature("theft"); a.js("(() => { const f = SC.active(); f.cfg.every = 3; f.save(); f.panel(document.getElementById('panel')); })()")
    a.open(CLIPS / "table.mp4"); a.wait("SC.active().phase() === 'locked'", 60); n = a.js("SC.active().items().length"); names = a.js("SC.active().items().map(i => i.label)")
    assert n >= 8 and any(x.startswith("Unknown ") for x in names) and any("cell phone" in x or "cup" in x for x in names), names
    a.tap("[data-box]"); a.drag((.45, .82), (.56, .96)); a.wait(f"SC.active().items().length === {n + 1}", 10)
    new = a.js("SC.active().items().at(-1).label"); assert new.startswith("Unknown "), new
    a.shot("theft_1_locked"); a.pg.locator("[data-name]").last.fill("My corner"); a.pg.locator("[data-name]").last.blur(); assert a.js("SC.active().items().at(-1).label") == "My corner"
    a.shot("theft_2_thumbnails", "#panelCard"); assert a.js("[...document.querySelectorAll('.items img')].every(i => i.src.startsWith('data:image'))") and a.js("document.querySelectorAll('.items figure').length") == n + 1
    a.finish(); t = a.types(); assert t.count("moved") == 1 and t.count("missing") == 1 and "added" not in t and "scene" not in t, a.events()
    a.shot("theft_3_alert"); a.photo("missing", "theft_4_photo"); assert a.js("!document.querySelector('[data-base]').hidden")

def work(a):
    a.feature("work"); a.open(CLIPS / "hammer.mp4"); a.wait("SC.S.events.some(e => e.type === 'work_started')", 40); time.sleep(1); a.shot("work_1_repeated"); a.finish(); e = a.events()[0]
    assert e["type"] == "work_started" and 55 <= e["data"]["rate"] <= 65 and "arm" in e["data"]["work"], e
    a.js("SC.S.events.length = 0"); a.open(CLIPS / "sit.mp4"); a.wait("SC.active().people()[0]?.state === 'sitting'", 30); a.wait("SC.S.events.some(e => e.type === 'sitting_idle')", 40); time.sleep(1); a.shot("work_2_sitting_idle"); a.finish(); assert a.types() == ["sitting_idle"], a.events()
    a.js("SC.S.events.length = 0"); a.open(CLIPS / "sleep.mp4"); a.wait("SC.S.events.some(e => e.type === 'sleeping')", 40); time.sleep(1); a.shot("work_3_sleeping"); a.finish(); assert a.types() == ["lying_down", "sleeping"], a.events()

def plates(a):
    a.feature("plates"); a.open(CLIPS / "noplate.mp4"); a.finish(); e = a.events(); assert len(e) == 1 and e[0]["type"] in ("plate_missing", "plate_unreadable") and e[0]["thumb"], e; a.photo(e[0]["type"], "plates_3_photo_unreadable")
    a.js("SC.S.events.length = 0"); a.open(REAL); a.wait("SC.S.events.filter(e => e.type === 'plate_read').length >= 2", 60); a.shot("plates_1_live"); a.finish()
    got = {e["data"]["plate"] for e in a.events() if e["type"] == "plate_read"}; print("   read:", sorted(got)); assert len(got & {"AP10AR0658", "TS09EG6531", "AP09CP5546", "TS09UA2646", "AP12N7704", "AP29AG1358"}) >= 3, got
    assert "plate_missing" in a.types() and all(e["crop"] for e in a.events() if e["type"] == "plate_read"); a.photo("plate_read", "plates_2_photo_read"); a.photo("plate_missing", "plates_4_photo_not_detected"); a.shot("plates_5_list", "#evList")

def sources(a):   # camera, live stream URL, detector failure, kept after a reload
    for f in ("farm", "theft", "work", "plates"):
        a.feature(f); a.tap("#startBtn"); a.wait("SC.S.running && SC.S.source === 'camera' && !!SEngine.state.model", 60); time.sleep(1.5); assert a.js("SC.S.detErr") is None or not a.js("SC.S.detErr"); a.tap("#stopBtn"); assert not a.js("SC.S.running")
    a.tap("#streamBtn"); a.wait("document.querySelectorAll('#streamSample option').length > 3", 20); a.shot("stream_panel")
    if not os.environ.get("PMC_WEB_URL"):
        dst = ROOT / "docs/_t.mp4"; dst.write_bytes((CLIPS / "cow_cross.mp4").read_bytes())
        try: a.feature("farm"); a.pg.fill("#streamUrl", URL + "_t.mp4"); a.tap("#streamGo"); a.wait("SC.S.running && SC.S.source.startsWith('stream:')", 60); time.sleep(4); a.tap("#stopBtn"); assert not a.js("SC.S.running")
        finally: dst.unlink()
    n = a.js("SC.S.events.length"); a.pg.reload(); a.wait("UI.ready", 20); assert a.js("SC.S.events.length") == n

def layout(a):
    if not a.phone: return
    a.tap("#settings summary"); a.tap("#streamBtn")
    for w in (320, 360, 412, 430, 768, 1366):
        a.pg.set_viewport_size({"width": w, "height": 800})
        for f in ("farm", "theft", "work", "plates"):
            a.feature(f); assert a.js("document.documentElement.scrollWidth <= innerWidth"), (w, f)
            small = a.js("[...document.querySelectorAll('button,.btn')].filter(b => b.offsetParent && b.getBoundingClientRect().height < 32).length"); assert not small, (w, f, small)
    a.pg.set_viewport_size({"width": 412, "height": 915}); a.shot("settings", "#settings")

ALL = dict(farm=farm, theft=theft, work=work, plates=plates, sources=sources, layout=layout); bad = 0
with sync_playwright() as p:
    br = p.chromium.launch(executable_path=os.environ.get("PMC_CHROME", "/usr/bin/google-chrome"), args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
    for phone in (True, False):
        if os.environ.get("PMC_ONLY") == ("desktop" if phone else "phone"): continue
        for name in sys.argv[1:] or ALL:
            a = App(br, phone); label = f"{name} ({'phone' if phone else 'desktop'})"
            try: ALL[name](a); a.close(); print("PASS", label, flush=True)
            except Exception as e: bad += 1; print("FAIL", label, type(e).__name__, str(e)[:600], a.errs[:3], flush=True); a.pg.screenshot(path=f"/tmp/fail_{name}.png"); a.ctx.close()
print("FAILED" if bad else "ALL PASSED"); sys.exit(bad > 0)
