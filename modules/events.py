"""Event log: one CSV per day, a marked photo for every event, Telegram alerts (per feature, with a cooldown), daily summary."""
import csv
import json
import logging
import queue
import threading
import time
from datetime import datetime

import cv2
import requests

from .base import now_str

log = logging.getLogger("motioncam")
FIELDS = ["timestamp", "module", "type", "severity", "message", "track_id", "snapshot", "crop", "data"]


class Telegram:
    def __init__(self, cfg):
        self.token, self.chat = cfg.get("bot_token"), cfg.get("chat_id")
        self.enabled = cfg.get("enabled", True) and bool(self.token and self.chat)
        self.q = queue.Queue(maxsize=50)
        if self.enabled:
            threading.Thread(target=self._worker, daemon=True).start()
        else:
            log.info("Telegram is off or not set up")

    def send(self, caption, photo_path=None):
        if self.enabled:
            try:
                self.q.put_nowait((caption, photo_path))
            except queue.Full:
                log.warning("Telegram queue full; dropping alert")

    def _worker(self):
        while True:
            caption, path = self.q.get()
            base = f"https://api.telegram.org/bot{self.token}"
            try:
                if path:
                    with open(path, "rb") as f:
                        r = requests.post(f"{base}/sendPhoto", data={"chat_id": self.chat, "caption": caption[:1024]},
                                          files={"photo": f}, timeout=30)
                else:
                    r = requests.post(f"{base}/sendMessage", data={"chat_id": self.chat, "text": caption[:4000]}, timeout=30)
                if not r.ok:
                    log.error("Telegram error %s: %s", r.status_code, r.text[:200])
            except requests.RequestException as e:
                log.error("Telegram send failed: %s", e)


class EventBus:
    def __init__(self, cfg, base, module_cfgs):
        self.base = base
        self.dir = base / cfg.get("events_dir", "events")
        self.snap_dir = base / cfg.get("snapshot_dir", "captures")
        self.dir.mkdir(parents=True, exist_ok=True)
        self.snap_dir.mkdir(parents=True, exist_ok=True)
        self.quality = cfg.get("jpeg_quality", 90)
        self.default_cooldown = cfg.get("default_cooldown_seconds", 30)
        self.module_cfgs = module_cfgs
        self.last_sent, self.n = {}, 0
        self.telegram = Telegram(cfg.get("telegram", {}))

    def _save(self, name, img):
        path = self.snap_dir / name
        cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, self.quality])
        return path

    def emit(self, events, frame=None):
        if not events:
            return
        now, shared, rows = datetime.now(), None, []
        for e in events:
            self.n += 1
            stem = f"{now:%Y%m%d_%H%M%S}_{self.n:04d}_{e.module}"
            if e.photo is not None:
                photo = self._save(stem + ".jpg", e.photo)
            elif frame is not None:
                photo = shared = shared or self._save(stem + ".jpg", frame)       # events of one moment share the picture
            else:
                photo = None
            crop = self._save(stem + "_crop.jpg", e.crop) if e.crop is not None and getattr(e.crop, "size", 0) else None
            rows.append([now.strftime("%Y-%m-%d %H:%M:%S"), e.module, e.type, e.severity, e.message, e.track_id or "", photo or "", crop or "", json.dumps(e.data)])
            log.info("[%s/%s] %s", e.module, e.type, e.message)
            self._telegram(e, photo or crop)
        path = self.dir / f"{now:%Y-%m-%d}.csv"
        if path.exists():
            with open(path, newline="") as f:
                if next(csv.reader(f), None) != FIELDS:
                    path.replace(path.with_suffix(".old.csv"))                    # written by an older version
        new = not path.exists()
        with open(path, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(FIELDS)
            w.writerows(rows)

    def _telegram(self, e, photo):
        mc = self.module_cfgs.get(e.module) or {}
        if not mc.get("telegram", True) or e.severity == "info":
            return
        key = (e.module, e.type, e.data.get("item") or e.data.get("plate") or e.data.get("person"))
        if time.time() - self.last_sent.get(key, 0) < mc.get("telegram_cooldown_seconds", self.default_cooldown):
            return
        self.last_sent[key] = time.time()
        self.telegram.send(f"{e.message}\n{now_str()}", photo)


class DailySummary:
    """Collects per-module counts; writes summaries/YYYY-MM-DD.json and sends a Telegram text at send_time."""

    def __init__(self, cfg, base, bus):
        self.enabled = cfg.get("enabled", True)
        self.send_time = cfg.get("send_time", "21:00")
        self.dir = base / cfg.get("dir", "summaries")
        self.dir.mkdir(parents=True, exist_ok=True)
        self.bus, self.sent_day, self.day = bus, None, datetime.now().strftime("%Y-%m-%d")

    def build(self, modules):
        data = {"date": self.day, "generated": now_str(), "modules": {m.name: m.summary() for m in modules}}
        csv_path = self.bus.dir / f"{self.day}.csv"
        if csv_path.exists():
            with open(csv_path) as f:
                rows = list(csv.DictReader(f))
            by = {}
            for r in rows:
                by[r["module"]] = by.get(r["module"], 0) + 1
            data["events_total"], data["events_by_module"] = len(rows), by
        return data

    @staticmethod
    def text(data):
        lines = [f"📊 Daily summary {data['date']}", f"Events: {data.get('events_total', 0)}"]
        for m, c in data["modules"].items():
            if c:
                lines.append(f"• {m}: " + ", ".join(f"{k} {v}" for k, v in c.items() if isinstance(v, (int, float, str))))
        return "\n".join(lines)

    def write(self, modules):
        data = self.build(modules)
        (self.dir / f"{self.day}.json").write_text(json.dumps(data, indent=2, default=str))
        return data

    def tick(self, modules):
        if not self.enabled:
            return
        now = datetime.now()
        today = now.strftime("%Y-%m-%d")
        if now.strftime("%H:%M") >= self.send_time and self.sent_day != today and self.day == today:
            self.sent_day = today
            self.bus.telegram.send(self.text(self.write(modules)))
        if today != self.day:  # midnight rollover
            self.write(modules)
            self.day = today
            for m in modules:
                m.reset_day()
