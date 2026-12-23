"""main.py as the camera service, with a stand-in for picamera2: live picture, commands from the dashboard, reload of config.yaml."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
FAKE = '''
import cv2, numpy as np, time
class Picamera2:
    def create_video_configuration(self, main, lores, controls): return {"main": main, "lores": lores}
    def configure(self, c): self.c = c
    def start(self): self.img = cv2.resize(cv2.imread(%r), self.c["main"]["size"])
    def stop(self): pass
    def capture_array(self, s):
        if s != "lores": return self.img.copy()
        time.sleep(0.05); w, h = self.c["lores"]["size"]; g = cv2.cvtColor(cv2.resize(self.img, (w, h)), cv2.COLOR_BGR2GRAY)
        return np.vstack([g, np.zeros((h // 2, w), np.uint8)])
''' % str(ROOT / "tests/samples/gen_table.jpg")


def wait(fn, secs=40):
    end = time.time() + secs
    while time.time() < end:
        try:
            v = fn()
            if v:
                return v
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(.2)
    raise AssertionError("timed out")


def test_service(tmp_path):
    (tmp_path / "picamera2").mkdir()
    (tmp_path / "picamera2/__init__.py").write_text(FAKE)
    live, path = tmp_path / "live", tmp_path / "config.yaml"
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    cfg["web"]["live_dir"], cfg["camera"]["warmup_seconds"], cfg["summary"]["dir"] = str(live), 0, str(tmp_path / "sum")
    cfg["events"].update(events_dir=str(tmp_path / "ev"), snapshot_dir=str(tmp_path / "cap"))
    cfg["modules"]["farm"]["enabled"], cfg["modules"]["theft"]["enabled"] = False, True
    path.write_text(yaml.safe_dump(cfg))
    with open(tmp_path / "log", "w") as log:
        p = subprocess.Popen([sys.executable, "main.py"], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(tmp_path), "PMC_CONFIG": str(path)}, stdout=log, stderr=log)
    status = lambda: json.loads((live / "status.json").read_text())
    theft = lambda: status()["counts"]["theft"]
    try:
        wait(lambda: theft()["phase"] == "locked")
        assert (live / "live.jpg").stat().st_size > 5000 and theft()["locked"] >= 8 and len(list((live / "items").glob("*.jpg"))) == theft()["locked"]
        (live / "commands").mkdir(exist_ok=True)
        (live / "commands/1.json").write_text('{"module": "theft", "action": "unlock"}')
        wait(lambda: theft()["phase"] == "off")
        (live / "commands/2.json").write_text('{"module": "theft", "action": "lock"}')
        wait(lambda: theft()["phase"] == "locked")
        cfg["modules"]["farm"]["enabled"] = True                 # switching on another feature must not drop the lock
        path.write_text(yaml.safe_dump(cfg))
        wait(lambda: status()["modules"] == ["farm", "theft"])
        assert theft()["phase"] == "locked"
    finally:
        p.terminate()
        p.wait(20)
    text = (tmp_path / "log").read_text()
    assert "Traceback" not in text and text.count("[theft/locked]") == 2, text[-2000:]
