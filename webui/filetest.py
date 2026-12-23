"""Dashboard, "Test a file": runs main.py --source on an uploaded photo or video in its own low-priority process and folder,
so the live camera keeps running. The live stream test (streamtest.py) uses the same machinery and the same /api/test/<id> pages."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from flask import Response, abort, jsonify, request, send_file

REGISTRY = ("farm", "theft", "work", "plates")
TEST_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".mp4", ".avi", ".mov", ".mkv", ".m4v", ".webm"}
ROOT = Path(os.environ.get("PMC_TEST_DIR", Path(tempfile.gettempdir()) / "pi-motion-cam-tests"))
TESTS = {}  # id -> Popen


def test_dir(tid):
    if not re.fullmatch(r"[0-9a-f]{12}", tid or ""):
        abort(404)
    d = ROOT / tid
    if not d.is_dir():
        abort(404)
    return d


def running():
    return [t for t, p in TESTS.items() if p.poll() is None]


def cleanup(keep=5):
    if not ROOT.exists():
        return
    runs = sorted((d for d in ROOT.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime, reverse=True)
    for d in runs[keep:]:
        if d.name not in running():
            shutil.rmtree(d, ignore_errors=True)


def register(app, auth, base, config, safe_file, placeholder_jpeg):
    @app.route("/api/test", methods=["POST"])
    @auth
    def api_test_start():
        f = request.files.get("file")
        if not f or not f.filename:
            return jsonify(error="Choose an image or video file"), 400
        ext = Path(f.filename).suffix.lower()
        if ext not in TEST_EXT:
            return jsonify(error=f"Unsupported file type {ext or '?'} (use jpg/png/mp4/avi/mov/mkv/webm)"), 400
        if running():
            return jsonify(error="A test is already running — wait for it or stop it"), 409
        tid = uuid.uuid4().hex[:12]
        d = ROOT / tid
        d.mkdir(parents=True)
        src = d / ("input" + ext)  # never trust the uploaded filename for paths
        f.save(src)
        display = re.sub(r"[^\w .\-]", "_", Path(f.filename).name)[:80]
        (d / "meta.json").write_text(json.dumps({"name": display, "size": src.stat().st_size, "started": time.time()}))
        cmd = [os.environ.get("PMC_PYTHON", sys.executable), str(Path(__file__).resolve().parent.parent / "main.py"), "--source", str(src), "--out", str(d / "out"), "--frames", "12"]
        if request.form.get("feature") in REGISTRY:
            cmd += ["--feature", request.form["feature"]]
        if request.form.get("telegram") in ("1", "true", "on"):
            cmd.append("--telegram")
        if shutil.which("nice"):
            cmd = ["nice", "-n", "15"] + cmd
        if shutil.which("ionice"):
            cmd = ["ionice", "-c", "3"] + cmd
        log = open(d / "log.txt", "w")
        TESTS[tid] = subprocess.Popen(cmd, cwd=base, stdout=log, stderr=subprocess.STDOUT, env=dict(os.environ, PMC_CONFIG=str(config)))
        cleanup()
        return jsonify(id=tid, name=display)


    @app.route("/api/test/<tid>")
    @auth
    def api_test_status(tid):
        d = test_dir(tid)
        out = d / "out"
        p = TESTS.get(tid)
        running = bool(p and p.poll() is None)
        meta = json.loads((d / "meta.json").read_text())
        st = {}
        try:
            st = json.loads((out / "live" / "status.json").read_text())
        except (OSError, ValueError):
            pass
        res = None
        if (out / "result.json").exists():
            res = json.loads((out / "result.json").read_text())
            for e in res.get("events", []):
                for k in ("snapshot", "crop"):
                    e[k] = Path(e[k]).name if e.get(k) else ""
                e["source"] = meta.get("source") or ("file:" + meta["name"])
        log_tail = (d / "log.txt").read_text()[-3000:] if (d / "log.txt").exists() else ""
        rc = p.poll() if p else None
        return jsonify(id=tid, name=meta["name"], kind=meta.get("kind", "file"), running=running, returncode=rc, progress=st.get("progress"),
                       counts=st.get("counts"), result=res, log=log_tail,
                       failed=(not running and res is None) or (rc not in (None, 0)))


    @app.route("/api/test/<tid>/stop", methods=["POST"])
    @auth
    def api_test_stop(tid):
        test_dir(tid)
        p = TESTS.get(tid)
        if p and p.poll() is None:
            p.terminate()
        return jsonify(ok=True)


    @app.route("/api/test/<tid>/stream.mjpg")
    @auth
    def api_test_stream(tid):
        d = test_dir(tid)
        live = d / "out" / "live" / "live.jpg"

        def gen():
            last, idle = None, 0
            while idle < 300:   # 30 s without a new frame while running (slow stream reconnects) -> end
                try:
                    mt = live.stat().st_mtime
                    if mt != last:
                        last, idle = mt, 0
                        data = live.read_bytes()
                        yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n"
                except OSError:
                    pass
                p = TESTS.get(tid)
                if not (p and p.poll() is None):
                    idle += 60  # finished: send the last frame, then end the stream soon
                time.sleep(0.1)
                if last is not None or not (p and p.poll() is None):
                    idle += 1   # still connecting (e.g. resolving YouTube) -> keep waiting
        return Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame", headers={"Cache-Control": "no-store"})


    @app.route("/api/test/<tid>/last.jpg")
    @auth
    def api_test_last(tid):
        p = test_dir(tid) / "out" / "live" / "live.jpg"
        return send_file(p) if p.exists() else (placeholder_jpeg("No frame yet"), 200, {"Content-Type": "image/jpeg"})


    @app.route("/api/test/<tid>/captures/<fn>")
    @auth
    def api_test_capture(tid, fn):
        return send_file(safe_file(test_dir(tid) / "out" / "captures", fn))
