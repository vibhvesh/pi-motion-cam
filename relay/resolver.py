"""YouTube live -> direct HLS media playlist, via yt-dlp, with caching and bot-check fallbacks.

The googlevideo URLs are bound to the IP that resolved them, so the relay must also fetch the segments itself
(see hlsproxy.py). Results are cached per video id (default 20 min; the URLs live ~6 h) so we don't hammer YouTube
(which leads to "Sign in to confirm you're not a bot" for the server IP).
"""
import logging
import os
import threading
import time

log = logging.getLogger("relay.resolver")
CLIENTS = [c or None for c in os.environ.get("RELAY_YT_CLIENTS", ",mweb,web_safari,tv").split(",")]
MAX_H = int(os.environ.get("RELAY_MAX_HEIGHT", 480))   # 480p keeps bandwidth (free plan) and phone CPU low
TTL = int(os.environ.get("RELAY_YT_CACHE_SECONDS", 1200))
_cache, _lock, _inflight = {}, threading.Lock(), {}


class ResolveError(Exception):
    pass


class _Log:
    """Collect yt-dlp warnings/errors so the real reason (429, bot check, timeout…) reaches the log and the client."""
    def __init__(self):
        self.msgs = []

    def debug(self, m):
        pass

    def info(self, m):
        pass

    def warning(self, m):
        self.msgs.append(m)
        log.warning("yt-dlp: %s", m[:300])

    def error(self, m):
        self.msgs.append(m)


def _extract(url, client):
    import yt_dlp
    opts = {"format": f"bv*[height<={MAX_H}][protocol*=m3u8]/b[height<={MAX_H}][protocol*=m3u8]/bv*[protocol*=m3u8]/b",
            "quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 20}
    if os.environ.get("RELAY_YT_COOKIES") and os.path.exists(os.environ["RELAY_YT_COOKIES"]):
        opts["cookiefile"] = os.environ["RELAY_YT_COOKIES"]
    if client:
        opts["extractor_args"] = {"youtube": {"player_client": [client]}}
    lg = _Log()
    opts["logger"] = lg
    try:
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=False)
    except Exception as e:
        hint = next((m for m in lg.msgs if "HTTP Error" in m or "bot" in m or "timed out" in m or "Unable" in m), "")
        raise RuntimeError(f"{str(e)[:120]} {('[' + hint[:160] + ']') if hint else ''}") from None
    direct = info.get("url") or (info.get("requested_formats") or [{}])[0].get("url")
    return direct, info


def resolve(yid, force=False):
    """-> dict(url, title, is_live, height). Raises ResolveError."""
    now = time.time()
    with _lock:
        c = _cache.get(yid)
        if c and not force and now - c["t"] < TTL:
            return c
        ev = _inflight.get(yid)
        if ev is None:
            ev = _inflight[yid] = threading.Event()
            owner = True
        else:
            owner = False
    if not owner:                       # someone else is resolving the same video: wait for them
        ev.wait(90)
        with _lock:
            if yid in _cache:
                return _cache[yid]
        raise ResolveError("YouTube resolve timed out")
    errors = []
    try:
        url = f"https://www.youtube.com/watch?v={yid}"
        for client in CLIENTS:
            try:
                direct, info = _extract(url, client)
            except Exception as e:  # noqa: BLE001 - yt-dlp raises many types
                errors.append(f"{client or 'default'}: {str(e)[:160]}")
                continue
            if not info.get("is_live"):
                raise ResolveError("only YouTube LIVE streams are relayed (this video is not live now)")
            if direct and ".m3u8" in direct:
                r = {"url": direct, "title": info.get("title"), "is_live": True, "height": info.get("height"), "t": time.time(), "client": client}
                with _lock:
                    _cache[yid] = r
                log.info("resolved %s with client=%s (%sp)", yid, client or "default", info.get("height"))
                return r
            errors.append(f"{client or 'default'}: no HLS format")
        raise ResolveError("YouTube refused (" + " | ".join(errors)[-400:] + ")")
    finally:
        with _lock:
            _inflight.pop(yid, None)
        ev.set()
