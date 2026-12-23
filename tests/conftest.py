import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
collect_ignore = ["test_web_app.py", "test_dashboard_browser.py", "make_synth_clips.py"]     # browser tests are run by hand (see README)
