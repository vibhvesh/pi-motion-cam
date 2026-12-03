#!/usr/bin/env python3
"""Pi Motion Cam — modular smart camera for Raspberry Pi 5.

lores stream -> motion + cheap scene modules (tamper) every frame
detection tick -> detector (HOG / MobileNet-SSD) -> tracker -> optional pose -> modules -> event bus (CSV, snapshot, Telegram)
"""
import argparse
import logging
import os
import time
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import yaml

from modules import load_modules
from modules.base import Frame, Module, put_label
from modules.detectors import make_detector, night_enhance
from modules.events import DailySummary, EventBus
from modules.pose import make_pose
from modules.tracker import Tracker

BASE = Path(__file__).resolve().parent
log = logging.getLogger("motioncam")
COLORS = {"person": (0, 255, 0)}


def load_config(path=None):
    path = path or os.environ.get("PMC_CONFIG") or BASE / "config.yaml"
    with open(path) as f:
        cfg = yaml.safe_load(f) or {}
    tg = cfg.setdefault("events", {}).setdefault("telegram", {})
    tg["bot_token"] = os.environ.get("TELEGRAM_BOT_TOKEN") or tg.get("bot_token", "")
    tg["chat_id"] = os.environ.get("TELEGRAM_CHAT_ID") or tg.get("chat_id", "")
    from modules.presets import apply_preset
    return apply_preset(cfg)


class MotionDetector:
    def __init__(self, c):
        self.thr = c.get("pixel_threshold", 25)
        self.min_area = c.get("min_area", 800)
        b = int(c.get("blur", 21))
        self.blur = b if b % 2 else b + 1
        self.prev = None

    def update(self, gray):
        g = cv2.GaussianBlur(gray, (self.blur, self.blur), 0)
        if self.prev is None:
            self.prev = g
            return False, 0, None
        diff = cv2.absdiff(self.prev, g)
        self.prev = g
        _, mask = cv2.threshold(diff, self.thr, 255, cv2.THRESH_BINARY)
        mask = cv2.dilate(mask, None, iterations=2)
        changed = int(cv2.countNonZero(mask))
        return changed >= self.min_area, changed, mask


def annotate(img, dets, modules):
    for d in dets:
        x, y, w, h = d.box
        c = COLORS.get(d.cls, (0, 200, 255))
        cv2.rectangle(img, (x, y), (x + w, y + h), c, 3)
        put_label(img, f"{d.cls} #{d.track_id} {d.conf:.2f}", (x, max(30, y - 10)), c, 0.7)
    for m in modules:
        m.draw(img)
    put_label(img, time.strftime("%Y-%m-%d %H:%M:%S"), (20, img.shape[0] - 20), (255, 255, 255), 0.9)
    return img


class LivePublisher:
    """Shares the annotated frame + status with the web dashboard (webui/) via files in RAM (/dev/shm)."""

    def __init__(self, c):
        self.dir = Path(c.get("live_dir", "/dev/shm/pi-motion-cam"))
        self.width, self.iv = int(c.get("live_width", 960)), 1.0 / max(0.5, float(c.get("live_fps", 5)))
        self.last = 0.0
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.dir = BASE / ".live"
            self.dir.mkdir(exist_ok=True)

    def due(self, ts):
        return ts - self.last >= self.iv

    def publish(self, img, ts, status):
        import json
        self.last = ts
        h, w = img.shape[:2]
        if w > self.width:
            img = cv2.resize(img, (self.width, int(h * self.width / w)), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if ok:
            tmp = self.dir / "live.jpg.tmp"
            tmp.write_bytes(buf.tobytes())
            os.replace(tmp, self.dir / "live.jpg")
        tmp = self.dir / "status.json.tmp"
        tmp.write_text(json.dumps(status, default=str))
        os.replace(tmp, self.dir / "status.json")


def test_config(cfg, out, telegram):
    """Redirect every output of a file test into `out` so the live service's data is never touched."""
    out.mkdir(parents=True, exist_ok=True)
    ev = cfg.setdefault("events", {})
    ev["events_dir"], ev["snapshot_dir"] = str(out / "events"), str(out / "captures")
    ev.setdefault("telegram", {})["enabled"] = bool(telegram and ev.get("telegram", {}).get("enabled"))
    cfg["summary"] = {"enabled": False, "dir": str(out / "summaries")}
    web = cfg.setdefault("web", {})
    web["live_dir"], web["live_fps"] = str(out / "live"), 5
    for name, mc in (cfg.get("modules") or {}).items():
        if not mc:
            continue
        if name == "attendance":
            mc["known_faces_dir"] = str(BASE / mc.get("known_faces_dir", "known_faces"))   # read the real enrolled faces
            mc["unknown_faces_dir"], mc["dir"] = str(out / "unknown_faces"), str(out / "attendance")
            mc["min_interval_seconds"] = 0
        if name == "plates":
            mc["dir"] = str(out / "plates")
        mc["active_hours"] = ""   # a test should not depend on the time of day
    return cfg


def write_test_result(out, src, modules, bus):
    import csv
    import json
    rows = []
    for p in sorted(Path(bus.dir).glob("*.csv")):
        with open(p) as f:
            rows += list(csv.DictReader(f))
    res = {"file": getattr(src, "label", None) or Path(getattr(src, "path", "")).name, "progress": getattr(src, "progress", None),
           "modules": [m.name for m in modules], "summary": {m.name: m.summary() for m in modules},
           "events": rows, "finished": time.time()}
    (out / "result.json").write_text(json.dumps(res, indent=2, default=str))
    log.info("Test result: %d event(s) -> %s", len(rows), out / "result.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", action="store_true", help="print today's summary JSON and exit")
    ap.add_argument("--source", help="TEST: run an image/video file OR a live stream URL (rtsp://, http(s) HLS/MJPEG, YouTube) "
                                     "through the pipeline instead of the camera")
    ap.add_argument("--duration", type=float, default=0, help="TEST (streams): stop after N seconds (0 = until Ctrl+C / Stop)")
    ap.add_argument("--out", help="TEST: output dir for events/captures/attendance/plates/live (required with --source)")
    ap.add_argument("--frames", type=int, default=10, help="TEST: repeat a still image N times (tracking needs several frames)")
    ap.add_argument("--telegram", action="store_true", help="TEST: also send Telegram alerts (off by default)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    if args.source:
        import signal
        signal.signal(signal.SIGTERM, lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))  # stop -> still write result.json
        cfg = test_config(cfg, Path(args.out or "test_out").resolve(), args.telegram)
    cam_c, mot_c, det_c = cfg.get("camera", {}), cfg.get("motion", {}), cfg.get("detector", {})
    ctx = SimpleNamespace(base=BASE, min_motion_area=mot_c.get("min_area", 800))
    modules = load_modules(cfg.get("modules", {}), ctx)
    bus = EventBus(cfg.get("events", {}), BASE, cfg.get("modules", {}) or {})
    summary = DailySummary(cfg.get("summary", {}), BASE, bus)
    if args.summary:
        import json
        print(json.dumps(summary.build(modules), indent=2))
        return
    if not modules:
        log.warning("No modules enabled in config.yaml (modules: ...). Only motion will be computed.")

    if args.source:
        from modules.filesource import EndOfFile
        from modules.streamsource import StreamSource, is_stream_url
        if is_stream_url(args.source):
            picam = StreamSource(args.source, duration=args.duration)
        else:
            from modules.filesource import FileSource
            picam = FileSource(args.source, args.frames)
    else:
        from picamera2 import Picamera2
        picam = Picamera2()

        class EndOfFile(Exception):
            pass
    conf = picam.create_video_configuration(
        main={"size": tuple(cam_c.get("main_size", [2304, 1296])), "format": "RGB888"},
        lores={"size": tuple(cam_c.get("lores_size", [320, 240])), "format": "YUV420"},
        controls={"FrameRate": cam_c.get("framerate", 10)})
    picam.configure(conf)
    picam.start()
    if not args.source:
        time.sleep(mot_c.get("warmup_seconds", 2))
    clock = getattr(picam, "clock", time.time)
    lw, lh = conf["lores"]["size"]

    motion = MotionDetector(mot_c)
    det_modules = [m for m in modules if type(m).process is not Module.process]  # modules that need full frames
    detector = make_detector(det_c, BASE) if any(m.needs_detection for m in det_modules) else None
    pose = make_pose(cfg.get("pose", {}), BASE) if any(m.needs_pose for m in modules) else None
    tracker = Tracker(det_c.get("track_lost_seconds", 3.5))
    active_iv, idle_iv = det_c.get("interval_seconds", 0.3), det_c.get("idle_interval_seconds", 2.0)
    conf_thr, night_c = det_c.get("confidence", 0.4), det_c.get("night", {})
    last_det, was_active = 0.0, False
    live = LivePublisher(cfg.get("web", {}) or {})
    cfg_path = Path(os.environ.get("PMC_CONFIG") or BASE / "config.yaml")
    cfg_mtime, cfg_check, started = cfg_path.stat().st_mtime, 0.0, time.time()
    last_dets = []

    def reload_config():
        """Hot-reload: rebuild modules/event bus (and detector/pose if needed) when config.yaml changes.
        camera.* changes need a service restart (the dashboard offers 'Save & restart')."""
        nonlocal cfg, modules, bus, summary, det_modules, detector, pose, active_iv, idle_iv, conf_thr, night_c, motion
        try:
            new = load_config()
        except Exception as e:
            log.error("config.yaml reload failed (keeping old config): %s", e)
            return
        old_det = cfg.get("detector", {})
        cfg = new
        summary.write(modules)
        modules = load_modules(cfg.get("modules", {}), SimpleNamespace(base=BASE, min_motion_area=cfg.get("motion", {}).get("min_area", 800)))
        bus = EventBus(cfg.get("events", {}), BASE, cfg.get("modules", {}) or {})
        summary = DailySummary(cfg.get("summary", {}), BASE, bus)
        motion = MotionDetector(cfg.get("motion", {}))
        d = cfg.get("detector", {})
        det_modules = [m for m in modules if type(m).process is not Module.process]
        need_det = any(m.needs_detection for m in det_modules)
        if need_det and (detector is None or d.get("type") != old_det.get("type") or d.get("model_dir") != old_det.get("model_dir")):
            detector = make_detector(d, BASE)
        elif not need_det:
            detector = None
        if any(m.needs_pose for m in modules) and pose is None:
            pose = make_pose(cfg.get("pose", {}), BASE)
        active_iv, idle_iv = d.get("interval_seconds", 0.3), d.get("idle_interval_seconds", 2.0)
        conf_thr, night_c = d.get("confidence", 0.4), d.get("night", {})
        log.info("config.yaml reloaded: %d module(s) enabled", len(modules))

    log.info("Running with %d module(s); detector=%s pose=%s", len(modules),
             type(detector).__name__ if detector else None, bool(pose))

    def status(ts, moved, area):
        return {"ts": ts, "started": started, "modules": [m.name for m in modules],
                "counts": {m.name: m.summary() for m in modules}, "motion": bool(moved), "motion_area": int(area),
                "detector": type(detector).__name__ if detector else None, "progress": getattr(picam, "progress", None), "tracks": len(tracker.tracks) if hasattr(tracker, "tracks") else None}

    try:
        while True:
            yuv = picam.capture_array("lores")
            gray = yuv[:lh, :lw]
            ts = clock()
            if not args.source and ts - cfg_check > 2:
                cfg_check = ts
                try:
                    mt = cfg_path.stat().st_mtime
                except OSError:
                    mt = cfg_mtime
                if mt != cfg_mtime:
                    cfg_mtime = mt
                    reload_config()
            moved, area, mask = motion.update(gray)
            lores_events = []
            for m in modules:
                lores_events += m.on_lores(gray, mask, area, ts)
            summary.tick(modules)
            interval = active_iv if (moved or was_active) else idle_iv
            if ts - last_det < interval:
                if live.due(ts):
                    frame = np.ascontiguousarray(picam.capture_array("main"))
                    live.publish(annotate(frame, last_dets, modules), ts, status(ts, moved, area))
                if lores_events:
                    frame = np.ascontiguousarray(picam.capture_array("main"))
                    bus.emit(lores_events, annotate(frame, [], modules))
                continue
            last_det = ts
            frame = np.ascontiguousarray(picam.capture_array("main"))  # RGB888 is BGR-ordered -> OpenCV-ready
            dark = float(gray.mean()) < night_c.get("dark_brightness", 50)
            det_img = night_enhance(frame) if (dark and night_c.get("enhance", True)) else frame
            thr = (night_c.get("confidence") or conf_thr * night_c.get("confidence_scale", 0.75)) if dark else conf_thr
            dets = detector.detect(det_img, thr) if detector else []
            tracks = tracker.update(dets, ts, frame.shape[1])
            was_active = bool(dets)
            last_dets = dets
            if pose:
                for t in sorted((t for t in tracks.values() if t.cls == "person"), key=lambda t: -t.box[2] * t.box[3])[:pose.max_people]:
                    t.pose = pose.estimate(frame, t.box)
                    if t.pose:
                        t.pose_hist.append((ts, t.pose))
            f = Frame(ts, frame, gray, mask, area if moved else 0, dets, tracks, (lw, lh))
            events = list(lores_events)
            for m in det_modules:
                try:
                    events += m.process(f)
                except Exception:
                    log.exception("Module %s crashed on a frame", m.name)
            if events or live.due(ts):
                shown = annotate(frame.copy(), dets, modules)
                if events:
                    bus.emit(events, shown)
                if live.due(ts):
                    live.publish(shown, ts, status(ts, moved, area))
            if moved and events:
                motion.prev = None
    except EndOfFile:
        log.info("End of test %s", "stream (duration reached)" if args.source and "://" in args.source else "file")
    except Exception as e:
        if type(e).__name__ != "StreamError":
            raise
        log.error("Stream failed: %s", e)   # result.json is still written below
        raise SystemExit(2)
    except KeyboardInterrupt:
        log.info("Stopping")
    finally:
        if args.source:
            write_test_result(Path(args.out or "test_out").resolve(), picam, modules, bus)
        else:
            summary.write(modules)
        picam.stop()


if __name__ == "__main__":
    main()
