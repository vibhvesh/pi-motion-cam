"""main.py --source: every output goes to its own folder, so the live service's data is never touched."""
import csv
import json
import logging
import time
from pathlib import Path

log = logging.getLogger("motioncam")


def redirect(cfg, out, telegram):
    out.mkdir(parents=True, exist_ok=True)
    ev = cfg.setdefault("events", {})
    ev["events_dir"], ev["snapshot_dir"] = str(out / "events"), str(out / "captures")
    ev.setdefault("telegram", {})["enabled"] = bool(telegram and ev.get("telegram", {}).get("enabled"))
    cfg["summary"] = {"enabled": False, "dir": str(out / "summaries")}
    cfg.setdefault("web", {}).update(live_dir=str(out / "live"), live_fps=5)
    for mc in (cfg.get("modules") or {}).values():
        if mc:
            mc["active_hours"] = ""        # a test should not depend on the time of day
    return cfg


def only(cfg, name):
    """Run just this feature, whatever is switched on in config.yaml."""
    mods = cfg.setdefault("modules", {})
    mods.setdefault(name, {})
    for n, c in mods.items():
        mods[n] = {**(c or {}), "enabled": n == name}
    return cfg


def write_result(out, src, modules, bus):
    rows = []
    for p in sorted(Path(bus.dir).glob("*.csv")):
        with open(p, newline="") as f:
            rows += list(csv.DictReader(f))
    res = {"file": getattr(src, "label", None) or Path(getattr(src, "path", "")).name, "progress": getattr(src, "progress", None),
           "modules": [m.name for m in modules], "summary": {m.name: m.summary() for m in modules}, "events": rows, "finished": time.time()}
    (out / "result.json").write_text(json.dumps(res, indent=2, default=str))
    log.info("Test result: %d event(s) -> %s", len(rows), out / "result.json")
