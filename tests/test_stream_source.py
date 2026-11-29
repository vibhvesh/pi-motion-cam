"""StreamSource offline test: serve a sample video over local HTTP and read it as a 'stream' (no internet needed).
   ./venv/bin/python tests/test_stream_source.py"""
import functools, http.server, socketserver, sys, threading
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from modules.streamurls import is_stream_url, kind_of, load_samples
from modules.streamsource import StreamSource
from modules.filesource import EndOfFile

assert kind_of("https://www.youtube.com/live/cmkAbDUEoyA") == "youtube" and kind_of("https://youtu.be/x") == "youtube"
assert kind_of("rtsp://u:p@1.2.3.4:554/s") == "rtsp" and kind_of("https://a/b/playlist.m3u8?x=1") == "hls"
assert kind_of("http://cam/mjpg/video.mjpg") == "mjpeg" and kind_of("https://a/clip.mp4") == "http"
assert is_stream_url("rtsp://x") and not is_stream_url("/tmp/a.mp4") and not is_stream_url("file:///etc/passwd")
s = load_samples(); assert len(s) >= 4 and all({"id", "url", "kind", "name"} <= set(x) for x in s), s
h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "tests/samples")); h.log_message = lambda *a: None
srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), h); threading.Thread(target=srv.serve_forever, daemon=True).start()
src = StreamSource(f"http://127.0.0.1:{srv.server_address[1]}/people.webm", duration=3)
src.configure(src.create_video_configuration({"size": (1280, 720)}, {"size": (320, 240)})); src.start()
n = 0
try:
    while True:
        g = src.capture_array("lores"); f = src.capture_array("main"); n += 1
        assert g.shape == (360, 320) and f.ndim == 3
except EndOfFile:
    pass
src.stop(); p = src.progress
print("frames analysed", n, p)
assert n > 5 and p["kind"] == "stream" and p["connected"] in (True, False)
print("PASS")
