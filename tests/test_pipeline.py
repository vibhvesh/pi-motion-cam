"""main.py with the real models on test clips: known events must come out. Needs ffmpeg and tests/make_synth_clips.py sources; else skipped."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
CLIPS = Path(os.environ.get("PMC_CLIPS", "/tmp/pmc_clips"))
REAL = Path("/workspace/pi-vision-data/clips/plates/plates_01_dyf5c1iX5Xc.mp4")
FIELD = [{"name": "Field", "points": [[.55, .25], [.97, .25], [.97, .97], [.55, .97]]}]


def run(tmp_path, clip, feature, **settings):
    clip = Path(clip) if Path(clip).is_absolute() else CLIPS / clip
    if not clip.exists():
        pytest.skip(f"{clip} is missing: python tests/make_synth_clips.py {CLIPS}")
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    cfg["modules"][feature].update(settings)
    (tmp_path / "c.yaml").write_text(yaml.safe_dump(cfg))
    p = subprocess.run([sys.executable, "main.py", "--source", str(clip), "--feature", feature, "--out", str(tmp_path / "out")], cwd=ROOT,
                       env={**os.environ, "PMC_CONFIG": str(tmp_path / "c.yaml")}, capture_output=True, text=True, timeout=300)
    assert p.returncode == 0 and "Traceback" not in p.stderr, p.stderr[-2000:]
    r = json.loads((tmp_path / "out/result.json").read_text())
    for e in r["events"]:
        assert Path(e["snapshot"]).stat().st_size > 5000, e
    return r["events"], r["summary"][feature]


def types(ev):
    return [e["type"] for e in ev]


def test_farm_two_entries(tmp_path):
    ev, s = run(tmp_path, "cow_twice.mp4", "farm", zones=FIELD)
    assert types(ev) == ["cattle_entry"] * 2 and all(e["severity"] == "alert" and e["crop"] for e in ev) and s["cattle_entries"] == 2


def test_farm_people(tmp_path):
    ev, _ = run(tmp_path, ROOT / "tests/samples/people.mp4", "farm")
    assert types(ev) and set(types(ev)) <= {"human_entry", "already_inside"}


def test_theft_moved_and_missing(tmp_path):
    ev, s = run(tmp_path, "table.mp4", "theft", interval_seconds=3, boxes=[{"name": "My corner", "box": [.45, .82, .11, .14]}])
    labels = [i["label"] for i in s["items"]]
    assert "My corner" in labels and any(x.startswith("Unknown") for x in labels) and s["locked"] >= 9
    assert sorted(types(ev)) == ["locked", "missing", "moved"]
    assert len(list((tmp_path / "out/live/items").glob("*.jpg"))) == s["locked"]


@pytest.mark.parametrize("clip,want", [("hammer.mp4", ["work_started"]), ("sit.mp4", ["sitting_idle"]), ("sleep.mp4", ["lying_down", "sleeping"])])
def test_work(tmp_path, clip, want):
    ev, _ = run(tmp_path, clip, "work")
    assert types(ev) == want
    if clip == "hammer.mp4":
        assert 55 <= json.loads(ev[0]["data"])["rate"] <= 65 and "arm work" in ev[0]["message"]


def test_plate_not_readable_keeps_the_photo(tmp_path):
    ev, s = run(tmp_path, "noplate.mp4", "plates")
    assert len(ev) == 1 and ev[0]["type"] in ("plate_missing", "plate_unreadable") and s["photo_only"] == 1


def test_plates_on_real_indian_traffic(tmp_path):
    ev, _ = run(tmp_path, REAL, "plates")
    got = {json.loads(e["data"])["plate"] for e in ev if e["type"] == "plate_read"}
    assert len(got & {"AP10AR0658", "TS09EG6531", "AP09CP5546", "TS09UA2646", "AP12N7704", "AP29AG1358", "AP09CU6490"}) >= 4, got
    assert "plate_missing" in types(ev)
