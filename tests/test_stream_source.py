"""Live stream source without internet: a sample video served over local HTTP is read, and analysed, as a stream."""
import functools
import http.server
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from modules.filesource import EndOfFile
from modules.streamsource import StreamSource
from modules.streamurls import is_stream_url, kind_of, load_samples

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def base():
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(ROOT / "tests/samples")))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_urls():
    assert kind_of("https://www.youtube.com/live/cmkAbDUEoyA") == "youtube" and kind_of("rtsp://u:p@1.2.3.4:554/s") == "rtsp"
    assert kind_of("https://a/b/playlist.m3u8?x=1") == "hls" and kind_of("http://cam/mjpg/video.mjpg") == "mjpeg" and kind_of("https://a/clip.mp4") == "http"
    assert is_stream_url("rtsp://x") and not is_stream_url("/tmp/a.mp4") and not is_stream_url("file:///etc/passwd")
    s = load_samples()
    assert len(s) >= 4 and all({"id", "url", "kind", "name"} <= set(x) for x in s)


def test_source(base):
    src, n = StreamSource(base + "/people.webm", duration=3), 0
    src.configure(src.create_video_configuration({"size": (1280, 720)}, {"size": (320, 240)}))
    src.start()
    with pytest.raises(EndOfFile):
        while True:
            assert src.capture_array("lores").shape == (360, 320) and src.capture_array("main").ndim == 3
            n += 1
    src.stop()
    assert n > 5 and src.progress["kind"] == "stream"


@pytest.mark.parametrize("feature", ["farm", "theft", "work", "plates"])
def test_every_feature_takes_a_stream(base, feature, tmp_path):
    p = subprocess.run([sys.executable, "main.py", "--source", base + "/people.webm", "--feature", feature, "--duration", "4", "--out", str(tmp_path)],
                       cwd=ROOT, capture_output=True, text=True, timeout=120)
    r = json.loads((tmp_path / "result.json").read_text())
    assert p.returncode == 0 and "Traceback" not in p.stderr and r["modules"] == [feature] and r["progress"]["frame"] > 3, p.stderr[-1500:]
