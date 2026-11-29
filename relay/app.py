"""Pi Motion Cam stream relay — lets the browser web app analyse streams browsers can't read directly.

  GET /api/open?url=<YouTube live | rtsp:// | non-CORS HLS | MJPEG>  -> {"hls": ".../s/<id>/index.m3u8"} or {"mjpeg": ...}
  GET /s/<id>/index.m3u8 · /s/<id>/p/<sig>/<b64> · /s/<id>/r/<file> · /s/<id>/mjpeg   (all with CORS *)
  GET /health

YouTube: yt-dlp (cached, fallback player clients) -> HLS media playlist -> every segment fetched by the relay (the
googlevideo URLs are IP-bound) and re-served with CORS. RTSP: ffmpeg -c copy -> HLS. Nothing is transcoded or stored.
See guard.py (validation, SSRF + rate limits) and sessions.py (signed URLs, idle timeout, byte caps).
"""
import logging
import os
import time
from threading import Thread
from urllib.parse import urlsplit

from flask import Flask, Response, jsonify, request

import guard
import hlsproxy
import resolver
import rtsp
from sessions import Session, Store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("relay")
app = Flask(__name__)
store = Store()
open_limit = guard.RateLimit(int(os.environ.get("RELAY_OPENS_PER_MIN", 12)), 60)
STARTED = time.time()


@app.after_request
def cors(r):
    r.headers["Access-Control-Allow-Origin"] = "*"
    r.headers["Access-Control-Allow-Private-Network"] = "true"   # Chrome private/local-network preflight (relay on a LAN Pi)
    r.headers["Access-Control-Allow-Headers"] = "Range, Content-Type"
    r.headers["Access-Control-Expose-Headers"] = "Content-Length, Content-Range"
    r.headers.setdefault("Cache-Control", "no-store")
    return r


def err(msg, code=400):
    return jsonify(error=msg), code


def client_ip():
    return (request.headers.get("X-Forwarded-For") or request.remote_addr or "?").split(",")[0].strip()


def base_url():
    # Behind Render/Cloudflare the hop to the app can be plain http even though the visitor used https, so prefer
    # RELAY_PUBLIC_URL, then any https hint, then https for non-local hosts (an http URL breaks https pages: mixed content).
    pub = os.environ.get("RELAY_PUBLIC_URL", "").rstrip("/")
    if pub:
        return pub
    hints = " ".join(request.headers.get(h, "") for h in ("X-Forwarded-Proto", "CF-Visitor", "X-Forwarded-Ssl")).lower()
    local = request.host.split(":")[0] in ("localhost", "127.0.0.1", "0.0.0.0") or request.host.startswith("192.168.")
    proto = "https" if ("https" in hints or "on" in hints.split() or not local) else request.scheme
    return f"{proto}://{request.host}"


@app.route("/")
@app.route("/health")
def health():
    return jsonify(ok=True, service="pi-motion-cam-relay", uptime=round(time.time() - STARTED), **store.stats(),
                   allow_any=guard.ALLOW_ANY)


@app.route("/api/open")
def api_open():
    if not open_limit.ok(client_ip()):
        return err("rate limit: too many streams opened, wait a minute", 429)
    try:
        kind, url = guard.classify(request.args.get("url"))
    except guard.Rejected as e:
        return err(str(e))
    title, yid, upstream = None, None, url
    try:
        if kind == "youtube":
            yid = guard.youtube_id(url)
            r = resolver.resolve(yid)
            upstream, title = r["url"], r["title"]
        elif kind == "hls":
            text, final = hlsproxy.fetch_playlist(url)   # validate it really is HLS before creating a session
            upstream = hlsproxy.pick_variant(text, final) or final
        elif kind == "http":
            return err("direct video files are not relayed — download it and use 📁 Test with file")
    except resolver.ResolveError as e:
        return err(str(e), 502)
    except hlsproxy.UpstreamError as e:
        return err(str(e), e.status)
    except Exception as e:  # noqa: BLE001
        log.exception("open failed")
        return err(f"could not open stream: {e}", 502)
    sess = store.add(Session(kind, url, upstream, title, yid))
    if not sess:
        return err("relay is full right now (free server) — try again in a couple of minutes", 503)
    pre = f"{base_url()}/s/{sess.id}"
    if kind == "rtsp":
        try:
            sess.job = rtsp.FfmpegJob(sess.id, url, kind)
            if not sess.job.ready():
                raise RuntimeError("no video from the RTSP source within 25 s")
        except Exception as e:  # noqa: BLE001
            if sess.job:
                sess.job.stop()
            store.s.pop(sess.id, None)
            return err(str(e), 502)
        return jsonify(hls=f"{pre}/r/index.m3u8", kind=kind, id=sess.id)
    if kind == "mjpeg":
        return jsonify(mjpeg=f"{pre}/mjpeg", kind=kind, id=sess.id)
    return jsonify(hls=f"{pre}/index.m3u8", kind=kind, id=sess.id, title=title)


def sess_or_404(sid):
    s = store.get(sid)
    if not s:
        return None, err("unknown or expired session — reopen the stream", 404)
    return s, None


def playlist_response(sess, url, refresh_on_fail=False):
    try:
        text, final = hlsproxy.fetch_playlist(url)
    except hlsproxy.UpstreamError:
        if not (refresh_on_fail and sess.yid):
            raise
        r = resolver.resolve(sess.yid, force=True)        # YouTube URL expired / rotated -> re-resolve once
        sess.upstream = r["url"]
        text, final = hlsproxy.fetch_playlist(sess.upstream)
    v = hlsproxy.pick_variant(text, final)
    if v:
        text, final = hlsproxy.fetch_playlist(v)
    body = hlsproxy.rewrite(text, final, sess, f"{base_url()}/s/{sess.id}")
    sess.touch(len(body))
    return Response(body, mimetype="application/vnd.apple.mpegurl")


@app.route("/s/<sid>/index.m3u8")
def s_index(sid):
    sess, e = sess_or_404(sid)
    if e:
        return e
    try:
        return playlist_response(sess, sess.upstream, refresh_on_fail=True)
    except (hlsproxy.UpstreamError, resolver.ResolveError) as x:
        return err(str(x), getattr(x, "status", 502))


@app.route("/s/<sid>/p/<sig>/<b64>")
@app.route("/s/<sid>/p/<sig>/<b64>/<name>")
def s_proxy(sid, sig, b64, name=None):
    sess, e = sess_or_404(sid)
    if e:
        return e
    url = sess.check(sig, b64)
    if not url:
        return err("bad signature", 403)
    up = hlsproxy.http.get(url, stream=True, timeout=20, headers={"Range": request.headers["Range"]} if "Range" in request.headers else {})
    if up.status_code not in (200, 206):
        up.close()
        return err(f"upstream HTTP {up.status_code}", 502)
    it = up.iter_content(65536)
    first = next(it, b"")
    if hlsproxy.is_playlist(urlsplit(url).path, up.headers.get("Content-Type"), first):   # nested playlist -> rewrite
        body = first + b"".join(it)
        up.close()
        if len(body) > hlsproxy.MAX_PLAYLIST:
            return err("playlist too large", 502)
        text = body.decode("utf-8", "replace")
        if not text.lstrip().startswith("#EXTM3U"):
            return err("not a playlist", 502)
        out = hlsproxy.rewrite(text, up.url, sess, f"{base_url()}/s/{sess.id}")
        sess.touch(len(out))
        return Response(out, mimetype="application/vnd.apple.mpegurl")

    def gen():
        try:
            if first:
                sess.touch(len(first))
                yield first
            for chunk in it:
                if not sess.touch(len(chunk)):
                    break
                yield chunk
        finally:
            up.close()
    h = {k: up.headers[k] for k in ("Content-Length", "Content-Range") if k in up.headers}
    return Response(gen(), status=up.status_code, mimetype=up.headers.get("Content-Type", "video/mp2t"), headers=h)


@app.route("/s/<sid>/r/<name>")
def s_rtsp(sid, name):
    sess, e = sess_or_404(sid)
    if e:
        return e
    p = sess.job.file(name) if sess.job else None
    if not p:
        return err("not found", 404)
    data = p.read_bytes()
    sess.touch(len(data))
    return Response(data, mimetype="application/vnd.apple.mpegurl" if name.endswith(".m3u8") else "video/mp2t")


@app.route("/s/<sid>/mjpeg")
def s_mjpeg(sid):
    sess, e = sess_or_404(sid)
    if e:
        return e
    up = hlsproxy.http.get(sess.upstream, stream=True, timeout=20)
    ctype = up.headers.get("Content-Type", "")
    if up.status_code != 200 or "multipart" not in ctype and "jpeg" not in ctype:
        up.close()
        return err("upstream is not an MJPEG stream", 502)

    def gen():
        try:
            for chunk in up.iter_content(65536):
                if not sess.touch(len(chunk)):
                    break
                yield chunk
        finally:
            up.close()
    return Response(gen(), mimetype=ctype)


def reaper():
    while True:
        time.sleep(20)
        with store.lock:
            store.reap()


Thread(target=reaper, daemon=True).start()

if __name__ == "__main__":
    from waitress import serve
    port = int(os.environ.get("PORT", 10000))
    log.info("relay on :%d (allow_any=%s)", port, guard.ALLOW_ANY)
    serve(app, host="0.0.0.0", port=port, threads=int(os.environ.get("RELAY_THREADS", 24)), channel_timeout=60)
