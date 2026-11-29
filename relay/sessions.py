"""Relay sessions: one per opened stream. Each upstream URL the browser may fetch is HMAC-signed per session,
so the relay only ever fetches URLs that came from a playlist it validated itself (not an open proxy)."""
import base64
import hashlib
import hmac
import os
import secrets
import threading
import time

SECRET = (os.environ.get("RELAY_SECRET") or secrets.token_hex(16)).encode()
IDLE = int(os.environ.get("RELAY_SESSION_IDLE", 120))       # drop a session nobody polled for 2 min
MAX_SESSIONS = int(os.environ.get("RELAY_MAX_SESSIONS", 12))
MAX_BYTES = int(os.environ.get("RELAY_MAX_MB_PER_SESSION", 1500)) * 1024 * 1024


class Session:
    def __init__(self, kind, source, upstream, title=None, yid=None):
        self.id = secrets.token_urlsafe(9)
        self.kind, self.source, self.upstream, self.title, self.yid = kind, source, upstream, title, yid
        self.created = self.seen = time.time()
        self.bytes = 0
        self.job = None          # rtsp: ffmpeg job

    def touch(self, n=0):
        self.seen = time.time()
        self.bytes += n
        return self.bytes <= MAX_BYTES

    def sign(self, url):
        return hmac.new(SECRET, f"{self.id}|{url}".encode(), hashlib.sha256).hexdigest()[:20]

    def token(self, url):
        return self.sign(url) + "/" + base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")

    def check(self, sig, b64):
        url = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)).decode()
        return url if hmac.compare_digest(sig, self.sign(url)) else None


class Store:
    def __init__(self):
        self.s, self.lock = {}, threading.Lock()

    def add(self, sess):
        with self.lock:
            self.reap()
            if len(self.s) >= MAX_SESSIONS:
                return None
            self.s[sess.id] = sess
            return sess

    def get(self, sid):
        with self.lock:
            return self.s.get(sid)

    def reap(self):
        now = time.time()
        for sid, x in list(self.s.items()):
            if now - x.seen > IDLE:
                if x.job:
                    x.job.stop()
                del self.s[sid]

    def stats(self):
        with self.lock:
            return {"sessions": len(self.s), "max": MAX_SESSIONS, "kinds": [x.kind for x in self.s.values()]}
