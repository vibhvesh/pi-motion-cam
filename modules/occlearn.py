"""Crowd-count correction learning (mirror of docs/js/occlearn.js): learn a FACTOR (raw x f) or an OFFSET (raw + o) from the user's
corrections {raw, actual}; recent corrections weigh more. Stored as JSON on the Pi (occupancy_corrections.json)."""
import json
from pathlib import Path

MAX, DECAY = 50, 0.9


def fit(samples):
    s = [x for x in (samples or []) if isinstance(x.get("raw"), (int, float)) and isinstance(x.get("actual"), (int, float))][-MAX:]
    n = len(s)
    if not n:
        return {"mode": "none", "factor": 1.0, "offset": 0.0, "n": 0}
    w = [DECAY ** (n - 1 - i) for i in range(n)]
    srr = sum(wi * x["raw"] ** 2 for wi, x in zip(w, s))
    sra = sum(wi * x["raw"] * x["actual"] for wi, x in zip(w, s))
    sd = sum(wi * (x["actual"] - x["raw"]) for wi, x in zip(w, s))
    factor = min(4.0, max(0.3, sra / srr)) if srr > 0 else 1.0
    offset = min(20.0, max(-20.0, sd / sum(w)))
    ef = sum(wi * (x["actual"] - round(factor * x["raw"])) ** 2 for wi, x in zip(w, s))
    eo = sum(wi * (x["actual"] - max(0, round(x["raw"] + offset))) ** 2 for wi, x in zip(w, s))
    mode = "factor" if ef < eo or (ef == eo and all(x["raw"] > 0 for x in s)) else "offset"
    return {"mode": mode, "factor": round(factor, 3), "offset": round(offset, 2), "n": n}


def apply(raw, model):
    if not model or model.get("mode") == "none":
        return raw
    return max(0, int(round(raw * model["factor"] if model["mode"] == "factor" else raw + model["offset"])))


def describe(model):
    if not model or model.get("mode") == "none":
        return "no corrections yet"
    return f"learned x{model['factor']} from {model['n']} correction(s)" if model["mode"] == "factor" else f"learned {model['offset']:+g} people from {model['n']} correction(s)"


def load(path):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return []


def add(path, raw, actual):
    p = Path(path)
    s = load(p)
    s.append({"t": __import__("time").time(), "raw": int(raw), "actual": int(actual)})
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(s[-200:]))
    return fit(s)
