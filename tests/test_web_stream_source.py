"""Playwright: web app v10 '📡 Stream URL' — a public HLS sample through the live pipeline, + honest refusal of YouTube/RTSP.
Needs network + a Chrome with H.264 (proprietary codecs): PMC_CHROME=/usr/bin/google-chrome (default)."""
import functools, http.server, json, os, socketserver, sys, threading, time
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SAMPLE = sys.argv[1] if len(sys.argv) > 1 else "traffic_us13_hls"
SECS = int(os.environ.get("PMC_STREAM_SECS", 30))
h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DOCS)); h.log_message = lambda *a: None
srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), h); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
seed = {"mod_motion": {"enabled": True, "cooldown": 5, "telegram": False}, "mod_counter": {"enabled": True},
        "mod_zone": {"enabled": True, "zones": [{"name": "road", "points": [[0, 0.3], [1, 0.3], [1, 1], [0, 1]]}], "classes": ["person", "car", "truck", "bus"], "telegram": False, "cooldown": 5}}
init = "if(!sessionStorage.s){" + "".join(f"localStorage.setItem({json.dumps(k)},{json.dumps(json.dumps(v))});" for k, v in seed.items()) + "sessionStorage.s=1}"
samples = json.loads((DOCS / "streams.json").read_text())["samples"]
idx = next(i for i, s in enumerate(samples) if s["id"] == SAMPLE)
ok = True
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("PMC_CHROME", "/usr/bin/google-chrome"), args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--autoplay-policy=no-user-gesture-required"])
    pg = b.new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.add_init_script(init); pg.goto(os.environ.get("PMC_WEB_URL") or f"http://127.0.0.1:{port}/index.html")   # PMC_WEB_URL=https://vibhvesh.github.io/pi-motion-cam/ tests the live site
    print("version:", pg.text_content("#ver"))
    pg.click("#streamBtn"); pg.wait_for_function("document.querySelectorAll('#streamSample option').length > 3")
    pg.select_option("#streamSample", str(idx)); print("url:", pg.input_value("#streamUrl"))
    pg.click("#streamGo")
    pg.wait_for_function("SC.S.running && SC.S.source.startsWith('stream:')", timeout=120000)
    t0 = time.time(); time.sleep(SECS)
    st = pg.evaluate("({src:SC.S.source, w:SC.S.video.videoWidth, h:SC.S.video.videoHeight, t:document.getElementById('video').currentTime, fps:SC.S.fps, dets:SC.S.dets.map(d=>d.cls), tracks:SC.S.nextId, stats:document.getElementById('liveStats').textContent})")
    print("running:", json.dumps(st))
    ok &= st["w"] > 0 and st["t"] > 5 and st["fps"] > 0
    pg.screenshot(path="/tmp/web_stream.png")
    pg.click("#streamStop"); pg.wait_for_selector("#streamResults h4", timeout=10000)
    print("RESULT:", pg.inner_text("#streamResults").replace("\n", " | ")[:400])
    ev = pg.evaluate("JSON.parse(localStorage.sc_events||'[]').filter(e=>e.src.startsWith('stream:')).map(e=>e.module+':'+e.type)")
    print("events:", len(ev), sorted(set(ev)))
    # YouTube / RTSP must be refused honestly (not faked)
    for u in ["https://www.youtube.com/watch?v=1H0iTzv2jiQ", "rtsp://127.0.0.1:8554/farm"]:
        pg.fill("#streamUrl", u); pg.click("#streamGo"); pg.wait_for_timeout(800)
        msg = pg.inner_text("#streamInfo"); print("refuse", u.split(':')[0], "->", msg[:90]); ok &= "Pi dashboard" in msg and not pg.evaluate("SC.S.running")
    print("page errors:", errs); ok &= not errs
    b.close()
print("PASS" if ok else "FAIL"); sys.exit(0 if ok else 1)
