#!/usr/bin/env python3
"""Pi Motion Cam: smart camera with 4 features (farm, theft, work, plates) for Raspberry Pi and Linux.

  python main.py                                    camera (Pi camera, or a USB / network camera set in config.yaml camera.source)
  python main.py --source FILE|URL --out DIR        one video file or live stream, with its own output folder
  python main.py --source clip.mp4 --feature farm --out out"""
import argparse
import json
import logging
import os
import signal
import time
from pathlib import Path

import yaml

from modules import REGISTRY, testrun
from modules.filesource import EndOfFile, FileSource
from modules.pipeline import Pipeline
from modules.streamsource import StreamError, StreamSource, is_stream_url

BASE = Path(__file__).resolve().parent
log = logging.getLogger("motioncam")


def config_path():
    return Path(os.environ.get("PMC_CONFIG") or BASE / "config.yaml")


def load_config(path=None):
    with open(path or config_path()) as f:
        cfg = yaml.safe_load(f) or {}
    tg = (cfg.setdefault("events", {})).setdefault("telegram", {})
    tg["bot_token"] = os.environ.get("TELEGRAM_BOT_TOKEN") or tg.get("bot_token", "")
    tg["chat_id"] = os.environ.get("TELEGRAM_CHAT_ID") or tg.get("chat_id", "")
    return cfg


def open_source(args, cam):
    """Pi camera, USB camera, network camera, video file or stream: all answer capture_array("lores" | "main")."""
    src = args.source or str(cam.get("source") or "picamera")
    if is_stream_url(src):
        return StreamSource(src, duration=args.duration)
    if args.source:
        return FileSource(src, args.frames)
    if src != "picamera":
        from modules.usbcamera import UsbCamera
        return UsbCamera(src, cam)
    from picamera2 import Picamera2
    return Picamera2()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--summary", action="store_true", help="print today's summary and exit")
    ap.add_argument("--source", help="video / image file or stream URL (rtsp://, http(s) HLS / MJPEG, YouTube) instead of the camera")
    ap.add_argument("--feature", choices=list(REGISTRY), help="with --source: run only this feature")
    ap.add_argument("--duration", type=float, default=0, help="streams: stop after N seconds (0 = until Ctrl+C)")
    ap.add_argument("--out", default="test_out", help="with --source: folder for events, photos and result.json")
    ap.add_argument("--frames", type=int, default=10, help="still image: repeat it N times")
    ap.add_argument("--telegram", action="store_true", help="with --source: also send Telegram alerts")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg, out = load_config(), Path(args.out).resolve()

    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)          # stop -> open work is still reported and result.json written
    if args.source:
        cfg = testrun.redirect(cfg, out, args.telegram)
        if args.feature:
            cfg = testrun.only(cfg, args.feature)
    pipe = Pipeline(cfg, BASE)
    if args.summary:
        print(json.dumps(pipe.summary.build(pipe.modules), indent=2, default=str))
        return

    cam = cfg.get("camera") or {}
    src = open_source(args, cam)
    conf = src.create_video_configuration(main={"size": tuple(cam.get("main_size", [1920, 1080])), "format": "RGB888"},      # RGB888 is BGR-ordered
                                          lores={"size": tuple(cam.get("lores_size", [320, 240])), "format": "YUV420"},
                                          controls={"FrameRate": cam.get("framerate", 10)})
    src.configure(conf)
    src.start()
    if not args.source:
        time.sleep(cam.get("warmup_seconds", 2))
    clock, (lw, lh) = getattr(src, "clock", time.time), conf["lores"]["size"]
    mtime, checked, ts, code = config_path().stat().st_mtime, 0.0, clock(), 0
    log.info("Running: %s", ", ".join(m.name for m in pipe.modules) or "no feature")
    try:
        while True:
            gray = src.capture_array("lores")[:lh, :lw]
            ts = clock()
            if not args.source and ts - checked > 2:
                checked = ts
                try:
                    if config_path().stat().st_mtime != mtime:
                        mtime = config_path().stat().st_mtime
                        pipe.configure(load_config())
                        log.info("config.yaml reloaded: %s", ", ".join(m.name for m in pipe.modules) or "no feature")
                except Exception as e:
                    log.error("config.yaml not reloaded, keeping the old settings: %s", e)
            pipe.tick(gray, ts, lambda: src.capture_array("main"), src)
    except EndOfFile:
        log.info("Finished: end of the %s", "stream time" if is_stream_url(args.source) else "file")
    except StreamError as e:
        log.error("Stream failed: %s", e)
        code = 2
    except KeyboardInterrupt:
        log.info("Stopping")
    finally:
        pipe.finish(ts, src)
        if args.source:
            testrun.write_result(out, src, pipe.modules, pipe.bus)
        else:
            pipe.summary.write(pipe.modules)
        src.stop()
    raise SystemExit(code)


if __name__ == "__main__":
    main()
