"""Playwright: web app '📡 Stream URL' — a sample (or PMC_URL) through the live pipeline.
  args: <sample id>          env: PMC_WEB_URL=https://vibhvesh.github.io/pi-motion-cam/ (live site) · PMC_STREAM_SECS
  PMC_MOBILE=1   Android Chrome (Pixel 7) viewport/UA/touch      PMC_RELAY=<url>  relay override (?relay=)
  PMC_QUERY='gpufail=webgl' / 'gpufail=detect'  force a WebGL failure   PMC_NOWEBGL=1  launch Chrome with WebGL disabled
  PMC_EXPECT=run|embed|any  (YouTube: 'embed' = preview-only when the relay is refused by YouTube)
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
    args = ["--autoplay-policy=no-user-gesture-required"] + (["--disable-features=LocalNetworkAccessChecks,PrivateNetworkAccessRespectPreflightResults,BlockInsecurePrivateNetworkRequests"] if os.environ.get("PMC_RELAY", "").startswith("http://127.") else []) + (["--disable-webgl", "--disable-3d-apis", "--disable-gpu"] if os.environ.get("PMC_NOWEBGL") else ([] if os.environ.get("PMC_DEFAULT_GL") else ["--use-gl=swiftshader", "--enable-unsafe-swiftshader"]))
    b = p.chromium.launch(executable_path=os.environ.get("PMC_CHROME", "/usr/bin/google-chrome"), args=args)
    ctx = b.new_context(**(p.devices["Pixel 7"] if os.environ.get("PMC_MOBILE") else {}))
    pg = ctx.new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    if os.environ.get("PMC_DEBUG"): pg.on("console", lambda m: m.type in ("warning", "error") and print("console:", m.text[:300]))
    if os.environ.get("PMC_NOWEBGL"):   # like a phone whose GPU driver refuses WebGL entirely
        pg.add_init_script("{const g=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(t,...a){return /webgl/i.test(t)?null:g.call(this,t,...a)};if(self.OffscreenCanvas){const o=OffscreenCanvas.prototype.getContext;OffscreenCanvas.prototype.getContext=function(t,...a){return /webgl/i.test(t)?null:o.call(this,t,...a)}}}")
    pg.add_init_script(init); q = "&".join(x for x in [os.environ.get("PMC_QUERY", ""), ("relay=" + os.environ["PMC_RELAY"]) if os.environ.get("PMC_RELAY") else ""] if x)
    pg.goto((os.environ.get("PMC_WEB_URL") or f"http://127.0.0.1:{port}/index.html") + ("?" + q if q else ""))   # PMC_WEB_URL=https://vibhvesh.github.io/pi-motion-cam/ tests the live site
    print("version:", pg.text_content("#ver"))
    pg.click("#streamBtn"); pg.wait_for_function("document.querySelectorAll('#streamSample option').length > 3")
    pg.select_option("#streamSample", str(idx)); print("url:", pg.input_value("#streamUrl"))
    if os.environ.get("PMC_URL"): pg.fill("#streamUrl", os.environ["PMC_URL"])
    print("viewport:", pg.viewport_size, "mobile UA" if "Android" in pg.evaluate("navigator.userAgent") else "desktop")
    pg.click("#streamGo")
    expect = os.environ.get("PMC_EXPECT", "run")
    pg.wait_for_function("(SC.S.running && SC.S.source.startsWith('stream:')) || SStream.current()?.embed || document.getElementById('streamInfo').className==='err'", timeout=180000)
    if pg.evaluate("!!SStream.current()?.embed"):
        print("EMBED (preview only):", pg.inner_text("#streamInfo")[:300].replace("\n", " "))
        ok &= expect in ("embed", "any") and pg.evaluate("!!document.getElementById('ytEmbed')")
        pg.screenshot(path="/tmp/web_stream.png"); pg.click("#streamStop")
        print("page errors:", errs); ok &= not errs; b.close()
        print("PASS" if ok else "FAIL"); sys.exit(0 if ok else 1)
    if not pg.evaluate("SC.S.running"):
        print("FAILED TO START:", pg.inner_text("#streamInfo")[:300]); b.close(); print("FAIL"); sys.exit(1)
    ok &= expect in ("run", "any")
    print("started:", pg.text_content("#status"), "| backend badge:", pg.text_content("#beBadge"))
    t0 = time.time(); time.sleep(SECS)
    st = pg.evaluate("({src:SC.S.source, w:SC.S.video.videoWidth, h:SC.S.video.videoHeight, t:document.getElementById('video').currentTime, fps:SC.S.fps, dets:SC.S.dets.map(d=>d.cls), tracks:SC.S.nextId, stats:document.getElementById('liveStats').textContent, backend:SC.S.backend, bad:[...SC.S.badBackends], detErr:SC.S.detErr, relay:!!SStream.current()?.relay})")
    print("running:", json.dumps(st))
    ok &= st["w"] > 0 and st["t"] > 5 and st["fps"] > 0
    pg.screenshot(path="/tmp/web_stream.png")
    pg.click("#streamStop"); pg.wait_for_selector("#streamResults h4", timeout=10000)
    print("RESULT:", pg.inner_text("#streamResults").replace("\n", " | ")[:400])
    evs = pg.evaluate("JSON.parse(localStorage.sc_events||'[]').filter(e=>e.src.startsWith('stream:'))")
    ev = [e["module"] + ":" + e["type"] for e in evs]
    print("events:", len(ev), sorted(set(ev)), "| samples:", [e.get("msg") or e.get("text") for e in evs[:4]])
    if st["detErr"]: ok &= not [e for e in evs if e["module"] in ("zone", "counter", "perimeter", "loiter", "occupancy", "animal", "attendance", "fall", "fight", "afterhours", "plates")]   # broken detector must never invent object events
    print("page errors:", errs); ok &= not errs
    b.close()
print("PASS" if ok else "FAIL"); sys.exit(0 if ok else 1)
