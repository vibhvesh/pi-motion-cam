"""StreamSource: drop-in replacement for Picamera2 that feeds a LIVE network stream through main.py's pipeline.

Accepts rtsp:// (IP cameras), http(s) HLS .m3u8 / MJPEG / direct video URLs, and YouTube watch/live URLs
(resolved to a direct HLS URL with yt-dlp). Used by `main.py --source URL --out DIR` and the dashboard's
📡 Live stream test. Same surface as modules/filesource.py so main.py does not care where frames come from.

Design (kept simple so it is easy to debug):
  * a reader thread always holds only the NEWEST decoded frame -> the pipeline analyses "now", never a growing backlog
  * if the stream drops / stalls (no frame for `stall_seconds`) it reconnects with backoff (1,2,4..10 s)
  * YouTube direct URLs expire (~6 h) and are IP-bound -> re-resolved with yt-dlp on every reconnect
  * time is wall-clock (it is live), `duration` (s) ends the run cleanly with EndOfFile -> result.json is written
"""
import logging
import os
import shutil
import subprocess
import threading
import time

import cv2
import numpy as np

from modules.filesource import EndOfFile
from modules.streamurls import is_stream_url, kind_of, load_samples  # noqa: F401  (cv2-free helpers)

log = logging.getLogger("motioncam.stream")


class StreamError(Exception):
    pass


YT_CLIENTS = [None, "mweb", "web_safari"]   # default first; mweb often still works when YouTube says "confirm you're not a bot"


def resolve_youtube(url, max_height=720, timeout=60):
    """YouTube page URL -> direct stream URL (HLS for live). Uses the yt_dlp module if installed, else the yt-dlp binary.
    Tries a couple of YouTube player clients, and PMC_YTDLP_COOKIES (a cookies.txt) if set."""
    fmt = f"bv*[height<={max_height}]/b[height<={max_height}]/b"   # video-only is fine: we never need the audio
    node = not shutil.which("deno") and shutil.which("node")
    cookies = os.environ.get("PMC_YTDLP_COOKIES")
    errors = []
    try:
        import yt_dlp
        for client in YT_CLIENTS:
            opts = {"format": fmt, "quiet": True, "no_warnings": True, "noplaylist": True}
            if cookies:
                opts["cookiefile"] = cookies
            if node:
                opts["js_runtimes"] = {"node": {}}
            if client:
                opts["extractor_args"] = {"youtube": {"player_client": [client]}}
            try:
                with yt_dlp.YoutubeDL(opts) as y:
                    info = y.extract_info(url, download=False)
                direct = info.get("url") or (info.get("requested_formats") or [{}])[0].get("url")
                if direct:
                    return direct, info.get("is_live"), info.get("title")
            except Exception as e:
                errors.append(f"{client or 'default'}: {e}")
    except ImportError:
        pass
    exe = os.environ.get("PMC_YTDLP") or shutil.which("yt-dlp")
    if not exe:
        raise StreamError("YouTube needs yt-dlp: ./venv/bin/pip install -U yt-dlp" + (f" ({errors[-1][:200]})" if errors else ""))
    for client in YT_CLIENTS:
        cmd = [exe, "-g", "--no-playlist", "-f", fmt]
        if cookies:
            cmd += ["--cookies", cookies]
        if node:
            cmd += ["--js-runtimes", "node"]
        if client:
            cmd += ["--extractor-args", f"youtube:player_client={client}"]
        r = subprocess.run(cmd + [url], capture_output=True, text=True, timeout=timeout)
        lines = [l for l in r.stdout.splitlines() if l.startswith("http")]
        if lines:
            if client:
                log.info("YouTube resolved with player_client=%s", client)
            return lines[0], None, None
        errors.append(f"{client or 'default'}: " + (r.stderr.strip().splitlines() or ["?"])[-1][:200])
    raise StreamError("yt-dlp could not resolve the URL: " + " | ".join(errors)[-600:])


class StreamSource:
    def __init__(self, url, duration=0, max_width=1280, stall_seconds=40, connect_timeout=90, max_height=720):
        if not is_stream_url(url):
            raise ValueError(f"not a stream URL: {url}")
        self.url, self.path, self.label = url, url, url
        self.kind = kind_of(url)
        self.duration, self.max_width, self.max_height = float(duration or 0), max_width, max_height
        self.stall_seconds, self.connect_timeout = stall_seconds, connect_timeout
        self.t0 = time.time()
        self.t_first = None   # duration counts from the first frame, so a slow connect doesn't eat the test
        self.title = None
        self.frame, self.seq, self.used_seq = None, 0, 0
        self.decoded, self.analysed, self.reconnects, self.connected = 0, 0, 0, False
        self.last_error, self.last_frame_t, self.src_fps = "", 0.0, 0.0
        self._lock, self._new = threading.Lock(), threading.Condition()
        self._stop = threading.Event()
        self._thread = None
        self.lores_size = (320, 240)

    # ---------- connection ----------
    def _open(self):
        direct = self.url
        if self.kind == "youtube":
            direct, live, title = resolve_youtube(self.url, self.max_height)
            self.title = title or self.title
            log.info("YouTube resolved%s -> %s…", " (live)" if live else "", direct[:80])
        if self.kind == "rtsp":   # TCP is far more reliable than UDP over Wi-Fi / NAT
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"
        else:
            os.environ.pop("OPENCV_FFMPEG_CAPTURE_OPTIONS", None)
        try:   # open/read timeouts so a dead stream can't hang the reader forever (OpenCV >= 4.5.2)
            cap = cv2.VideoCapture(direct, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 20000,
                                                            cv2.CAP_PROP_READ_TIMEOUT_MSEC, self.stall_seconds * 1000])
        except (AttributeError, TypeError, cv2.error):
            cap = cv2.VideoCapture(direct, cv2.CAP_FFMPEG)
        if not cap.isOpened():
            cap.release()
            raise StreamError(f"OpenCV/FFmpeg could not open the {self.kind} stream")
        fps = cap.get(cv2.CAP_PROP_FPS)
        self.src_fps = fps if 1 <= fps <= 120 else 0.0
        return cap

    def _reader(self):
        backoff, cap, next_t = 1.0, None, 0.0
        while not self._stop.is_set():
            if cap is None:
                try:
                    cap = self._open()
                    self.connected, backoff = True, 1.0
                    self.last_frame_t = next_t = time.time()
                    log.info("Stream connected (%s, %.1f fps)", self.kind, self.src_fps)
                except Exception as e:
                    self.connected, self.last_error = False, str(e)
                    log.warning("Stream connect failed: %s (retry in %.0fs)", e, backoff)
                    yt = self.kind == "youtube"   # hammering YouTube gets the IP bot-flagged (HTTP 429) -> back off longer
                    self._stop.wait(max(backoff, 20.0) if yt else backoff)
                    backoff = min(120.0 if yt else 10.0, backoff * 2)
                    continue
            ok, img = cap.read()
            now = time.time()
            if ok and img is not None:
                h, w = img.shape[:2]
                if w > self.max_width:
                    img = cv2.resize(img, (self.max_width, int(h * self.max_width / w)), interpolation=cv2.INTER_AREA)
                with self._new:
                    if self.t_first is None:
                        self.t_first = now
                    self.frame, self.seq, self.last_frame_t = img, self.seq + 1, now
                    self.decoded += 1
                    self._new.notify_all()
                # HLS/YouTube deliver whole segments (2-20 s) in a burst: play them back at the source fps so the
                # pipeline sees evenly spaced frames like a real camera, instead of 1 burst then a long gap.
                if self.kind != "rtsp" and self.src_fps:
                    next_t = max(next_t + 1.0 / self.src_fps, now - 1.0)
                    if next_t > now:
                        self._stop.wait(next_t - now)
                continue
            # read failed: a live stream doesn't "end", so this is a drop/stall -> reconnect (YouTube re-resolves)
            self.last_error = "stream ended or stalled"
            log.warning("Stream dropped (%s) - reconnecting", self.last_error)
            cap.release()
            cap, self.connected = None, False
            self.reconnects += 1
            self._stop.wait(min(backoff, 5))
        if cap is not None:
            cap.release()

    # ---------- Picamera2-compatible surface used by main.py ----------
    def create_video_configuration(self, main, lores, controls=None):
        return {"main": main, "lores": lores}

    def configure(self, conf):
        self.lores_size = tuple(conf["lores"]["size"])

    def start(self):
        self._thread = threading.Thread(target=self._reader, name="stream-reader", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        with self._new:
            self._new.notify_all()
        if self._thread:
            self._thread.join(timeout=5)

    def _next(self):
        """Block until a frame newer than the last analysed one arrives (frames in between are skipped on purpose)."""
        deadline = time.time() + self.connect_timeout
        with self._new:
            while self.seq == self.used_seq:
                if self._done():
                    raise EndOfFile
                if self.seq == 0 and time.time() > deadline:
                    raise StreamError(f"no frames after {self.connect_timeout}s: {self.last_error or 'timeout'}")
                self._new.wait(0.5)
            self.used_seq, img = self.seq, self.frame
        if self._done():
            raise EndOfFile
        self.analysed += 1
        self._cur = img

    def _done(self):
        return bool(self.duration and self.t_first and time.time() - self.t_first >= self.duration)

    def capture_array(self, stream="main"):
        if stream == "lores":        # main.py calls lores first on every loop iteration -> advance to the newest frame
            self._next()
            lw, lh = self.lores_size
            g = cv2.cvtColor(cv2.resize(self._cur, (lw, lh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            return np.vstack([g, np.full((lh // 2, lw), 128, np.uint8)])
        return self._cur.copy()

    def clock(self):
        return time.time()

    @property
    def progress(self):
        el = time.time() - (self.t_first or time.time())
        return {"kind": "stream", "stream_kind": self.kind, "connected": self.connected, "reconnects": self.reconnects,
                "frame": self.analysed, "decoded": self.decoded, "total": 0, "fps": round(self.analysed / el, 2) if el > 0 else 0,
                "source_fps": round(self.src_fps, 2), "video_time": round(el, 1), "elapsed": round(el, 1),
                "duration": self.duration, "waited": round((self.t_first or time.time()) - self.t0, 1), "title": self.title, "error": self.last_error}
