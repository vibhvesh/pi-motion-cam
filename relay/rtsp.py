"""RTSP (or any non-CORS stream FFmpeg can read) -> local HLS via `ffmpeg -c copy` (no transcoding: cheap on 0.1 CPU)."""
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(os.environ.get("RELAY_TMP", tempfile.gettempdir())) / "relay-hls"
MAX_JOBS = int(os.environ.get("RELAY_MAX_FFMPEG", 2))
_jobs, _lock = set(), threading.Lock()


class Busy(Exception):
    pass


class FfmpegJob:
    def __init__(self, sid, url, kind):
        with _lock:
            if len(_jobs) >= MAX_JOBS:
                raise Busy("relay busy (too many RTSP conversions) — try again in a minute")
            _jobs.add(self)
        self.dir = ROOT / sid
        self.dir.mkdir(parents=True, exist_ok=True)
        inp = ["-rtsp_transport", "tcp"] if kind == "rtsp" else ["-reconnect", "1", "-reconnect_streamed", "1"]
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-rw_timeout", "15000000", *inp, "-i", url,
               "-an", "-c:v", "copy", "-f", "hls", "-hls_time", "2", "-hls_list_size", "8",
               "-hls_flags", "delete_segments+omit_endlist", str(self.dir / "index.m3u8")]
        self.p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.started = time.time()

    def ready(self, timeout=25):
        end = time.time() + timeout
        while time.time() < end:
            if (self.dir / "index.m3u8").exists() and any(self.dir.glob("*.ts")):
                return True
            if self.p.poll() is not None:
                err = (self.p.stderr.read() or b"").decode(errors="replace")[-300:]
                raise RuntimeError("ffmpeg could not read the stream: " + (err.strip() or "exited"))
            time.sleep(0.5)
        return False

    def file(self, name):
        p = (self.dir / name).resolve()
        return p if p.parent == self.dir.resolve() and p.exists() else None

    def stop(self):
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(5)
            except subprocess.TimeoutExpired:
                self.p.kill()
        shutil.rmtree(self.dir, ignore_errors=True)
        with _lock:
            _jobs.discard(self)
