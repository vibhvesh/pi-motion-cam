"""Number-plate text rules and voting (mirror of docs/js/logic/platetext.js)."""
import re

L2D = dict(O="0", Q="0", D="0", I="1", L="1", Z="2", S="5", B="8", G="6", T="7")
D2L = {"0": "O", "1": "I", "2": "Z", "5": "S", "8": "B", "6": "G", "7": "T", "4": "A"}
STATES = set("AN AP AR AS BR CG CH DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR PB PY RJ SK TG TN TR TS UK UP WB".split())
CONF = dict(N="WMH", W="NMV", M="NWH", H="NM", U="VW", V="UW", K="X", X="K", O="D", D="O", R="P", P="R", T="J", J="T", C="G", G="C", L="I", I="L")


def coerce(s, shape):
    o = ""
    for c, k in zip(s, shape):
        v = (c if c.isdigit() else L2D.get(c)) if k == "D" else (c if c.isalpha() else D2L.get(c))
        if not v:
            return None
        o += v
    return o


def fix_state(v):
    """repair one look-alike letter of the state code (NB -> WB)"""
    if v[:2] in STATES:
        return v
    for i in (0, 1):
        for r in CONF.get(v[i], ""):
            t = v[0] + r + v[2:] if i else r + v[1:]
            if t[:2] in STATES:
                return t
    return None


def normalize(raw):
    """-> (plate, is_indian) or None. Indian: SS DD L{0,3} DDDD, or Bharat series DD BH DDDD L{1,2}. Other text is kept as read."""
    s = re.sub(r"[^A-Z0-9]", "", str(raw or "").upper())
    if not 4 <= len(s) <= 11:
        return None
    for dl in (2, 1):
        ll = len(s) - 6 - dl
        if 0 <= ll <= 3 and len(s) >= 8:
            c = coerce(s, "LL" + "D" * dl + "L" * ll + "DDDD")
            v = c and fix_state(c)
            if v:
                return v, True
    if len(s) in (9, 10):
        v = coerce(s, "DDLLDDDD" + "L" * (len(s) - 8))
        if v and v[2:4] == "BH":
            return v, True
    return (s, False) if re.search(r"\d", s) and len(s) >= 5 else None


class Vote:
    """Collects the reads of one vehicle and names the winner."""

    def __init__(self, min_conf=0.75, votes=2, indian_only=False):
        self.min_conf, self.votes, self.indian_only, self.reads = min_conf, votes, indian_only, {}

    def add(self, raw, conf):
        n = normalize(raw)
        if not n or conf < self.min_conf * (0.8 if n[1] else 1) or self.indian_only and not n[1]:
            return
        r = self.reads.setdefault(n[0], {"plate": n[0], "indian": n[1], "n": 0, "conf": 0.0})
        r["n"], r["conf"] = r["n"] + 1, max(r["conf"], conf)

    def winner(self):
        if not self.reads:
            return None
        # a text that is not a full Indian plate is often one with letters cut off: it needs two more equal reads
        w = max(self.reads.values(), key=lambda r: r["n"] * r["conf"] + 2 * r["indian"])
        return {**w, "sure": w["n"] >= self.votes + (0 if w["indian"] else 2) or w["indian"] and w["conf"] >= 0.93}
