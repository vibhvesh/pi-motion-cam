"""Stream URL helpers + the shared sample list (docs/streams.json). No OpenCV import, so the dashboard can use it."""
import json
import re
from pathlib import Path

YOUTUBE_RE = re.compile(r"^https?://(www\.|m\.)?(youtube\.com|youtu\.be)/", re.I)
SAMPLES_JSON = Path(__file__).resolve().parent.parent / "docs" / "streams.json"


def is_stream_url(s):
    return bool(re.match(r"^(rtsp|rtsps|rtmp|http|https|udp|srt)://", str(s or ""), re.I))


def kind_of(url):
    u = url.lower()
    if YOUTUBE_RE.match(url):
        return "youtube"
    if u.startswith(("rtsp://", "rtsps://")):
        return "rtsp"
    if ".m3u8" in u:
        return "hls"
    if "mjpg" in u or "mjpeg" in u or "action=stream" in u:
        return "mjpeg"
    return "http"


def load_samples(path=SAMPLES_JSON):
    """The sample public streams (docs/streams.json, shared with the web app)."""
    try:
        return json.loads(Path(path).read_text()).get("samples", [])
    except (OSError, ValueError):
        return []
