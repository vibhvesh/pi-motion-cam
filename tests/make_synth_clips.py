"""Builds deterministic test clips from real photos / CC video frames (so the REAL detector is exercised, with known ground truth).
needs /workspace/pi-vision-data/clips/farm/farm_5_grazing.mp4 (CC, Wikimedia) and tests/samples/people.jpg.
usage: python tests/make_synth_clips.py OUTDIR      -> cow_cross, cow_twice, lock_moved, lock_missing, lock_added, lock_anon, work_bob, work_still (.mp4)
  cow_cross   a cow walks left->right through a pasture: a boundary on the right half fires EXACTLY ONE cattle entry
  cow_twice   in, out, in again: TWO entries
  lock_*      a static cow for 7 s then it MOVES / VANISHES / a second cow APPEARS (locked state + equipment watch)
  work_bob    the people photo bobs up and down every 2 s (digging-like repeated action, ~30/min); work_still = same photo not moving
  lock_anon   plain table: a pen-sized bar and a coin-sized disc; at t=8s the pen MOVES and the coin is REMOVED"""
import subprocess, sys
from pathlib import Path
from PIL import Image, ImageOps
ROOT = Path(__file__).resolve().parent
SRC = Path("/workspace/pi-vision-data/clips/farm/farm_5_grazing.mp4")
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
tmp = Path("/tmp/pmc_synth"); tmp.mkdir(exist_ok=True)
for name, t in (("cow", 1), ("bg", 9)):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", str(t), "-i", str(SRC), "-frames:v", "1", str(tmp / f"{name}.png")], check=True)
COW = Image.open(tmp / "cow.png").crop((250, 100, 620, 515)).convert("RGB")
BG = Image.open(tmp / "bg.png").convert("RGB").resize((960, 540))
FPS = 15

def cow(w=210):
    return COW.resize((w, int(COW.height * w / COW.width)))

ONLY = sys.argv[2:]          # optional: only these clip names
def render(name, secs, draw, bg=None):
    if ONLY and name not in ONLY: return
    d = tmp / name; d.mkdir(exist_ok=True)
    for f in d.glob("*.png"): f.unlink()
    src = bg if bg is not None else BG
    for i in range(int(FPS * secs)):
        fr = src.copy(); draw(fr, i / FPS); fr.save(d / f"{i:04d}.png")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i", str(d / "%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out / f"{name}.mp4")], check=True)
    print(out / f"{name}.mp4")

def put(fr, img, cx, foot_y=480):
    fr.paste(img, (int(cx - img.width / 2), int(foot_y - img.height)))

c1 = cow()
render("cow_cross", 10, lambda fr, t: put(fr, c1, -150 + t / 10 * 1250))
render("cow_twice", 17, lambda fr, t: put(fr, c1, -150 + (t / 7) * 1100 if t < 7 else 950 - ((t - 7) / 3) * 1100 if t < 10 else min(850, -150 + ((t - 10) / 4) * 1100)))   # in, out, in again - and it stays in for the last ~3 s
render("lock_moved", 12, lambda fr, t: put(fr, c1, 300 if t < 7 else 560))
render("lock_missing", 12, lambda fr, t: put(fr, c1, 300) if t < 7 else None)
c2 = ImageOps.mirror(cow(190))
def added(fr, t):
    put(fr, c1, 280)
    if t >= 7: put(fr, c2, 700)
render("lock_added", 12, added)
P = Image.open(ROOT / "samples/people.jpg").convert("RGB").resize((720, 540))
import math
def bob(fr, t, amp=26):
    fr.paste(P, (120, int(amp * math.sin(2 * math.pi * t / 2.0))))
render("work_bob", 30, bob)
render("work_still", 30, lambda fr, t: bob(fr, t, 0))

from PIL import ImageDraw
PLAIN = Image.new("RGB", (960, 540), (210, 208, 200))
def draw_anon(fr, t):
    d = ImageDraw.Draw(fr)
    px = 180 if t < 8 else 420
    d.rectangle([px, 220, px + 14, 330], fill=(28, 30, 38))          # pen-sized bar
    if t < 8:
        d.ellipse([680, 278, 718, 316], fill=(150, 85, 35))          # coin-sized disc
render("lock_anon", 16, draw_anon, bg=PLAIN)
