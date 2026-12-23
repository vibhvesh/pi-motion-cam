"""Dashboard, feature pages: theft watch (locked items with screenshots, lock / unlock, boxes drawn by hand) and the plate watchlist."""
import json
import re
import time
import uuid

from flask import jsonify, request, send_file


def register(app, auth, mcfg, save, live_dir, safe_file):
    def theft_status():
        try:
            return json.loads((live_dir() / "status.json").read_text())["counts"]["theft"]
        except (OSError, ValueError, KeyError):
            return None

    @app.route("/api/theft")
    @auth
    def api_theft():
        return jsonify(theft=theft_status(), boxes=mcfg("theft").get("boxes") or [])

    @app.route("/api/theft/item/<fn>")
    @auth
    def api_theft_item(fn):
        r = send_file(safe_file(live_dir() / "items", fn))
        r.headers["Cache-Control"] = "no-store"
        return r

    @app.route("/api/theft/<action>", methods=["POST"])
    @auth
    def api_theft_action(action):
        """lock | unlock: the camera program picks the command up within a second"""
        if action not in ("lock", "unlock"):
            return jsonify(error="lock or unlock"), 400
        d = live_dir() / "commands"
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f"{time.time():.3f}_{uuid.uuid4().hex[:6]}.tmp"
        tmp.write_text(json.dumps({"module": "theft", "action": action}))
        tmp.rename(tmp.with_suffix(".json"))
        return jsonify(ok=True)

    @app.route("/api/plates/watchlist", methods=["GET", "PUT", "POST"])
    @auth
    def api_watchlist():
        if request.method == "GET":
            return jsonify(watchlist=mcfg("plates").get("watchlist") or [])
        items = (request.get_json(silent=True) or {}).get("watchlist", [])
        if isinstance(items, str):
            items = re.split(r"[\n,;]+", items)
        wl = sorted({re.sub(r"[^A-Z0-9]", "", str(x).upper()) for x in items} - {""})
        save("modules.plates.watchlist", wl, replace=True)
        return jsonify(ok=True, watchlist=wl)
