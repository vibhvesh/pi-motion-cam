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


# ---- realistic pictures (AI-generated, tests/samples/gen_*.jpg), animated with OpenCV ----
#   sit    a guard sits still: "sitting", then "sitting idle"          sleep   a man lies on a bench: "lying", then "sleeping"
#   hammer the raised forearm swings once per second: repeated "hammering / hand work" at ~60/min
#   noplate a real car (plates_01 frame) whose number plate was painted over: the marked photo must still be saved
#   table  8 small tools; the light drops 12% in the first 6 s (no alert), at 9 s the phone is TAKEN and the scissors MOVE
import cv2, numpy as np
rng = np.random.default_rng(1)
def load(n): return cv2.resize(cv2.imread(str(ROOT / f"samples/{n}.jpg")), (960, 540))
def video(name, secs, frame, fps=FPS):
    if ONLY and name not in ONLY: return
    p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "960x540", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out / f"{name}.mp4")], stdin=subprocess.PIPE)
    for i in range(int(secs * fps)):
        f = frame(i / fps).astype(np.int16) + rng.integers(-3, 4, (540, 960, 1), dtype=np.int16)      # sensor noise
        p.stdin.write(np.clip(f, 0, 255).astype(np.uint8).tobytes())
    p.stdin.close(); p.wait(); print(out / f"{name}.mp4")
def erase(img, x, y, w, h):
    m = np.zeros(img.shape[:2], np.uint8); m[y:y + h, x:x + w] = 255; return cv2.inpaint(img, m, 5, cv2.INPAINT_TELEA)
sit, slp = load("gen_sitting"), load("gen_sleeping")
video("sit", 40, lambda t: sit)
video("sleep", 30, lambda t: slp)
ham = load("gen_hammer"); AX, AY, AW, AH = 392, 56, 80, 128           # forearm + hammer, elbow at the bottom left
wall = erase(ham, AX, AY, AW, AH); mask0 = np.zeros((540, 960), np.uint8)
diff = np.abs(ham.astype(int) - wall.astype(int)).max(2); mask0[AY:AY + AH, AX:AX + AW] = (diff[AY:AY + AH, AX:AX + AW] > 18) * 255
mask0 = cv2.morphologyEx(mask0, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
def hammer(t):
    a = -35 + 35 * math.cos(2 * math.pi * t); M = cv2.getRotationMatrix2D((435, 172), a, 1)
    arm, m = cv2.warpAffine(ham, M, (960, 540)), cv2.warpAffine(mask0, M, (960, 540))[..., None] / 255.0
    return wall * (1 - m) + arm * m
video("hammer", 30, hammer)
PL = Path("/workspace/pi-vision-data/clips/plates/plates_01_dyf5c1iX5Xc.mp4")
if PL.exists():
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", "12", "-i", str(PL), "-frames:v", "1", str(tmp / "car.png")], check=True)
    c = cv2.imread(str(tmp / "car.png")); c[470:550, 210:380] = (46, 44, 42); c = c[165:625, 60:490]; c[:150, 350:] = 120; bgc = np.full((540, 960, 3), 120, np.uint8); bgc[40:500, 265:695] = c
    empty = np.full((540, 960, 3), 120, np.uint8)
    video("noplate", 10, lambda t: bgc if 1 < t < 8 else empty)
tab = load("gen_table"); PH, SC = (476, 172, 125, 125), (676, 196, 122, 138)
gone = erase(erase(tab, *PH), *SC); x, y, w, h = SC; gone[y + 160:y + 160 + h, x + 65:x + 65 + w] = tab[y:y + h, x:x + w]
video("table", 20, lambda t: (tab if t < 9 else gone) * (1 - 0.12 * min(1, t / 6)))
