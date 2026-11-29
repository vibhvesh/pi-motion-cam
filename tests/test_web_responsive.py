"""Playwright: web app responsive layout (v12). Phones 360x800 + 412x915 (touch, Android UA) and desktop 1280x800,
in camera (fake webcam), file (generated mp4) and stream (DelDOT HLS) modes. Asserts no horizontal overflow
(document scrollWidth <= innerWidth), full-width video, status readable below the video on phones; saves screenshots.
  env: PMC_WEB_URL (live site) · PMC_SHOTS=/workspace/pi-motion-cam-shots · PMC_CHROME"""
import functools, http.server, json, os, socketserver, subprocess, sys, threading
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SHOTS = Path(os.environ.get("PMC_SHOTS", "/workspace/pi-motion-cam-shots")); SHOTS.mkdir(parents=True, exist_ok=True)
h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "docs")); h.log_message = lambda *a: None
srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), h); threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = os.environ.get("PMC_WEB_URL") or f"http://127.0.0.1:{srv.server_address[1]}/index.html"
CLIP = Path("/tmp/pmc_resp_clip.mp4")
if not CLIP.exists():
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=15", "-t", "6", "-pix_fmt", "yuv420p", str(CLIP)], check=True)
HLS = json.loads((ROOT / "docs/streams.json").read_text())["samples"]
HLS = next(i for i, s in enumerate(HLS) if s["id"] == "traffic_us13_hls")
UA = "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Mobile Safari/537.36"
VIEWS = [("360x800", dict(viewport={"width": 360, "height": 800}, device_scale_factor=3, is_mobile=True, has_touch=True, user_agent=UA)),
         ("412x915", dict(viewport={"width": 412, "height": 915}, device_scale_factor=2.6, is_mobile=True, has_touch=True, user_agent=UA)),
         ("desktop", dict(viewport={"width": 1280, "height": 800}))]
CHECK = """() => { const r = id => document.getElementById(id).getBoundingClientRect(), main = document.querySelector('.stagecard').getBoundingClientRect();
  return { sw: document.documentElement.scrollWidth, bw: document.body.scrollWidth, iw: innerWidth, stageW: Math.round(r('stage').width), cardW: Math.round(main.width),
    statusW: Math.round(r('status').width), statusBelow: document.getElementById('status').classList.contains('below'),
    statusTop: Math.round(r('status').top), stageBottom: Math.round(r('stage').bottom),
    offenders: [...document.querySelectorAll('body *')].filter(e => { const b = e.getBoundingClientRect(); return b.width && (b.right > innerWidth + 1 || b.left < -1) && !e.closest('.tabs') && getComputedStyle(e).position !== 'fixed'; }).slice(0, 5).map(e => e.tagName + '#' + e.id + '.' + e.className) }; }"""
ok = True
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("PMC_CHROME", "/usr/bin/google-chrome"),
                          args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
    for name, opts in VIEWS:
        ctx = b.new_context(**opts, permissions=["camera"]); pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(URL); pg.wait_for_timeout(1200)
        pg.evaluate("document.getElementById('unkBadge').hidden=false; document.getElementById('unkCount').textContent='5'")
        ver = pg.text_content("#ver")
        def check(mode):
            global ok
            pg.wait_for_timeout(1500); c = pg.evaluate(CHECK); mobile = name != "desktop"
            good = c["sw"] <= c["iw"] and c["bw"] <= c["iw"] and not c["offenders"] and c["stageW"] >= c["cardW"] * 0.85
            if mobile: good &= c["statusBelow"] and c["statusW"] >= 200 and c["statusTop"] >= c["stageBottom"] - 2
            else: good &= not c["statusBelow"]
            shot = SHOTS / f"web_v12_{name}_{mode}.png"; pg.screenshot(path=str(shot))
            print(f"{name:8} {mode:7} {'OK ' if good else 'BAD'} {json.dumps(c)} -> {shot}"); ok &= good
        check("idle")
        pg.click("#startBtn"); pg.wait_for_function("SC.S.running", timeout=90000); check("camera"); pg.click("#stopBtn")
        pg.set_input_files("#testFile", str(CLIP)); pg.wait_for_function("SC.S.running && SC.S.source.startsWith('file')", timeout=90000); check("file"); pg.click("#fileBack")
        pg.click("#streamBtn"); pg.wait_for_function("document.querySelectorAll('#streamSample option').length > 3")
        pg.select_option("#streamSample", str(HLS)); pg.click("#streamGo")
        pg.wait_for_function("SC.S.running && SC.S.source.startsWith('stream:')", timeout=120000); pg.wait_for_timeout(3000); check("stream")
        pg.click("#streamStop"); print(f"{name:8} version {ver} page errors: {errs}"); ok &= not errs; ctx.close()
    b.close()
print("PASS" if ok else "FAIL"); sys.exit(0 if ok else 1)
