"""Runs the Node unit tests for the web logic: farm boundary (farmlogic.js), locked state (lockwatch.js), crowd correction + work cycles."""
import pathlib, shutil, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
FILES = ["test_farm_logic.js", "test_lockwatch.js", "test_occ_work.js"]
def test_web_logic():
    node = shutil.which("node")
    assert node, "node is required for the web logic unit tests"
    for f in FILES:
        r = subprocess.run([node, str(ROOT / "tests" / f)], capture_output=True, text=True)
        assert r.returncode == 0, f + "\n" + r.stdout + r.stderr
if __name__ == "__main__":
    test_web_logic(); print("PASS")
