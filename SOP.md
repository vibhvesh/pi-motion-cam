# Pi Motion Cam v15: operating guide (SOP)

Web app: https://vibhvesh.github.io/pi-motion-cam/ · Pi dashboard: `http://<pi-address>:8080`

## 1. What it is for
Four features: **Farm** (cattle, animals and people entering a zone), **Theft** (items moved or missing), **Person & work** (repeated work, sitting, sleeping, idle time) and **Car plates**. It helps people watch; it does not replace guards, safety equipment or a doctor. A person checks every alert before acting on it.

## 2. Camera placement
Fix the camera firmly, avoid pointing it at the sun or bright windows, and add light at night.

| Feature | Placement |
|---|---|
| Farm | High on a pole or building, looking over the field. The animals' feet must be visible, because the feet decide whether they are inside the zone. |
| Theft | A camera that never moves, seeing all items without anything in front. A plain, evenly lit background works best. No fans, screens or curtains in view. |
| Person & work | From the side or at an angle, 2 to 6 m away, with the whole body and the hands in view. |
| Car plates | At a gate or speed breaker, looking at the front or rear at a small angle. The plate should be at least about 100 pixels wide. Avoid headlight glare. |

Raspberry Pi: use the official 27 W power supply and active cooling, 64-bit system, wired network if possible.

## 3. Installation
1. Install the 64-bit Raspberry Pi OS and check the camera with `rpicam-hello -t 2000`.
2. Run `curl -sSL https://raw.githubusercontent.com/vibhvesh/pi-motion-cam/main/get.sh | bash`. On a Linux PC: `./tools/install_linux.sh` (add `--camera-service` for a USB or network camera).
3. Open the dashboard. In **Settings** choose the camera, set a password, and enter Telegram if wanted.
4. In **Features** switch on only what you need. In **Zones** draw the zones.

To upgrade, run the same command again. Your settings are kept.

## 4. Using each feature

### Farm
1. Draw the zone on the ground line of the field. Without a zone the whole picture is watched.
2. Choose which of cattle, other animals and people should alert. The rest is only logged.
3. Walk through the zone once and check that the event appears.

### Theft
1. Put everything in its place and lock the items.
2. Check the thumbnails: every item you care about must be there. Draw a box for a missing one and give it a name.
3. An alert shows *moved*, *missing* or *new item*. When you move things on purpose, unlock first and lock again after.
4. Too many false alerts: use low sensitivity, or switch off small items.

### Person & work
1. Draw the work area as a zone.
2. Set the idle time (default 20 seconds) and the sleep time (default 10 seconds). For real use a longer idle time, such as 300 seconds, gives fewer alerts.
3. Repeated work shows its type and rate per minute after several repeats. If small hand work is missed, use high sensitivity.

### Car plates
1. Aim the camera at the gate. Every vehicle gets one entry with a photo.
2. An entry shows the plate, with *please check* when unsure. *Unreadable plate* and *Plate not detected* entries have the photo only. Compare the photo with the text before using a plate for anything important.
3. Enter plates in the watch list to be alerted when they appear. Switch on *Indian plates only* if no others are expected.

## 5. Testing first
Test with a recording of your own place before relying on it: web app → Video file, or dashboard → **Test** → choose the feature, then a file or a stream link. Note what was missed and what was false, change one setting, and test again. Repeat after moving the camera.

## 6. Checklists
**Daily:** the dashboard says *Camera running* · the live picture is current and sharp · look through the events.
**Weekly:** clean the lens · check that zones still fit the picture · trigger one test event per feature · lock theft items again if the place changed.
**Monthly:** delete old photos and events · update the system · back up `config.yaml`.

## 7. Handling an alert
1. Open the photo. Is it real?
2. Real: act by your own site rules, and save the photo and the CSV line.
3. False: note the reason (light, shadow, wrong name) and adjust the zone or the sensitivity.

## 8. Privacy
- Put up a sign that cameras, work monitoring and number plate reading are in use, with a contact.
- Tell workers clearly what is recorded and why before using Person & work. Do not use an idle or sleeping entry alone to punish someone.
- Pictures of people and plate records are personal data (India: Digital Personal Data Protection Act, 2023). Collect only what you need, keep it safe, delete it after a set time (for example 30 days), and take legal advice for your case.
- No cameras in toilets, changing rooms or towards neighbours.
- The web app analyses pictures on your device. Photos leave it only if you switch on Telegram; a relay, if used, carries the stream you open.

## 9. Security
- Set a dashboard password. Never open port 8080 to the internet; use Tailscale or WireGuard from outside.
- `config.yaml` and `config.yaml.bak` hold the Telegram token and passwords. Do not share them.
- If a Telegram token leaks, revoke it with @BotFather and enter the new one.

## 10. Problems

| Problem | What to do |
|---|---|
| Dashboard does not open | `sudo systemctl restart pi-motion-cam-web`, check the address with `hostname -I` |
| Camera not running | `journalctl -u pi-motion-cam -n 50`; only one program can use the camera at a time |
| Installer says 64-bit is needed | Install the 64-bit system; the models do not run on 32-bit |
| Slow | Switch on fewer features, or choose the Nano detector |
| Nothing found | More light, camera nearer, lower the minimum confidence |
| Items keep "moving" | Fix the camera, steady the light, use low sensitivity, lock again |
| Plates only as photo | Camera nearer and straighter, slower vehicles, more light |
| YouTube link fails on the Pi | `./venv/bin/pip install -U yt-dlp` |
| YouTube is only a preview in the web app | YouTube blocks hosted servers. Use the Pi version, or run `tools/relay_tunnel.sh` at home |
| Web app shows the old version | Close the tab and reload the page |

## 11. Known limits
See *Limits* in the README. In short: plates can be wrong by a character, animals get mixed up, item names can be wrong, and work types are broad groups. The Pi version was tested on a PC, not yet on a real Raspberry Pi, so do a full test on yours first.
