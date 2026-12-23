"""Dashboard server (Flask test client) on a temporary copy of the data folders."""
import csv
import io
import json
import os
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp())
os.environ.update(PMC_BASE=str(tmp), PMC_TEST_DIR=str(tmp / "tests"))
(tmp / "live/items").mkdir(parents=True)
(tmp / "config.yaml").write_text((ROOT / "config.yaml").read_text().replace("/dev/shm/pi-motion-cam", str(tmp / "live")))
shutil.copy(ROOT / "tests/samples/people.jpg", tmp / "live/items/I1.jpg")

from webui import server as S  # noqa: E402

c, DAY = S.app.test_client(), datetime.now().strftime("%Y-%m-%d")


def ok(r, code=200):
    assert r.status_code == code, (r.status_code, r.data[:300])
    return r


def put(path, value, **kw):
    return ok(c.put("/api/config", json={"path": path, "value": value, **kw}))


def test_pages():
    assert b"Pi Motion Cam" in ok(c.get("/")).data
    page = c.get("/").data.decode()
    for src in [s.split('"')[0] for s in page.split('src="/static/')[1:]]:
        ok(c.get("/static/" + src))
    assert "disk_free" in ok(c.get("/api/status")).json and ok(c.get("/snapshot.jpg")).mimetype == "image/jpeg"


def test_config_keeps_comments_and_secrets():
    assert set(ok(c.get("/api/config")).json["modules"]) == {"farm", "theft", "work", "plates"}
    put("modules.work", {"enabled": True, "idle_seconds": 45})
    put("modules.farm.zones", [{"name": "Field", "points": [[.1, .1], [.3, .1], [.3, .4]]}], replace=True)
    text = (tmp / "config.yaml").read_text()
    put("modules.farm.zones", [], replace=True)
    put("modules.farm.zones", [{"name": "Field", "points": [[.1, .1], [.3, .1], [.3, .4]]}], replace=True)
    put("modules.theft.boxes", [{"name": "Cash box: main", "box": [.1, .2, .3, .1]}], replace=True)
    assert "# 3. people in a zone" in text and yaml.safe_load(text)["modules"]["work"]["idle_seconds"] == 45
    assert c.get("/api/config").json["modules"]["farm"]["zones"][0]["name"] == "Field"
    ok(c.put("/api/config", json={"path": "../etc", "value": 1}), 400)
    put("events.telegram", {"bot_token": "123:SECRETTOKEN", "chat_id": "42"})
    shown = c.get("/api/config").json["events"]["telegram"]["bot_token"]
    assert "SECRET" not in shown
    put("events.telegram", {"bot_token": shown, "chat_id": "43"})
    assert yaml.safe_load((tmp / "config.yaml").read_text())["events"]["telegram"]["bot_token"] == "123:SECRETTOKEN"


def test_theft_and_watchlist():
    (tmp / "live/status.json").write_text(json.dumps({"counts": {"theft": {"phase": "locked", "items": []}}}))
    assert ok(c.get("/api/theft")).json["theft"]["phase"] == "locked"
    ok(c.get("/api/theft/item/I1.jpg"))
    ok(c.get("/api/theft/item/..%2Fstatus.json"), 404)
    ok(c.post("/api/theft/lock"))
    ok(c.post("/api/theft/burn"), 400)
    assert json.loads(next((tmp / "live/commands").glob("*.json")).read_text()) == {"module": "theft", "action": "lock"}
    assert ok(c.post("/api/plates/watchlist", json={"watchlist": "mh 12 ab 1234, dl-3c-ab-0001"})).json["watchlist"] == ["DL3CAB0001", "MH12AB1234"]


def test_events():
    (tmp / "events").mkdir()
    (tmp / "captures").mkdir()
    shutil.copy(ROOT / "tests/samples/people.jpg", tmp / "captures/a.jpg")
    with open(tmp / f"events/{DAY}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["timestamp", "module", "type", "severity", "message", "track_id", "snapshot", "crop", "data"])
        w.writerow([f"{DAY} 10:00:00", "farm", "cattle_entry", "alert", "Cattle (cow) entered Field", 3, str(tmp / "captures/a.jpg"), "", "{}"])
        w.writerow([f"{DAY} 10:01:00", "plates", "plate_read", "info", "Car GJ06AB1234", 4, "", "", '{"plate": "GJ06AB1234"}'])
    r = ok(c.get("/api/events?severity=alert")).json
    assert len(r["rows"]) == 1 and r["rows"][0]["snapshot"] == "a.jpg"
    assert len(c.get("/api/events?module=plates&q=gj06").json["rows"]) == 1
    ok(c.get("/captures/a.jpg"))
    ok(c.get("/captures/..%2Fconfig.yaml"), 404)
    ok(c.get("/api/events?date=x"), 400)
    assert b"cattle_entry" in ok(c.get("/api/events.csv")).data


def test_file_test():
    put("modules.farm.zones", [], replace=True)
    r = c.post("/api/test", data={"file": (open(ROOT / "tests/samples/people.mp4", "rb"), "people.mp4"), "feature": "farm"}, content_type="multipart/form-data")
    tid = ok(r).json["id"]
    for _ in range(300):
        s = c.get(f"/api/test/{tid}").json
        if not s["running"]:
            break
        time.sleep(.2)
    assert s["result"], s["log"]
    ev = s["result"]["events"]
    assert s["result"]["modules"] == ["farm"] and ev
    ok(c.get(f"/api/test/{tid}/captures/{ev[0]['snapshot']}"))
    ok(c.get(f"/api/test/{tid}/last.jpg"))
    ok(c.get(f"/api/test/{tid}/captures/..%2F..%2Fmeta.json"), 404)
    ok(c.post("/api/test", data={"file": (io.BytesIO(b"x"), "evil.exe")}, content_type="multipart/form-data"), 400)
    ok(c.post("/api/streamtest", json={"url": "file:///etc/passwd"}), 400)
    ok(c.get("/api/test/zzzzzzzzzzzz"), 404)


def test_password():
    put("web", {"password": "pw123"})
    d = S.app.test_client()
    ok(d.get("/api/status"), 401)
    assert d.get("/").status_code == 302
    ok(d.post("/login", data={"password": "nope"}), 401)
    assert d.post("/login", data={"password": "pw123"}).status_code == 302
    ok(d.get("/api/status"))
