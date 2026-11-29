"""Input validation + abuse limits for the public relay (so it is not an open proxy / SSRF hole).

* only http(s) / rtsp(s) URLs, max 2000 chars, no credentials sent to private hosts
* the host must resolve to PUBLIC IPs only (no 127.x, 10.x, 192.168.x, 169.254.x, ::1, fc00::/7 …) -> no SSRF
* YouTube links are normalised to https://www.youtube.com/watch?v=<11-char id>
* RELAY_ALLOW_ANY=0 -> only YouTube + the sample URLs in streams.json + RELAY_ALLOW_HOSTS (comma list) are accepted
* per-IP sliding-window rate limit for opening streams
"""
import ipaddress
import json
import os
import re
import socket
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import urlsplit

YT_ID = re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|live/|embed/|shorts/)|youtu\.be/)([A-Za-z0-9_-]{11})")
ALLOW_ANY = os.environ.get("RELAY_ALLOW_ANY", "1") != "0"
ALLOW_HOSTS = {h.strip().lower() for h in os.environ.get("RELAY_ALLOW_HOSTS", "").split(",") if h.strip()}


class Rejected(Exception):
    pass


def _samples():
    for p in (Path(__file__).with_name("streams.json"), Path(__file__).resolve().parent.parent / "docs" / "streams.json"):
        try:
            return {s["url"] for s in json.loads(p.read_text()).get("samples", [])}
        except (OSError, ValueError):
            continue
    return set()


SAMPLE_URLS = _samples()


def youtube_id(url):
    m = YT_ID.search(url or "")
    return m.group(1) if m else None


def public_host(host):
    """True if every address the host resolves to is a public unicast address."""
    if os.environ.get("RELAY_SKIP_IP_CHECK") == "1":   # local testing behind a fake-IP proxy only; never in production
        return True
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise Rejected(f"cannot resolve host {host}")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise Rejected("private / local addresses are not allowed (the relay runs in the cloud and can't reach your LAN anyway)")
    return True


def classify(url):
    """-> (kind, normalised_url). kind: youtube | rtsp | hls | mjpeg | http"""
    url = str(url or "").strip()
    if not url or len(url) > 2000 or re.search(r"\s", url):
        raise Rejected("bad URL")
    yid = youtube_id(url)
    if yid and re.match(r"^https?://([a-z0-9-]+\.)?(youtube\.com|youtu\.be)/", url, re.I):
        return "youtube", f"https://www.youtube.com/watch?v={yid}"
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https", "rtsp", "rtsps") or not parts.hostname:
        raise Rejected("only http(s):// and rtsp:// stream URLs are supported")
    host = parts.hostname.lower()
    if not ALLOW_ANY and url not in SAMPLE_URLS and host not in ALLOW_HOSTS:
        raise Rejected("this relay only accepts YouTube links and the sample streams")
    public_host(host)
    low = url.lower()
    if parts.scheme.lower().startswith("rtsp"):
        return "rtsp", url
    if ".m3u8" in low:
        return "hls", url
    if "mjpg" in low or "mjpeg" in low or "action=stream" in low or ".cgi" in low:
        return "mjpeg", url
    return "http", url


class RateLimit:
    def __init__(self, n, per_seconds):
        self.n, self.per, self.hits, self.lock = n, per_seconds, defaultdict(deque), threading.Lock()

    def ok(self, key):
        now = time.time()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.per:
                q.popleft()
            if len(q) >= self.n:
                return False
            q.append(now)
            if len(self.hits) > 10000:
                self.hits.clear()
            return True
