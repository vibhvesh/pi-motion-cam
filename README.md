# Pi Motion Cam: modular smart camera (Raspberry Pi 5 + browser)

A smart camera made of separate modules that you switch on one at a time: attendance, in/out counting, restricted areas, fall and fight detection, farm boundary (cattle and people), locked state, vehicle line counting, work activity, and more.
It comes in two versions with the same modules:

- **Raspberry Pi 5** with a Camera Module (Python + OpenCV, runs 24/7 as a service)
- **Browser web app** at **https://vibhvesh.github.io/pi-motion-cam/**. It runs on a phone or laptop with all processing done locally, and is handy for trying modules and drawing zones.

📘 **Operating guide:** see [SOP.md](SOP.md) for the Standard Operating Procedure & best practices (placement, enrollment, checklists, privacy/DPDP, security, troubleshooting).

## Modules

| # | Module | What it does | Web | Pi |
|---|---|---|---|---|
| 1 | **Attendance** | Face recognition with IN/OUT log, bulk photo enrollment and an unknown-face labeling queue | face-api.js | face_recognition (`--face`) |
| 2 | **In/Out counter** | Multi-person tracking with IDs, counts crossings of a virtual line | ✅ | ✅ |
| 3 | **Restricted area** | Polygon zones; alerts when a person's feet enter; optional active hours | ✅ (tap to draw) | ✅ |
| 4 | **Fall detection** | Upright → lying (pose torso angle, or box shape) plus a sudden drop, then stays down N s | MoveNet | box heuristic, MoveNet TFLite optional (`--pose`) |
| 5 | **Fight / violence** ⚠️ *experimental* | 2+ people close together with high limb/motion energy for N s | MoveNet | pose or motion energy |
| 6 | **Perimeter / farm** | Tripwire line and/or zones for people **and animals**; night-friendly | COCO-SSD | MobileNet-SSD (`--dnn`) |
| 7 | **Loitering** | Same person in a zone (or in view) longer than N s | ✅ | ✅ |
| 8 | **Crowd / occupancy** | Live count with **raw and corrected** numbers. Type the real number into *Correct count* and it learns a factor/offset (stored in the browser, or `occupancy_corrections.json` on the Pi). Alert above a limit | ✅ | ✅ |
| 9 | **Animal detection** | Logs animals (cow, dog, horse, sheep, bird, cat, …) | ✅ | `--dnn` |
| 10 | **Vehicle log (line counting)** | Draw a line; counts vehicles crossing it **one way (A or B) or both ways** and logs direction + running count + snapshot | ✅ | ✅ (`--dnn`) |
| 14 | **Number plates (ANPR)** | Per tracked vehicle: finds the plate in the box, OCRs it, normalizes to Indian format (e.g. `WB06F5977`), logs IN/OUT time + snapshot, "vehicles currently inside" table, watchlist alerts, CSV. Also "read plate from photo". | tesseract.js (vendored) | pytesseract (`--ocr`) |
| 11 | **Locked state** *(replaces After-hours)* | Arm it: every object in view is locked with its position, including **small things the detector does not name** (labelled **Obj 1, Obj 2, …**). Every 10 s the scene is compared; alert if a locked object **moved** or went **missing**, or a **new** named object appeared (`Obj 3 moved` / `Obj 3 missing`, with a snapshot). Nothing should move. Optional schedule | ✅ | ✅ |
| 12 | **Camera tamper** | Covered or dark, blurred (Laplacian sharpness), moved (scene change) | ✅ | ✅ |
| 15 | **Farm boundary** | Draw a boundary (touch-friendly). **Alert** when livestock (cow, sheep, horse, dog) goes from outside to inside; **log** every human entry as its own event type. Separate on/off toggles for each, snapshots, counts per boundary | COCO-SSD | MobileNet-SSD |
| 16 | **Equipment watch** | Locks tractors, vehicles and equipment in view and alerts when one **moves or goes missing** (new objects are ignored) | ✅ | ✅ |
| 17 | **Work activity** | At least one person + repetitive motion (digging, hoeing, hammering) → *"work in progress: ~N repeated actions/min, X people"*, periodic progress summaries | ✅ | ✅ |
| — | **Motion snapshots** | Snapshot only when a tracked object has moved **at least its own size** (box width/height × a multiplier, default 1.0) — a person shifting a little does not fire it, a person walking across does | ✅ | ✅ `motion_alert` |
| — | **Daily summary** | Counts per module, attendance, vehicles and alerts; export it, or send it to Telegram at a set time | ✅ | ✅ `summaries/` |

Shared across all modules: a single **event bus**. Every event goes into one log (time, module, type, message, snapshot),
which you can export as CSV. Each module has its own **Telegram on/off switch and cooldown**.

**Not included: PPE (helmet/vest) detection.** No small, openly licensed model that runs in the browser or on the Pi CPU is readily available.

### Number plates: how it works and limits
Vehicles come from the detector (COCO-SSD on web, `--dnn` on Pi). For each new vehicle track the module searches the box for the plate (bright rectangular blob + edge-dense windows), segments the characters, estimates the tilt and deskews, then runs Tesseract (a few throttled attempts per vehicle, keeping the best). Results are normalized to `A-Z0-9` with Indian-format repair (e.g. `O→0` in digit positions, `NB→WB`). Direction: optional IN line; otherwise first read = IN and "not seen for N min" = OUT.
Limits: this is generic OCR, not a trained ANPR model. It needs a fairly close, sharp, daylight, front/rear view (plate ≥ ~100 px wide). Expect misreads at night, at an angle, with motion blur, with fancy fonts or two-line plates. Treat reads as hints and check the snapshot.

### Honest limitations
- **Fight** is a hand-written heuristic, not a trained classifier. Expect false alarms (dancing, sports) and missed events. Never rely on it for safety. (The experimental fire/smoke module was **removed in v13**.)
- **Fall** works best with a side or elevated view of the whole body. Lying down on purpose looks like a fall, so tune *Must stay down (s)*.
- The person detectors are lightweight (COCO-SSD lite / HOG / MobileNet-SSD), so small, distant or heavily occluded people and animals get missed. Tracking is simple centroid/IoU matching, so IDs can swap when people cross close together.
- On the Pi, HOG detects **people only**. Animals and vehicles need `--dnn`. MobileNet-SSD (VOC classes) knows bird, cat, cow, dog, horse, sheep, car, bus, motorbike and bicycle, but not bear or elephant.

### v9 tuning (from a 34-clip YouTube test, see `tests/data/test_clips_results.md`)
- **Plates:** crops upscaled so characters are ~32 px tall, CLAHE, edge + white/yellow colour + aspect-ratio plate search, two-line plate mode (top/bottom OCR'd separately), Indian-format reads accepted at any Tesseract confidence, majority vote per vehicle (`votes: 2`), trucks/buses searched too, defaults `min_confidence: 40`, `tries: 8`. Optional `./install.sh --alpr`: `plate_detector: onnx` (YOLOv9-t plate detector, finds plates even when the vehicle detector misses the truck) and `ocr_engine: fast_plate_ocr`.
- **Detector:** `detector.night.confidence: 0.3` at night (night enhancement kept); `track_lost_seconds: 3.5`.
- **Fall:** `down_seconds: 2.5`, `drop_fraction: 0.15`; without pose a box that gets wider than tall, or shrinks below 55 % height while dropping, counts as "down".
- **Fight (experimental):** `energy_threshold: 0.08`.
- **Tamper:** `hold_seconds: 1.5`, `scene_change: 0.3`, plus layout similarity (`structure_change`) and relative blur (`blur_ratio`) against a reference frame.

### Packages (v13): pick one, not sixteen modules
The web app opens with a **📦 Package** picker: **🐄 Farm monitor**, **🏠 Home / property security**, **🏬 Shop / public place**, **🚗 Traffic & gate** or **🧩 All modules (advanced)**. A package switches on the right modules with sensible defaults and hides the rest, and shows a one-line live summary. On the Pi, put `preset: farm_monitor` (or `home_security`, `shop`, `traffic`) in `config.yaml` (see the comment at the top of `modules:`); explicit module settings still win.

**🐄 Farm monitor** = *Farm boundary* + *Equipment watch* + *Work activity* (+ camera tamper).

### Farm boundary: cattle alert, human log (v13)
1. Pick the Farm monitor package → ▶ Start camera or 📁 Test with file. The video pauses on the first frame so you can draw.
2. Open **🐄 Farm boundary** → **➕ Draw zone**. On a phone: tap the corners (big numbered dots), then tap the first dot or press **Done**. Undo/Cancel buttons sit under the video. Several boundaries are allowed.
3. **Livestock** (cow, sheep, horse, dog by default) alerts **only when the animal's feet (bottom-centre of its box) go from outside to inside**. Animals already inside when the video starts do not alert. Entry needs 2 confirming frames, leaving needs 3, one animal keeps one identity (the detector often flips cow↔horse; classes are grouped), and a per-boundary cooldown stops spam. **People** entering are written to the log as their own event (`human_entry`).
4. Two switches (module card and **Settings**): *Alert on cattle entering* and *Log people entering*. Each event has a snapshot, labels and "now inside: N cattle · M people".
Pi: same logic (`modules/farmlogic.py`), config section `farm_boundary` (`cattle_entry`, `human_entry`, `cattle_classes`, `zones`); Equipment watch = `equipment_watch`, Work activity = `work_activity`, Locked state = `locked_state`, Vehicle log = `vehicle_log` (`direction: both|a|b`).

### Locked state (replaces After-hours)
**Arm** (or turn on *Auto-lock*, or give it a schedule): for the first seconds it learns the scene and locks every object seen steadily, with its position. Things the detector names (car, bottle, chair, …) stay under those names. **Small / unnamed things** it does not recognise (a pen, a coin, a tool) are found by edge/contour segmentation on a blurred grayscale frame (min. area ≈ 0.1 % of the frame, overlapping regions merged, at most ~30, boxes already covered by a named detection or covering > 40 % of the frame are skipped) and labelled **Obj 1, Obj 2, …**, with their boxes drawn. Every *Compare every* seconds (default 10) it compares: a named object that **moved** or is **missing**, a **new** named object, or an unnamed region that no longer matches its locked patch (`Obj 3 moved` / `Obj 3 missing`) → alert with a snapshot (moved = red box). Unnamed compare uses brightness-normalized cross-correlation in place, plus a local search for a shift, so a small lighting change does not fire. People who were already there when it locked are tolerated; a new person is "new". *Strictness* sets the tolerance (and the unnamed match threshold). Tick *Also lock small / unnamed objects* (on by default). Re-arm after you deliberately rearrange things. Pi: `locked_state.anon` / `anon_threshold` in `config.yaml`; re-lock by restarting/reloading config.

### v14 notes
Unnamed-object locker is its own module (`docs/js/lockanon.js`, `modules/lockanon.py`), used only by Locked state (not Equipment watch). Busy textured backgrounds (grass, fabric) can produce extra fragments or merge neighbouring articles; very low-contrast or tiny (< 0.1 % of the frame) objects may be missed; a large lighting change or camera shake can still false-alert. Objects that move farther than about a third of the frame are reported as missing rather than moved.

### Equipment watch
Same engine, but only for tractors/vehicles/equipment you choose (truck, car, bus, motorcycle, bicycle, chair, bench, suitcase, …): alerts on **moved** or **missing**, ignores new objects and people. The detector has no "tractor" class, so tractors usually come out as *truck* or *car*.

### Vehicle line counting
Draw a line (A/B arrows show the sides) and choose **Both ways**, **One way: A only** or **One way: B only**. Each crossing logs the direction, class, running A / B / total counts and a snapshot. Counting uses the vehicle's bottom-centre point crossing the line, with tracker identities so one vehicle counts once.

### Crowd count correction
The crowd card shows **Raw** (detector) and **Corrected**. Type the real number of people into *Actual number* and press **✔ Correct count**; each correction is stored (web: `localStorage`; Pi: `occupancy_corrections.json`, via the dashboard or `POST /api/occupancy/correct`) and the module fits a multiplicative factor or an additive offset (recent corrections weigh more, last 50 kept) and applies it from then on. **Forget corrections** resets it. Alerts use the corrected number.

### Work activity
Needs a person and repeated motion (a periodic signal in the person's box height/width/position or in the motion energy around people; detrended autocorrelation, period 0.5–6 s, consistent for 4 consecutive seconds). Reports *"Work in progress: ~N repeated actions/min, X people"* when it starts, a summary every *Progress report every* seconds (with the running total), and *"Work stopped"* when the rhythm ends or nobody is in view. It cannot tell *what* work it is, and slow or irregular tasks are not "repeated actions".

### Every module analyses a video file (v13)
**📁 Test with file** (on Android Chrome too: any video/image from the gallery or Files) and **📡 Stream URL** feed the **same** per-frame pipeline as the camera, so every enabled module runs on a file exactly as it does live. Events are tagged `source=file:<name>`. Modules that need a drawing (farm boundary, counter line, zones, vehicle line) pause the video on the first frame until you draw. On the Pi, `python main.py --source clip.mp4` does the same.

### v13 test results
`python tests/test_web_v13.py` (real Chrome + COCO-SSD, phone 412×915 and desktop) runs 37 cases: synthetic clips with known truth (`tests/make_synth_clips.py`: cow crossing once/twice, locked object moved/missing/added, a person bobbing vs standing) and real Creative-Commons clips (herding, black cattle herd, a road, traffic). All 37 passed; per-case counts are in `tests/data/v13_web_results.md`. Cattle alerts fired on the herding clips (6 and 5 boundary entries) and the black cattle herd; **not** on a night road clip, a thermal aerial clip or distant animals (the detector does not see them); a night deer clip fired once (deer read as cow).

### Linux install (Ubuntu / Debian / Raspberry Pi OS)
```bash
git clone https://github.com/vibhvesh/pi-motion-cam && cd pi-motion-cam
./tools/install_linux.sh                    # venv + OpenCV 4 + deps + MobileNet-SSD + systemd dashboard on :8080
./tools/install_linux.sh --camera-service   # also run the camera pipeline as a service
./tools/install_linux.sh --help             # --port N, --no-dnn, --skip-apt, --no-service, --dry-run
```
It installs the needed apt packages, creates `venv/` with **OpenCV 4** (`requirements-linux.txt`; OpenCV 5 breaks the detectors), downloads the 23 MB MobileNet-SSD model, writes `pi-motion-cam-web.service` (and `pi-motion-cam.service` with `--camera-service`) into systemd, enables and starts it, and prints the dashboard URL. Re-running is safe. Logs: `journalctl -u pi-motion-cam-web -f`. Uninstall: `sudo systemctl disable --now pi-motion-cam-web pi-motion-cam; sudo rm /etc/systemd/system/pi-motion-cam*.service`. Tested in a clean venv on Debian (dashboard served, `--dry-run` shows every step).

## Web app

Open https://vibhvesh.github.io/pi-motion-cam/ (it must be HTTPS for camera access) → **Start camera** → switch modules on in the **Modules** tab.
- Tap a module to see its settings, its live stats and its last 5 events. To draw a line or zone, tap **Draw**, then tap points on the video.
- **Events** shows the unified log with thumbnails and has CSV export. **Summary** shows today's numbers, exports JSON or CSV, and sends to Telegram (optionally every day at a set time).
- **Settings** covers detection confidence, motion sensitivity, detection rate, night mode (brightens frames and lowers the threshold), Telegram, and config export/import.
- **Export Pi config (YAML)** turns the lines, zones and settings you made in the web app into the `modules:` section of the Pi `config.yaml`.
- Performance: the object detector is throttled (fast while something moves, slow when idle). Pose runs only when a pose module is on **and** a person is in view (≤ 3 people, ~4/s), and never blocks detection. Faces run at ≤ 2/s.
- All models (TF.js, COCO-SSD, MoveNet, face-api) are served from this site. tfjs picks WebGL, then WASM, then CPU. Append `?backend=wasm` or `?backend=cpu` to the URL to force one.

### Test with a photo or video (web app v9)
Click **📁 Test with file** under the video, or drag and drop a file onto the video area.
- **Images:** run through all enabled modules. *Repeat frames* (default 10) feeds the same frame several times, so tracking, hold timers and occupancy can trigger.
- **Videos** (mp4, webm, and mov where the browser can decode it): play through exactly the same per-frame pipeline as the camera. You get play/pause, seek and 0.25–2× speed.
- You get the same overlays and toasts as live, plus a result panel with objects, counts per module and the events triggered.
- Events are tagged `source=file:<name>` in the Events tab and CSV.
- Telegram is **off** for test files unless you tick *Send Telegram alerts for test files*.
- **📷 Back to camera** returns to the live camera.

### Phone layout (web app v12)
On phones (≤600 px) the page never scrolls sideways. The video is full width, the controls stack two per row, and the status line sits just below the video instead of being squeezed into the header (`docs/js/layout.js`). The desktop layout is unchanged. `tests/test_web_responsive.py` checks 360×800, 412×915 and desktop in camera, file and stream modes.

**Distant or foggy cams:** the browser detector (COCO-SSD lite, run at about 300 px) can't see cars smaller than about 20 px. On a foggy wide highway view like Caltrans I-5 @ Pocket Rd, "0 obj" is normal most of the time; only nearer cars get detected. For testing, pick closer views (DelDOT US 13, Shibuya, Coldwater). Since v12, non-person boxes covering more than 55% of the frame are dropped (a lite-model whole-scene false positive).

### Test with a live stream URL (web app v11)
Click **📡 Stream URL**, paste a link or pick a sample (grouped by 🚗 Traffic / 🛍️ Shops / 🏙️ Public places / 🐄 Farm), then **▶ Play & analyse**. The stream goes through the same per-frame pipeline as the camera; **■ Stop** shows a summary. Events are tagged `source=stream:<host>`.
- **Direct in the browser:** HLS `.m3u8` (hls.js; native only on iOS Safari), MJPEG and mp4/webm from servers that send CORS headers. Stalled HLS is rebuilt after 30 s.
- **Automatically through the relay** (`relay/`, hosted free at `https://pi-motion-cam-relay.onrender.com`): RTSP, HLS/MJPEG without CORS (tried direct first), and YouTube. The relay re-serves the stream as CORS HLS. The free server sleeps after ~15 min idle; the first use then takes **30–60 s** while it wakes (the app shows a countdown).
- **YouTube on the hosted relay:** YouTube currently refuses cloud/datacenter IPs ("Sign in to confirm you're not a bot"; tested Render Singapore, Frankfurt and Virginia). The app then **plays the video as a preview** (embedded player, no error) and explains how to analyse it: run **`./tools/relay_tunnel.sh`** on your Pi or PC. It starts the same relay on your home connection (YouTube works there) plus a free Cloudflare quick tunnel, and prints an `https://….trycloudflare.com` address. Paste it in 📡 → **Relay server**, or open `https://vibhvesh.github.io/pi-motion-cam/?relay=https://….trycloudflare.com`. The Pi dashboard's 📡 stream test always handles YouTube directly.
- **Detector backend:** WebGL → WASM → CPU. Each backend is smoke-tested, the detector is warmed up and sanity-checked, and any WebGL failure while running (e.g. Android *"Failed to link vertex and fragment shaders"*) switches backend automatically. The header 🧠 badge shows the backend in use; ⚙️ Settings → *Detector backend* forces one (`?backend=wasm` works too). If no backend works, the app runs **motion-only** (labelled as such) and never emits person/vehicle/animal events.

### Sample public live streams (`docs/streams.json`, used by the web app, the Pi dashboard and the relay allowlist)
Checked live 2026-11-29. Public cams go offline or move (DOT cams are PTZ). US cams are dark roughly 05:30–17:30 IST; Philippine/Japan/Thai cams are best in the Indian daytime. No working public live cam in India was found (Indian city/traffic YouTube "lives" are mostly loops or offline).

| Category | Sample | Kind | Shows | Web app |
|---|---|---|---|---|
| 🚗 Traffic | [DelDOT](https://video.deldot.gov/live/KCAM004.stream/playlist.m3u8) | HLS | Busy divided highway + crosswalk, steady car/truck traffic. Test: counter, zones, vehicles. | ✅ direct |
| 🚗 Traffic | [Caltrans SR-99 @ Jack Tone Rd, Stockton CA](https://wzmedia.dot.ca.gov/D10/SJ_SB99_OffToJackToneRd.stream/playlist.m3u8) | HLS | California highway interchange (Pacific time: dark ~06:30-20:30 IST). | ✅ direct |
| 🚗 Traffic | [Caltrans I-5 @ Pocket Rd, Sacramento CA](https://wzmedia.dot.ca.gov/D3/5_Pocket_Rd_OC_SAC5_SB.stream/playlist.m3u8) | HLS | Interstate 5 freeway, steady traffic (Pacific time). | ✅ direct |
| 🚗 Traffic | [Shibuya Scramble Crossing, Tokyo](https://www.youtube.com/watch?v=dfVK7ld38Ys) | YOUTUBE | World-famous scramble crossing: crowds of pedestrians + cars/taxis. People counter, crowd, zones. | relay → home relay for analysis |
| 🚗 Traffic | [Abbey Road crossing, London (EarthCam)](https://www.youtube.com/watch?v=zMCea32gpmg) | YOUTUBE | Zebra crossing with cars, buses and tourists. Vehicles + pedestrians. | relay → home relay for analysis |
| 🚗 Traffic | [Coldwater MI](https://www.youtube.com/watch?v=1H0iTzv2jiQ) | YOUTUBE | Town-centre crossroads with cars, trucks and pedestrians. Test: plates (far), counter, zone, loitering. | relay → home relay for analysis |
| 🚗 Traffic | [Jackson Hole Town Square, Wyoming](https://www.youtube.com/live/1EiC9bvVGnk) | YOUTUBE | Town-square crossroads with cars, pickups and pedestrians (dark/lit at night in US Mountain time). Test: vehicles, zones, counter. | relay → home relay for analysis |
| 🚗 Traffic | [Springboro OH](https://www.youtube.com/watch?v=eAdWk0Vg64A) | YOUTUBE | Suburban traffic-light intersection, steady cars. Vehicle counter/zones. | relay → home relay for analysis |
| 🚗 Traffic | [Interstate 95, Greenland NH](https://www.youtube.com/watch?v=LsR7g7_Q6Fg) | YOUTUBE | Highway beside fields/wetland: fast traffic. Vehicles, perimeter line. | relay → home relay for analysis |
| 🚗 Traffic | [Davao City (Philippines)](https://www.youtube.com/watch?v=FWvIPfxK5Jo) | YOUTUBE | Asian city street: tricycles, motorbikes, jeepneys, pedestrians, shopfronts. | relay → home relay for analysis |
| 🛍️ Shops & stores | [Dodong Barber Shop interior, Davao City](https://www.youtube.com/watch?v=0Kaji9GHl68) | YOUTUBE | Inside a small shop: customers and staff. Occupancy, loitering, attendance-style tests. | relay → home relay for analysis |
| 🛍️ Shops & stores | [Maria's sari-sari store counter, Davao City](https://www.youtube.com/watch?v=CmtuOVxcKRo) | YOUTUBE | Small neighbourhood store counter with customers. Shop occupancy/counter. | relay → home relay for analysis |
| 🛍️ Shops & stores | [Cynthia Store interior, Davao City](https://www.youtube.com/watch?v=d17IkvT4EkQ) | YOUTUBE | Inside a small grocery store. Occupancy, after-hours, loitering. | relay → home relay for analysis |
| 🛍️ Shops & stores | [Sukhumvit Soi 11 shopfronts, Bangkok](https://www.youtube.com/watch?v=UemFRPrl1hk) | YOUTUBE | Night-market style street of shops/bars: pedestrians, motorbikes. | relay → home relay for analysis |
| 🛍️ Shops & stores | [Bankerohan public market fish stalls, Davao City](https://www.youtube.com/watch?v=xOGUzy6CMAg) | YOUTUBE | Market stall area (busy in the Philippine morning, 05:30-12:00 IST). | relay → home relay for analysis |
| 🏙️ Public places | [Temple Bar, Dublin (EarthCam)](https://www.youtube.com/watch?v=3nyPER2kzqk) | YOUTUBE | Busy pedestrian street in front of the Temple Bar pub: crowds. Crowd/occupancy, counter. | relay → home relay for analysis |
| 🏙️ Public places | [Ponte delle Guglie, Venice](https://www.youtube.com/watch?v=mt7uE-n0YPI) | YOUTUBE | Canal bridge with steady foot traffic and boats. | relay → home relay for analysis |
| 🏙️ Public places | [Shinjuku JR station / Omoide Yokocho, Tokyo](https://www.youtube.com/watch?v=GLQhbRGv5qU) | YOUTUBE | Rail tracks at Shinjuku station with trains + busy street. Station scene. | relay → home relay for analysis |
| 🏙️ Public places | [Bryant Park winter village rink, New York](https://www.youtube.com/watch?v=huYIgYbYQgM) | YOUTUBE | Skating rink + holiday market stalls in a public park. | relay → home relay for analysis |
| 🏙️ Public places | [Church Street Marketplace, Burlington VT](https://www.youtube.com/watch?v=zl1woMXGGmQ) | YOUTUBE | Pedestrian shopping street/market place with shopfronts. | relay → home relay for analysis |
| 🏙️ Public places | [Hollywood Beach Broadwalk, Florida](https://www.youtube.com/live/cmkAbDUEoyA) | YOUTUBE | Busy beachfront promenade: lots of walkers, joggers, cyclists, food truck. Best for people detection, zones, counter, loitering/crowd. | relay → home relay for analysis |
| 🐄 Farm & field | [DelDOT](https://video.deldot.gov/live/NCAM141.stream/playlist.m3u8) | HLS | Open farmland and a rural highway with passing cars/trucks. Test: perimeter line, animal, vehicles. | ✅ direct |
| 🐄 Farm & field | [DelDOT US 13 @ Jackson Ditch Rd (fields, Delaware)](https://video.deldot.gov/live/KCAM169.stream/playlist.m3u8) | HLS | Rural highway with open fields on both sides. | ✅ direct |
| 🐄 Farm & field | [Farm Sanctuary](https://www.youtube.com/watch?v=CvhjgMSzKWI) | YOUTUBE | Cows/goats in a barn and fenced pasture (explore.org). Test: animal, perimeter/zone, motion. | relay → home relay for analysis |
| 🐄 Farm & field | RTSP test `rtsp://127.0.0.1:8554/farm` | RTSP | Same cow-barn cam re-published as RTSP by MediaMTX on the Pi - tests the exact RTSP path an IP camera uses. | relay |

**Why an RTSP relay instead of a public RTSP URL?** Almost every "public RTSP test camera" on the internet is dead or firewalled now. `./tools/rtsp_relay.sh [source-url] [name]` downloads MediaMTX (one binary), re-publishes any HLS/YouTube cam as `rtsp://<pi>:8554/<name>` and reconnects if the source drops. That tests exactly the code path a real IP camera (`rtsp://user:pass@192.168.1.50:554/stream1`) uses. VLC on your phone can open it too.

## Pi dashboard (local web GUI)

The Pi serves its own management dashboard at **http://&lt;pi-ip&gt;:8080** (the installer prints the exact URL; `http://<hostname>.local:8080` usually works too). Open it from a phone or PC on the same Wi‑Fi/LAN.

| Tab | What you can do |
|---|---|
| 🎥 Live | MJPEG live stream with the same overlays as snapshots (boxes, IDs, lines, zones, face names) |
| 🧩 Modules | Turn each module on/off and edit its settings. Saving writes `config.yaml` (comments kept, `.bak` backup) and the camera service **hot-reloads** it within ~2 s; "Save & restart" restarts the service |
| ✏️ Zones | Tap on a fresh snapshot to draw restricted zones / loitering / occupancy polygons and counter / perimeter / plate lines; delete existing ones |
| 🧑‍💼 Attendance | **Unknown faces queue**: thumbnails from `unknown_faces/` with a name box → Enter or Save moves the photo to `known_faces/<name>/` (re-encoded automatically), or Discard. Bulk-upload enrollment photos for a name, list/delete known people, today's (or any day's) attendance log + CSV export |
| 📜 Events | Unified event log with snapshots; filter by date, module, severity, text; CSV |
| 🚗 Plates | Plate log, vehicles currently inside, watchlist editor, CSV |
| 🧪 Test file / stream | **📡 Live stream test:** paste an RTSP / HLS / MJPEG / YouTube URL (or pick a sample), set *Run for N s* (10–3600) and press ▶ Start. It runs `main.py --source <url> --duration N` (`modules/streamsource.py`) in a separate low-priority process: annotated MJPEG view, live counts, then events + snapshots. Telegram is off unless ticked. YouTube is resolved with `yt-dlp` and re-resolved on reconnect; drops reconnect automatically. **🧪 Test file:** upload an image or video (jpg/png/mp4/avi/mov/mkv/webm, ≤ 200 MB). It runs through the same `main.py` pipeline (`--source`, `modules/filesource.py` replaces picamera2) in a separate `nice`/`ionice` low-priority process. The live camera keeps running. You see an annotated MJPEG progress view, a result summary, events and annotated snapshots. Outputs go to a temp folder (the last 5 runs are kept), never to your real logs. Telegram is optional and off by default |
| ⚙️ Settings | Telegram bot token / chat id + **Send test**, camera/motion/detector settings, dashboard password |
| 🖥️ System | CPU temperature, disk, memory, load, uptime, start/stop/restart the camera service, view its logs |

- Runs as its own systemd service `pi-motion-cam-web` (so it stays up while the camera service restarts). The installer adds a narrow sudoers rule so it can only start/stop/restart `pi-motion-cam` and read its journal.
- Password: set `web.password` in `config.yaml` (or in Settings, or env `PMC_WEB_PASSWORD`). Empty = no login; anyone on your LAN can then open it. It's plain HTTP: don't port-forward it to the internet.
- The camera process shares frames with the dashboard via `/dev/shm/pi-motion-cam/` (`live.jpg`, `status.json`, ~5 fps, 960 px; tune `web.live_fps` / `live_width`).
- Run it by hand: `./venv/bin/python -m webui.server [--port 8080]`.
- Offline file test from the shell: `./venv/bin/python main.py --source clip.mp4 --out /tmp/test1 [--frames 10] [--telegram]`. This writes `result.json`, plus `events/`, `captures/` and so on under `--out`.
- Live stream test from the shell: `./venv/bin/python main.py --source <rtsp://…|https://….m3u8|https://www.youtube.com/live/…> --duration 60 --out /tmp/s1`. YouTube needs `./venv/bin/pip install -U yt-dlp` (in requirements.txt). If YouTube answers "confirm you're not a bot", the resolver retries with other player clients; you can also export a `cookies.txt` and set `PMC_YTDLP_COOKIES=/path/cookies.txt`. Streams are analysed live: the reader keeps only the newest frame, HLS segments are played back at the source fps, and a dropped stream reconnects (1→10 s backoff; 20→120 s for YouTube so the IP doesn't get rate-limited).
- There is no helmet/vest (PPE) module, so file tests can't check for PPE either.

## Raspberry Pi install

### 1. Camera
Bookworm auto-detects official cameras. Connect the ribbon cable with the Pi off, boot, then test with
`rpicam-hello -t 2000`. If the camera isn't detected, add `camera_auto_detect=1` (or e.g. `dtoverlay=imx708`) to `/boot/firmware/config.txt` and reboot.

### 2. One-line install
```bash
curl -sSL https://raw.githubusercontent.com/vibhvesh/pi-motion-cam/main/get.sh | bash
# with options (any combination):
curl -sSL https://raw.githubusercontent.com/vibhvesh/pi-motion-cam/main/get.sh | bash -s -- --dnn --pose --face
```
| Option | Adds | Size / time |
|---|---|---|
| `--dnn` | MobileNet-SSD detector (people + animals + vehicles) → set `detector.type: mobilenet_ssd` | ~23 MB |
| `--pose` | MoveNet Lightning TFLite + `ai-edge-litert` → set `pose.enabled: true` | ~3 MB |
| `--face` | `face_recognition` (dlib) for attendance | 30+ min build |
| `--ocr` | `tesseract-ocr` + `pytesseract` for the number plate module → set `modules.plates.enabled: true` | ~30 MB |
| `--alpr` | optional `onnxruntime` + open-image-models YOLOv9-t plate detector + fast-plate-ocr (MIT) → `plates.plate_detector: onnx`, `plates.ocr_engine: fast_plate_ocr` | ~60 MB |

The installer clones the repo to `~/pi-motion-cam` and creates a venv (`--system-site-packages`, so apt's picamera2/OpenCV are visible). It installs and starts two systemd services, `pi-motion-cam` (camera) and `pi-motion-cam-web` (dashboard), and prints the dashboard URL at the end. Pass `--no-service` to skip the services.

**Upgrade an existing Pi:** run the same one-liner again (it does `git pull` and then re-runs the installer with your options). Your edited `config.yaml` is kept (the new upstream one is saved as `config.yaml.upstream` so you can compare).

### 3. Configure (`config.yaml`)
Enable modules under `modules:`. Every module accepts `enabled`, `telegram`, `cooldown_seconds` and `active_hours` (`""` = always, or `"22:00-06:00"`, which can wrap past midnight).
Lines and zones use **normalized** coordinates (`[x, y]` as fractions of width/height). The easiest way to get them is to draw in the web app and use *Export Pi config*.

```yaml
detector: { type: mobilenet_ssd }        # or hog (people only, no download)
pose: { enabled: true }                  # after ./install.sh --pose
modules:
  counter:  { enabled: true, line: [[0.5, 0], [0.5, 1]], in_side: negative }
  zone_intrusion:
    enabled: true
    zones: [{ name: store-room, points: [[0.6,0.5],[0.95,0.5],[0.95,0.95],[0.6,0.95]] }]
    active_hours: "19:00-08:00"
  perimeter: { enabled: true, classes: [person, cow, dog, horse, sheep], line: [[0, 0.7], [1, 0.7]] }
  fall: { enabled: true, down_seconds: 2.5 }
```
How the Pi loop works: the lores stream runs motion and tamper checks on every frame. Detection runs every `interval_seconds` while there's activity, or `idle_interval_seconds` when idle, and feeds the tracker, then pose (optional), then the modules, then the event bus.
When it's dark (`detector.night`), frames get a CLAHE contrast boost and a lower confidence threshold.

### 4. Telegram
1. In Telegram, message **@BotFather** → `/newbot` → copy the token.
2. Send any message to your new bot.
3. Open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `"chat":{"id": ...}`.
4. Put both under `events.telegram` in `config.yaml`, or set env vars `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` (env wins).

Alerts are sent from a background thread with a per-module/type cooldown. The **daily summary** is written to `summaries/YYYY-MM-DD.json`
and sent at `summary.send_time`. To print today's summary at any time: `./venv/bin/python main.py --summary`.

### 5. Attendance & faces
Put clear photos in `known_faces/`, one or more per person: `alice.jpg`, `alice_1.jpg`, `alice_2.jpg` all count as *alice*. Each photo adds an encoding and matching uses the closest one, so 3–5 photos with different angles and lighting help.
- `attendance/YYYY-MM-DD.csv` gets `name, first_seen_in, last_seen_out`. Seeing someone again within `relog_gap_minutes` extends their OUT time.
- **Labeling unknown people:** each new unrecognized face is cropped to `unknown_faces/unknown_YYYYMMDD_HHMMSS_N.jpg`, and Telegram says *"Unknown person — please label in admin panel"*.
  The easiest way to label one is the dashboard's Attendance tab: type the name and press Enter. By hand, move the file to `known_faces/alice/` (or rename it to `known_faces/alice_3.jpg`). `known_faces/` and its subfolders are re-scanned automatically, so you don't need to restart.

### 6. Output files
| Path | Contents |
|---|---|
| `events/YYYY-MM-DD.csv` | Unified event log: timestamp, module, type, severity, message, track_id, snapshot |
| `captures/` | Annotated snapshots (boxes, IDs, lines, zones) for every event, plus face crops |
| `attendance/YYYY-MM-DD.csv` | Attendance |
| `summaries/YYYY-MM-DD.json` | Daily summary |
| `plates/YYYY-MM-DD.csv` | Number plates: plate, IN/OUT, time, confidence, snapshot |

### 7. Autostart service
`install.sh` installs and enables both services for you. To do it by hand (for example after `--no-service`):
```bash
sudo cp pi-motion-cam.local.service /etc/systemd/system/pi-motion-cam.service   # add Telegram env lines if you use env vars
sudo systemctl daemon-reload
sudo cp pi-motion-cam-web.local.service /etc/systemd/system/pi-motion-cam-web.service
sudo systemctl enable --now pi-motion-cam pi-motion-cam-web
journalctl -u pi-motion-cam -f
```

### Code layout
```
main.py                 camera loop, detector → tracker → pose → modules → event bus
modules/base.py         Module base class, Event, geometry & schedule helpers
modules/tracker.py      multi-object tracker (stable IDs)
modules/detectors.py    HOG / MobileNet-SSD, night enhancement
modules/pose.py         optional MoveNet TFLite
modules/events.py       event bus (CSV, snapshots, Telegram queue) + daily summary
modules/attendance.py   1  faces + unknown queue + attendance CSV
modules/counter.py      2  in/out line counter
modules/zones.py        3 6 7 8 9  zone intrusion, perimeter, loitering, occupancy (with learned correction), animal
modules/behavior.py     4 5  fall, fight (experimental)
modules/scene.py        12  tamper
modules/lockwatch.py    pure lock/compare engine · lockanon.py = unnamed Obj 1, Obj 2, … regions (edge/contour + NCC)
modules/locked.py       Locked state + Equipment watch (modules)
docs/js/lockanon.js     unnamed-object locker (web)
modules/farmlogic.py    pure farm-boundary entry state machine · farm.py = the module
modules/vehicle.py      vehicle line counting · work.py + workcycle.py = work activity · occlearn.py = crowd correction fit
modules/presets.py      package presets (farm / home / shop / traffic) applied via `preset:` in config.yaml
tools/install_linux.sh  Ubuntu/Debian/Pi OS installer (venv, OpenCV 4, systemd service)
docs/js/farmlogic.js lockwatch.js workcycle.js occlearn.js presets.js   pure logic + package picker (web); modules/{farm,locked,equipment,vehicle,work,occupancy,motion}.js
webui/server.py         Pi dashboard (Flask, port 8080); webui/static/ = its UI
modules/filesource.py   FileSource: image/video replacing picamera2 for --source tests
modules/streamsource.py StreamSource: RTSP/HLS/MJPEG/YouTube live stream replacing picamera2 (reconnect, yt-dlp)
modules/streamurls.py   stream URL helpers + loads docs/streams.json (no OpenCV import)
webui/streamtest.py     dashboard 📡 Live stream test API; webui/static/streamtest.js = its UI
tools/rtsp_relay.sh     MediaMTX + ffmpeg: re-publish an HLS/YouTube cam as rtsp://<pi>:8554/<name>
tools/relay_tunnel.sh   run relay/ at home + a free Cloudflare https tunnel (YouTube analysis in the web app)
relay/                  stream relay (Flask): YouTube/RTSP/no-CORS HLS -> CORS HLS; guard.py resolver.py sessions.py hlsproxy.py rtsp.py app.py
docs/js/layout.js       phone layout (status below the video)
docs/js/relay.js        web client for the relay · docs/js/stream.js stream playback · docs/js/streamui.js 📡 panel
tests/                  Flask test-client, main.py mock-camera and Playwright tests
docs/                   the web app (GitHub Pages): js/core.js, js/ui.js, js/modules/*.js, js/stream.js + js/streamui.js (📡 Stream URL), streams.json (samples)
```
