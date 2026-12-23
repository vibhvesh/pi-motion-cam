#!/usr/bin/env python3
"""Pi Motion Cam — local management dashboard (Flask). Run: ./venv/bin/python -m webui.server  ->  http://<pi-ip>:8080

Talks to the camera service (main.py) only through files: config.yaml (hot-reloaded by main.py), the live frame +
status in /dev/shm/pi-motion-cam/, and the data folders (events/, captures/).
More parts: features.py (theft items and buttons, plate watchlist), filetest.py (test with a file), streamtest.py (live stream).
"""
import csv
import io
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import Flask, Response, abort, jsonify, redirect, request, send_file, send_from_directory, session

BASE = Path(os.environ.get("PMC_BASE", Path(__file__).resolve().parent.parent))
CONFIG = BASE / "config.yaml"
SERVICE = os.environ.get("PMC_SERVICE", "pi-motion-cam")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# ---------- config (comment-preserving with ruamel.yaml when available) ----------
try:
    from ruamel.yaml import YAML

    def _ry():  # YAML() objects are not thread-safe -> one per call
        y = YAML()
        y.preserve_quotes = True
        y.width = 4096
        return y

    def _load_rt():
        with open(CONFIG) as f:
            return _ry().load(f) or {}

    def _flow(v):
        """Lists (zones, boxes, plates) are written on one line, so the comment behind them stays where it is."""
        if isinstance(v, list):
            from ruamel.yaml.comments import CommentedSeq
            v = CommentedSeq(v)
            v.fa.set_flow_style()
        elif isinstance(v, dict):
            v = {k: _flow(x) for k, x in v.items()}
        return v

    def _dump_rt(data):
        buf = io.StringIO()
        _ry().dump(data, buf)
        return buf.getvalue()
except ImportError:  # pragma: no cover
    import yaml as _y

    def _load_rt():
        with open(CONFIG) as f:
            return _y.safe_load(f) or {}

    def _flow(v):
        return v

    def _dump_rt(data):
        return _y.safe_dump(data, sort_keys=False, allow_unicode=True)


def plain(o):
    """ruamel CommentedMap/Seq -> plain dict/list for JSON."""
    if isinstance(o, dict):
        return {str(k): plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [plain(v) for v in o]
    return o


_lock = threading.RLock()
_cache = {"key": None, "cfg": None}


def load_cfg():
    with _lock:
        st = CONFIG.stat()
        key = (st.st_mtime_ns, st.st_size)
        if _cache["key"] != key:
            _cache["cfg"], _cache["key"] = plain(_load_rt()), key
        return json.loads(json.dumps(_cache["cfg"]))


def merge_into(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            merge_into(dst[k], v)
        else:
            dst[k] = v


def save_cfg_patch(path, value, replace=False):
    """Set/merge `value` at dotted `path` in config.yaml, keeping comments. Atomic write + .bak backup."""
    with _lock:
        _save_patch(path, value, replace)


def _save_patch(path, value, replace):
    data, value = _load_rt(), _flow(value)
    node, keys = data, [k for k in path.split(".") if k]
    for k in keys[:-1]:
        if node.get(k) is None:
            node[k] = {}
        node = node[k]
    last = keys[-1]
    if not replace and isinstance(value, dict) and isinstance(node.get(last), dict):
        merge_into(node[last], value)
    else:
        node[last] = value
    text = _dump_rt(data)
    import yaml
    if yaml.safe_load(text) != plain(data):                      # validate before writing
        raise ValueError("config.yaml would be damaged, nothing was saved")
    shutil.copy2(CONFIG, CONFIG.with_suffix(".yaml.bak"))
    tmp = CONFIG.with_suffix(".yaml.tmp")
    tmp.write_text(text)
    os.replace(tmp, CONFIG)


def wcfg():
    return load_cfg().get("web", {}) or {}


def mcfg(name):
    return (load_cfg().get("modules", {}) or {}).get(name) or {}


def folder(rel, default):
    p = Path(rel or default)
    return p if p.is_absolute() else BASE / p


def live_dir():
    d = Path(wcfg().get("live_dir", "/dev/shm/pi-motion-cam"))
    return d if d.exists() else BASE / ".live"


def safe_file(d, fn):
    p = (d / fn).resolve()
    if p.parent != d.resolve() or not p.is_file():
        abort(404)
    return p


# ---------- app ----------
app = Flask(__name__, static_folder=str(Path(__file__).parent / "static"), static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("PMC_MAX_UPLOAD_MB", 200)) * 1024 * 1024  # test-file uploads
_secret = BASE / ".web_secret"
try:
    if not _secret.exists():
        _secret.write_text(secrets.token_hex(32))
        os.chmod(_secret, 0o600)
    app.secret_key = _secret.read_text().strip()
except OSError:
    app.secret_key = secrets.token_hex(32)


def password():
    return os.environ.get("PMC_WEB_PASSWORD") or str(wcfg().get("password") or "")


def auth(f):
    @wraps(f)
    def w(*a, **k):
        if password() and not session.get("ok"):
            if request.path.startswith("/api/") or request.path.endswith((".mjpg", ".jpg", ".csv")):
                return jsonify(error="login required"), 401
            return redirect("/login")
        return f(*a, **k)
    return w


LOGIN_HTML = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1"><title>Pi Motion Cam login</title>
<style>body{font-family:system-ui;background:#0f1419;color:#e6e6e6;display:grid;place-items:center;height:90vh}form{background:#161d26;padding:24px;border-radius:12px}
input,button{font-size:16px;padding:10px;border-radius:8px;border:1px solid #2a3442;margin:6px 0;width:100%;box-sizing:border-box}button{background:#7aa2f7;border:0;color:#000}</style>
<form method=post><h3>📷 Pi Motion Cam</h3>{MSG}<input type=password name=password placeholder=Password autofocus><button>Log in</button></form>"""


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if not password() or secrets.compare_digest(request.form.get("password", ""), password()):
            session["ok"] = True
            session.permanent = True
            return redirect("/")
        time.sleep(1)
        return LOGIN_HTML.replace("{MSG}", "<p style=color:#f7768e>Wrong password</p>"), 401
    return LOGIN_HTML.replace("{MSG}", "")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.route("/")
@auth
def index():
    return send_from_directory(app.static_folder, "index.html")


# ---------- live ----------
_placeholder = None


def placeholder_jpeg(text="Camera service not running"):
    global _placeholder
    if _placeholder is None:
        try:
            import cv2
            import numpy as np
            img = np.full((360, 640, 3), 30, np.uint8)
            cv2.putText(img, text, (40, 180), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (200, 200, 200), 2)
            _placeholder = cv2.imencode(".jpg", img)[1].tobytes()
        except Exception:
            _placeholder = b""
    return _placeholder


def live_frame(max_age=10):
    p = live_dir() / "live.jpg"
    try:
        if time.time() - p.stat().st_mtime < max_age:
            return p.read_bytes(), p.stat().st_mtime
    except OSError:
        pass
    return placeholder_jpeg(), 0


@app.route("/stream.mjpg")
@auth
def stream():
    def gen():
        last, t_end = None, time.time() + 3600
        while time.time() < t_end:
            data, mt = live_frame()
            if mt != last or mt == 0:
                last = mt
                yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n"
            time.sleep(0.1 if mt else 2)
    return Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame", headers={"Cache-Control": "no-store"})


@app.route("/snapshot.jpg")
@auth
def snapshot():
    data, _ = live_frame(max_age=10 ** 9)
    return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})


# ---------- system ----------
def sh(cmd, timeout=10):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception as e:
        return 1, str(e)


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


@app.route("/api/status")
@auth
def api_status():
    temp = None
    try:
        temp = int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000
    except (OSError, ValueError):
        pass
    du = shutil.disk_usage(BASE)
    try:
        up = float(Path("/proc/uptime").read_text().split()[0])
    except OSError:
        up = None
    mem = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":")
            mem[k] = int(v.split()[0])
    except OSError:
        pass
    cam = {}
    try:
        cam = json.loads((live_dir() / "status.json").read_text())
    except (OSError, ValueError):
        pass
    _, active = sh(["systemctl", "is-active", SERVICE])
    return jsonify(cpu_temp=temp, disk_total=du.total, disk_free=du.free, uptime=up, load=os.getloadavg(),
                   mem_total_kb=mem.get("MemTotal"), mem_avail_kb=mem.get("MemAvailable"), service=SERVICE,
                   service_state=active.splitlines()[-1] if active else "unknown", camera=cam,
                   camera_age=(time.time() - cam["ts"]) if cam.get("ts") else None,
                   url=f"http://{lan_ip()}:{wcfg().get('port', 8080)}", hostname=socket.gethostname())


@app.route("/api/service/<action>", methods=["POST"])
@auth
def api_service(action):
    if action not in ("start", "stop", "restart"):
        abort(400)
    code, out = sh(["sudo", "-n", "systemctl", action, SERVICE], timeout=30)
    if code:
        code, out = sh(["systemctl", action, SERVICE], timeout=30)
    return jsonify(ok=code == 0, output=out), (200 if code == 0 else 500)


@app.route("/api/logs")
@auth
def api_logs():
    n = max(10, min(2000, request.args.get("n", 200, type=int)))
    cmd = ["journalctl", "-u", SERVICE, "-n", str(n), "--no-pager", "-o", "short-iso"]
    code, out = sh(cmd)
    if code or "No journal files" in out or "not seeing messages" in out:
        c2, o2 = sh(["sudo", "-n"] + cmd)
        if c2 == 0:
            out = o2
    return jsonify(text=out)


# ---------- config ----------
SECRET_KEYS = ("bot_token", "password")


def masked(cfg):
    c = json.loads(json.dumps(cfg))
    tg = c.get("events", {}).get("telegram", {})
    if tg.get("bot_token"):
        tg["bot_token"] = "••••" + str(tg["bot_token"])[-4:]
    if c.get("web", {}).get("password"):
        c["web"]["password"] = "••••"
    return c


@app.route("/api/config")
@auth
def api_config():
    return jsonify(masked(load_cfg()))


@app.route("/api/config", methods=["PUT", "POST"])
@auth
def api_config_set():
    body = request.get_json(force=True, silent=True) or {}
    path, value = str(body.get("path", "")), body.get("value")
    if not re.fullmatch(r"[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)*", path):
        return jsonify(error="bad path"), 400

    def strip_masked(v):  # never write the masked placeholder back
        if isinstance(v, dict):
            return {k: strip_masked(x) for k, x in v.items() if not (k in SECRET_KEYS and isinstance(x, str) and x.startswith("••••"))}
        return v
    value = strip_masked(value)
    try:
        save_cfg_patch(path, value, replace=bool(body.get("replace")))
    except Exception as e:
        return jsonify(error=f"could not save: {e}"), 400
    out = {"ok": True, "note": "Saved. The camera service hot-reloads config.yaml within ~2 s."}
    if body.get("restart"):
        code, msg = sh(["sudo", "-n", "systemctl", "restart", SERVICE], timeout=30)
        out.update(restarted=code == 0, restart_output=msg)
    return jsonify(out)


@app.route("/api/telegram/test", methods=["POST"])
@auth
def api_tg_test():
    import requests
    tg = load_cfg().get("events", {}).get("telegram", {})
    tok = os.environ.get("TELEGRAM_BOT_TOKEN") or tg.get("bot_token")
    chat = os.environ.get("TELEGRAM_CHAT_ID") or tg.get("chat_id")
    if not tok or not chat:
        return jsonify(ok=False, error="Set bot token and chat id first"), 400
    try:
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                          data={"chat_id": chat, "text": f"✅ Pi Motion Cam test from {socket.gethostname()} at {datetime.now():%H:%M:%S}"}, timeout=10)
        j = r.json()
        return jsonify(ok=bool(j.get("ok")), error=j.get("description")), (200 if j.get("ok") else 400)
    except Exception as e:
        return jsonify(ok=False, error=str(e)), 502


# ---------- csv helpers ----------
def read_csv(p):
    try:
        with open(p, newline="") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def day_arg():
    d = request.args.get("date") or datetime.now().strftime("%Y-%m-%d")
    if not DATE_RE.match(d):
        abort(400)
    return d


def dates_in(d):
    return sorted((p.stem for p in d.glob("*.csv") if DATE_RE.match(p.stem)), reverse=True)


def csv_response(rows, fields, name):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={name}"})


# ---------- events ----------
def events_dir():
    return folder(load_cfg().get("events", {}).get("events_dir"), "events")


def snap_dir():
    return folder(load_cfg().get("events", {}).get("snapshot_dir"), "captures")


def clean_row(r):
    for k in ("snapshot", "crop"):
        r[k] = Path(r[k]).name if r.get(k) else ""
    r.pop(None, None)
    return r


@app.route("/api/events")
@auth
def api_events():
    d = day_arg()
    rows = read_csv(events_dir() / f"{d}.csv")
    mod, sev, q = request.args.get("module"), request.args.get("severity"), (request.args.get("q") or "").lower()
    out = []
    for r in reversed(rows):
        if mod and r.get("module") != mod or sev and r.get("severity") != sev or q and q not in json.dumps(r).lower():
            continue
        clean_row(r)
        out.append(r)
    return jsonify(date=d, rows=out[:1000], total=len(rows), dates=dates_in(events_dir()),
                   modules=sorted({r.get("module", "") for r in rows}))


@app.route("/api/events.csv")
@auth
def api_events_csv():
    d = day_arg()
    return csv_response(read_csv(events_dir() / f"{d}.csv"), ["timestamp", "module", "type", "severity", "message", "track_id", "snapshot", "crop", "data"], f"events_{d}.csv")


@app.route("/captures/<fn>")
@auth
def capture(fn):
    return send_file(safe_file(snap_dir(), fn))


# ---------- parts of the dashboard in their own files ----------
from webui import features, filetest, streamtest  # noqa: E402

features.register(app, auth, mcfg, save_cfg_patch, live_dir, safe_file)
filetest.register(app, auth, BASE, CONFIG, safe_file, placeholder_jpeg)
streamtest.register(app, auth, filetest.ROOT, filetest.TESTS, filetest.running, filetest.cleanup, BASE, CONFIG)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", type=int, default=None)
    a = ap.parse_args()
    w = wcfg()
    host, port = a.host or w.get("host", "0.0.0.0"), a.port or int(w.get("port", 8080))
    print(f"Pi Motion Cam dashboard: http://{lan_ip()}:{port}", flush=True)
    try:
        from waitress import serve
        serve(app, host=host, port=port, threads=8)
    except ImportError:
        app.run(host=host, port=port, threaded=True)


if __name__ == "__main__":
    main()
