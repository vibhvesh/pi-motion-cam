"""Playwright: dashboard 🧪 Test → 📡 Live stream test with a sample HLS stream. Start the dashboard first:
   PMC_PYTHON=./venv/bin/python ./venv/bin/python -m webui.server --port 8099   then: python3 tests/test_webui_stream.py [base] [sample_id]"""
import sys, time
from playwright.sync_api import sync_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8099"
SAMPLE = sys.argv[2] if len(sys.argv) > 2 else "traffic_us13_hls"
ok = True
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg = b.new_page(viewport={"width": 1100, "height": 1400})
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE + "/"); pg.click("[data-t=test]")
    pg.wait_for_function("document.querySelectorAll('#sSample option').length > 3")
    ids = pg.evaluate("fetch('/api/streams/samples').then(r=>r.json()).then(j=>j.samples.map(s=>s.id))")
    pg.select_option("#sSample", str(ids.index(SAMPLE))); print("url:", pg.input_value("#sUrl"), "|", pg.inner_text("#sInfo")[:100])
    pg.fill("#sDur", "30"); pg.click("#sRun")
    pg.wait_for_function("document.getElementById('sProg').textContent.includes('connected')", timeout=120000)
    time.sleep(10); print("progress:", pg.inner_text("#sProg")); pg.screenshot(path="/tmp/dash_stream.png", full_page=True)
    pg.wait_for_selector("#sRes h3", timeout=120000)
    res = pg.inner_text("#sRes"); print("RESULT:", res.replace("\n", " | ")[:400])
    ok &= "Result:" in res and not errs
    print("page errors:", errs); b.close()
print("PASS" if ok else "FAIL"); sys.exit(0 if ok else 1)
