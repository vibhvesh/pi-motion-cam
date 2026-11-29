"""Fetch an upstream HLS playlist and rewrite every URI in it to a signed relay URL (playlists + segments + keys)."""
import re
from urllib.parse import urljoin, urlsplit

import requests

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"


class SafeSession(requests.Session):
    """Follows redirects only to public hosts (a public URL can't bounce the relay into a private network)."""
    def get_redirect_target(self, resp):
        target = super().get_redirect_target(resp)
        if target:
            from urllib.parse import urljoin, urlsplit
            import guard
            guard.public_host(urlsplit(urljoin(resp.url, target)).hostname or "")
        return target


http = SafeSession()
http.headers["User-Agent"] = UA
http.max_redirects = 5
MAX_PLAYLIST = 2 * 1024 * 1024


class UpstreamError(Exception):
    def __init__(self, msg, status=502):
        super().__init__(msg)
        self.status = status


def is_playlist(path, ctype, head):
    return path.lower().endswith(".m3u8") or "mpegurl" in (ctype or "").lower() or head.lstrip().startswith(b"#EXTM3U")


def fetch_playlist(url):
    r = http.get(url, timeout=15)
    if r.status_code != 200:
        raise UpstreamError(f"upstream playlist HTTP {r.status_code}", 404 if r.status_code in (403, 404, 410) else 502)
    if len(r.content) > MAX_PLAYLIST or not r.content.lstrip().startswith(b"#EXTM3U"):
        raise UpstreamError("upstream is not an HLS playlist", 415)
    return r.text, r.url


def pick_variant(text, base, max_bw=1_600_000):
    """Master playlist -> URL of the best variant <= max_bw (else the lowest). None if `text` is a media playlist."""
    if "#EXT-X-STREAM-INF" not in text:
        return None
    lines, out = text.splitlines(), []
    for i, l in enumerate(lines):
        if l.startswith("#EXT-X-STREAM-INF"):
            bw = int((re.search(r"BANDWIDTH=(\d+)", l) or [0, 0])[1])
            nxt = next((x for x in lines[i + 1:] if x and not x.startswith("#")), None)
            if nxt:
                out.append((bw, urljoin(base, nxt.strip())))
    if not out:
        return None
    ok = [v for v in out if v[0] <= max_bw]
    return (max(ok) if ok else min(out))[1]


def rewrite(text, base, sess, prefix):
    """Every URI line / URI="…" attribute -> {prefix}/p/<sig>/<b64>."""
    def sub(u):
        full = urljoin(base, u.strip())
        path = urlsplit(full).path.lower()
        name = "x.m3u8" if path.endswith(".m3u8") else ("x.key" if path.endswith(".key") else "x.ts")
        return f"{prefix}/p/{sess.token(full)}/{name}"   # a file name so players/ffmpeg accept the extension
    out = []
    for l in text.splitlines():
        if l and not l.startswith("#"):
            out.append(sub(l))
        elif 'URI="' in l:
            out.append(re.sub(r'URI="([^"]+)"', lambda m: f'URI="{sub(m.group(1))}"', l))
        else:
            out.append(l)
    return "\n".join(out) + "\n"
