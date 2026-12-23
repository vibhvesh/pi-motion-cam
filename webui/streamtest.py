"""📡 Live stream test for the dashboard: run main.py's pipeline on a network stream (RTSP / HLS / MJPEG / YouTube).

Kept in its own module (registered by server.py). It reuses the 🧪 Test file machinery: each run is a separate
low-priority `main.py --source URL --out <tmp>/<id>/out --duration N` process, so the live camera service is never
touched, Telegram is off unless ticked, and status / MJPEG view / stop / captures use the same /api/test/<id>/… routes.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

from flask import jsonify, request

from modules.streamurls import is_stream_url, kind_of, load_samples

MAX_DURATION = 3600


def register(app, auth, test_root, tests, running, cleanup, base, config):
    @app.route("/api/streams/samples")
    @auth
    def api_stream_samples():
        return jsonify(samples=load_samples(), ytdlp=bool(shutil.which("yt-dlp") or _has_ytdlp_module()))

    @app.route("/api/streamtest", methods=["POST"])
    @auth
    def api_stream_start():
        j = request.get_json(silent=True) or request.form
        url = str(j.get("url", "")).strip()
        if not is_stream_url(url) or len(url) > 2000 or re.search(r"\s", url):
            return jsonify(error="Paste a stream URL starting with rtsp://, http(s):// (HLS .m3u8 / MJPEG) or a YouTube link"), 400
        if running():
            return jsonify(error="A test is already running — wait for it or stop it"), 409
        try:
            duration = max(10, min(MAX_DURATION, int(float(j.get("duration", 60)))))
        except (TypeError, ValueError):
            duration = 60
        tid = uuid.uuid4().hex[:12]
        d = test_root / tid
        d.mkdir(parents=True)
        kind = kind_of(url)
        shown = re.sub(r"(//[^/@]*:)[^/@]*@", r"\1***@", url)  # hide rtsp://user:PASSWORD@ in the UI
        (d / "meta.json").write_text(json.dumps({"name": shown[:120], "source": f"stream:{kind}", "kind": "stream",
                                                 "stream_kind": kind, "duration": duration, "started": time.time()}))
        cmd = [os.environ.get("PMC_PYTHON", sys.executable), str(base / "main.py"), "--source", url,
               "--out", str(d / "out"), "--duration", str(duration)]
        if j.get("feature") in ("farm", "theft", "work", "plates"):
            cmd += ["--feature", j["feature"]]
        if str(j.get("telegram", "")).lower() in ("1", "true", "on"):
            cmd.append("--telegram")
        if shutil.which("nice"):
            cmd = ["nice", "-n", "15"] + cmd
        log = open(d / "log.txt", "w")
        tests[tid] = subprocess.Popen(cmd, cwd=base, stdout=log, stderr=subprocess.STDOUT,
                                      env=dict(os.environ, PMC_CONFIG=str(os.environ.get("PMC_CONFIG") or config)))
        cleanup()
        return jsonify(id=tid, name=shown, kind=kind, duration=duration)


def _has_ytdlp_module():
    try:
        import yt_dlp  # noqa: F401
        return True
    except ImportError:
        return False
