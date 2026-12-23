"""Pi Motion Cam features. Each one is switched on in config.yaml under `modules:`.
  farm    cattle, other animals and people entering a zone        rules: farmlogic.py
  theft   lock every item, alert when one moves or disappears     rules: itemlock.py
  work    repeated work, sitting, sleeping, idle time in a zone   rules: posture.py, personstate.py, workcycle.py
  plates  read number plates, keep a marked photo of every car    rules: platetext.py
Shared: nets.py (ONNX models), tracker.py, base.py, events.py."""
import logging

from .farm import FarmModule
from .plates import PlatesModule
from .theft import TheftModule
from .work import WorkModule

log = logging.getLogger("motioncam")
REGISTRY = {m.name: m for m in (FarmModule, TheftModule, WorkModule, PlatesModule)}


def load_modules(mod_cfg, ctx, old=()):
    """Modules in `old` whose settings did not change are kept, so a config reload never drops the theft lock or the idle timers."""
    out, kept = [], {m.name: m for m in old}
    for name in mod_cfg or {}:
        if name not in REGISTRY:
            log.warning("config.yaml: module '%s' does not exist any more (v15 has: %s)", name, ", ".join(REGISTRY))
    for name, cls in REGISTRY.items():
        c = (mod_cfg or {}).get(name) or {}
        if not c.get("enabled", False):
            continue
        if name in kept and kept[name].cfg == c:
            out.append(kept[name])
            continue
        try:
            out.append(cls(c, ctx))
            log.info("Feature on: %s", name)
        except Exception:
            log.exception("Feature %s failed to start", name)
    return out
