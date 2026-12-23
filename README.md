# Pi Motion Cam: smart camera with 4 features (browser + Raspberry Pi / Linux)

- **Web app:** https://vibhvesh.github.io/pi-motion-cam/ runs on a phone or laptop. Pictures are analysed on the device itself.
- **Raspberry Pi 5 / Linux:** the same 4 features as a service that runs day and night, with a dashboard on port 8080.

Every feature works with the **camera**, a **video file** and a **live stream link**. Daily use, placement and privacy: [SOP.md](SOP.md) ([PDF](SOP.pdf)).

## The 4 features

| Feature | What it does | Models |
|---|---|---|
| 🐄 **Farm** | Draw a zone. Alerts when cattle, another animal or a person enters it, with a photo. | YOLOX |
| 🔒 **Theft** | Locks every item in the picture, small ones too, each with its own thumbnail. Things the model has no name for become *Unknown 1, Unknown 2 ...* Draw a box around anything it missed. Compares again every few seconds and alerts on moved, missing and new items. | YOLOX + shape and picture comparison |
| 🧍 **Person & work** | For each person in the zone: repeated work and its type with the rate per minute, sitting, sitting idle, lying, sleeping, idle time. | YOLOX + MoveNet pose |
| 🚗 **Car plates** | Reads the number plate. A vehicle whose plate is not found or not readable still gets a marked photo. | YOLOX + YOLOv9-t plate finder + CCT-XS reader |

The model files are in [docs/models](docs/models/README.md), are part of the repo and are used by both versions. Nothing else has to be downloaded.
YOLOX comes in two sizes: **Tiny** (accurate) and **Nano** (fast). *Auto* takes Tiny unless the device is too slow for it.

## Web app
1. Choose a feature.
2. Choose 📷 Camera, 📁 Video file or 📡 Live stream.
3. Farm and Person & work: draw a zone (tap the corners, then Done). Without a zone the whole picture is watched. Theft: press the lock button when everything is in place.
4. Events appear below with photos. Tap one to enlarge or save it; *Save CSV* saves the list.

Settings has the detector size, minimum confidence, night mode, sound, Telegram and **Save my zones and settings for the Pi (YAML)**.

**Live streams in a browser:** HLS links (`.m3u8`) from servers that allow it play directly. RTSP and other links need the relay in [relay/](relay/README.md). YouTube only plays as a preview unless the relay runs on a home connection (`tools/relay_tunnel.sh`), because YouTube blocks hosted servers. The Pi version opens RTSP, HLS, MJPEG and YouTube links itself.

## Install on a Raspberry Pi or Linux
A **64-bit** system with Python 3.9 or newer. Raspberry Pi with a camera:
```bash
curl -sSL https://raw.githubusercontent.com/vibhvesh/pi-motion-cam/main/get.sh | bash
```
Ubuntu / Debian / Raspberry Pi OS from a copy of the repo:
```bash
git clone https://github.com/vibhvesh/pi-motion-cam.git && cd pi-motion-cam
./tools/install_linux.sh                    # dashboard only, on port 8080 (test files and streams)
./tools/install_linux.sh --camera-service   # also the camera program
./tools/install_linux.sh --help             # --port N, --skip-apt, --no-service, --dry-run
```
Then open `http://<address>:8080`. **Upgrading:** run the same command again; your `config.yaml` is kept. Settings of features from before v15 are ignored, so switch on the features you want once.

Camera choice in `config.yaml`, `camera.source`: `picamera`, a USB camera (`0` or `/dev/video0`) or an `rtsp://` address.

### Dashboard
Live · Features (on/off and settings) · Zones (draw zones and item boxes) · Events (photos, search, CSV) · Test (file or stream) · Settings (camera, Telegram, password). Changes are used within about 2 seconds, no restart.

### Without the dashboard
```bash
./venv/bin/python main.py --source video.mp4 --feature plates --out test_out
./venv/bin/python main.py --source rtsp://user:pass@192.168.1.20/stream --feature farm --duration 60
```

### Output
| Path | Contents |
|---|---|
| `events/YYYY-MM-DD.csv` | every event: time, feature, type, severity, message, photo, crop, data |
| `captures/` | photos of the events |
| `summaries/` | daily summary |

### Telegram
Create a bot with @BotFather, send it a message, and enter the token and chat ID in Settings. Only alerts and warnings are sent.

## Limits
- **Plates** need a near, sharp, front or rear view. Reads can be wrong by a character; unsure ones say *please check*. In a busy road clip 8 of 24 vehicles were read, the rest got a photo only.
- **Farm:** cow, horse and sheep get mixed up. Buffalo are reported as cow, goats as sheep, and an animal part can be taken for a person. Far away animals and dark pictures are missed.
- **Theft** needs a camera that does not move. Names can be wrong (pliers shown as scissors); the comparison does not depend on the name. Edges and background can be locked as *Unknown*. Moving shadows can cause false alerts.
- **Person & work** needs the body in view. The work type is a broad group (for example tool / arm work), not a job name. *Sleeping* means lying still; it is not a medical check.
- Not a certified safety or security system.

## Tests
```bash
node tests/test_logic.js                                    # web logic
./venv/bin/pip install pytest && ./venv/bin/python -m pytest -q tests   # Pi: logic, all 4 features, camera service, dashboard, streams
python tests/make_synth_clips.py /tmp/pmc_clips             # clips for the browser tests
python tests/test_web_app.py                                # web app, phone + desktop (Playwright, Chrome)
python tests/test_dashboard_browser.py                      # dashboard, phone size
```
Tests ran on a PC with still pictures, clips composed from pictures, and one real traffic video. The Pi version has not yet been run on a real Raspberry Pi.

## Code layout
Each feature is its own module; the logic files need no camera, model or browser, so they can be tested alone.

| Part | Web (`docs/js/`) | Pi (`modules/`) |
|---|---|---|
| Farm | `features/farm.js`, `logic/farmlogic.js` | `farm.py`, `farmlogic.py` |
| Theft | `features/theft.js`, `logic/itemlock.js` | `theft.py`, `itemlock.py` |
| Person & work | `features/work.js`, `logic/workcycle.js`, `posture.js`, `personstate.js` | `work.py`, `workcycle.py`, `posture.py`, `personstate.py` |
| Car plates | `features/plates.js`, `logic/platetext.js` | `plates.py`, `platetext.py` |
| Tracking | `logic/tracker.js` | `tracker.py` |
| Models | `core/nets.js`, `core/worker.js` | `nets.py` |
| Main loop | `core/pipeline.js`, `core/engine.js` | `main.py`, `pipeline.py`, `live.py` |
| Sources | `core/stream.js`, `core/relay.js` | `filesource.py`, `streamsource.py`, `usbcamera.py` |
| Events | `core/events.js` | `events.py` |
| Screens | `ui.js`, `core/controls.js`, `core/streamui.js` | `webui/` |

`docs/streams.json` holds the sample streams, `relay/` the stream relay.
