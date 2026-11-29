# Pi Motion Cam stream relay

Lets the **browser** web app analyse streams a browser can't read by itself: **YouTube live** (YouTube blocks other
pages from reading its pixels, and its stream URLs are tied to one IP), **RTSP** (no browser speaks RTSP) and **HLS/MJPEG
without CORS headers**. The relay fetches the stream and re-serves it as HLS (or MJPEG) with `Access-Control-Allow-Origin: *`.
Nothing is transcoded or stored.

| File | Role |
|---|---|
| `app.py` | Flask routes: `/api/open?url=…`, `/s/<id>/…` (proxied playlists/segments), `/health` |
| `guard.py` | URL validation, public-IP-only (no SSRF), optional allowlist (`RELAY_ALLOW_ANY=0`), per-IP rate limit |
| `resolver.py` | YouTube → HLS via yt-dlp (+deno). Cached 20 min, live-only, falls back through player clients (`default,mweb,web_safari,tv`) on bot checks |
| `hlsproxy.py` | Fetch a playlist, pick a ≤1.6 Mb/s variant, rewrite every URI to a **signed** relay URL |
| `sessions.py` | One session per opened stream: HMAC-signed URLs (only playlist-referenced URLs can be fetched), 2-min idle expiry, 1.5 GB cap |
| `rtsp.py` | RTSP → HLS with `ffmpeg -c copy` (max 2 at once) |

Run locally: `docker build -f relay/Dockerfile -t pmc-relay . && docker run -p 10000:10000 pmc-relay`
or `pip install -r relay/requirements.txt && cd relay && python app.py`.

Env: `RELAY_ALLOW_ANY` (1), `RELAY_ALLOW_HOSTS`, `RELAY_OPENS_PER_MIN` (12), `RELAY_MAX_SESSIONS` (12),
`RELAY_MAX_FFMPEG` (2), `RELAY_MAX_HEIGHT` (480), `RELAY_YT_CLIENTS`, `RELAY_YT_COOKIES` (path to cookies.txt),
`RELAY_SECRET`, `RELAY_SESSION_IDLE` (120 s).

Limits: Render's free plan sleeps after 15 min idle (first request takes ~30–60 s to wake) and has a monthly bandwidth cap.
YouTube sometimes bot-checks datacenter IPs; then that video fails until the cache/IP recovers.
