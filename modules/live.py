"""The link between the camera program and the dashboard (webui/), through files in RAM (web.live_dir):
  live.jpg + status.json   newest marked picture and state (written here)
  items/ID.jpg             screenshots of the locked items (written by theft.py)
  commands/*.json          buttons pressed in the dashboard, for example {"module": "theft", "action": "lock"} (read here)"""
import json
import os
from pathlib import Path

import cv2


class LiveLink:
    def __init__(self, cfg, base):
        self.dir = Path(cfg.get("live_dir", "/dev/shm/pi-motion-cam"))
        self.width, self.every, self.last = int(cfg.get("live_width", 960)), 1.0 / max(0.5, float(cfg.get("live_fps", 5))), 0.0
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.dir = Path(base) / ".live"
            self.dir.mkdir(exist_ok=True)

    def due(self, ts):
        return ts - self.last >= self.every

    def _write(self, name, data):
        tmp = self.dir / (name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, self.dir / name)

    def publish(self, img, ts, status):
        self.last = ts
        h, w = img.shape[:2]
        if w > self.width:
            img = cv2.resize(img, (self.width, int(h * self.width / w)), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if ok:
            self._write("live.jpg", buf.tobytes())
        self._write("status.json", json.dumps(status, default=str).encode())

    def commands(self):
        out = []
        for p in sorted((self.dir / "commands").glob("*.json")):
            try:
                out.append(json.loads(p.read_text()))
            except (OSError, ValueError):
                pass
            p.unlink(missing_ok=True)
        return [c for c in out if isinstance(c, dict)]
