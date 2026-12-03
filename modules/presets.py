"""Packages (presets): `preset: farm_monitor` at the top level of config.yaml switches on a bundle of modules with sensible
settings. The preset ENABLES its modules (keeping any value you wrote for them in config.yaml) and leaves all other modules as configured."""

PRESETS = {
    "farm_monitor": {"desc": "Farm: boundary (cattle entry alert + human entry log), equipment watch, work activity",
                     "modules": {"farm_boundary": {}, "equipment_watch": {}, "work_activity": {}, "tamper": {}}},
    "home_security": {"desc": "Restricted area, locked state, loitering, motion, tamper",
                      "modules": {"zone_intrusion": {}, "locked_state": {}, "loitering": {}, "motion_alert": {}, "tamper": {}}},
    "shop": {"desc": "People counter, crowd count with corrections, loitering, fall, fight",
             "modules": {"counter": {}, "occupancy": {}, "loitering": {}, "fall": {}, "fight": {}, "tamper": {}}},
    "traffic": {"desc": "Vehicle line counting (one way / both) and number plates",
                "modules": {"vehicle_log": {}, "plates": {}, "tamper": {}}},
}


def apply_preset(cfg):
    name = (cfg or {}).get("preset")
    p = PRESETS.get(name)
    if not p:
        return cfg
    mods = cfg.setdefault("modules", {}) or {}
    cfg["modules"] = mods
    for m, defaults in p["modules"].items():
        mc = mods.get(m) or {}
        for k, v in defaults.items():
            mc.setdefault(k, v)
        mc["enabled"] = True
        mods[m] = mc
    return cfg
