# PTZ Tracker

PTZ Tracker 1.2: head tracking and manual PTZ control for the Canon CR-N300, on Mac and Windows. It began as a Mac port of the Windows `tracker.exe`. It uses the same head-detection model (`models/head_640_v8s.onnx`) and the same pipeline: NDI video → YOLOv8 head detection → follow one head → PID → camera speed commands. On Apple Silicon it runs on CoreML (~5 ms per frame).

## Download

One release per version on the [Releases](https://github.com/jrsnleons/ptz-tracker/releases) page, with every build:

- **Windows** (10/11 x64): `PTZ-Tracker-Setup.exe` installs it with a Start menu and desktop shortcut. Or download `PTZ-Tracker-windows.zip`, unzip anywhere and run `PTZ Tracker.exe` (no install needed). Allow it through Windows Firewall (Private networks) on first run so NDI discovery works.
- **Mac** (Apple Silicon, macOS 13+): `PTZ-Tracker-mac.zip`. Unzip, drag *PTZ Tracker.app* to Applications, then right-click → Open the first time (it is ad-hoc signed, not notarized).
- **Linux** (x86_64): `PTZ-Tracker-x86_64.AppImage`, see [Linux](#linux-fedora-kde).
- `latest.json` is what the app reads to find updates.

### Updates
From 1.2.0 the app checks for a newer release a few seconds after launch and every 6 hours (*Settings → About* has *Check for updates* and a switch for the automatic check). A bar under the toolbar offers *What's new*, *Update now* and *Later*. *Update now* downloads the release, checks its SHA-256 from `latest.json`, then:

- **Windows** runs the installer silently (`/VERYSILENT`, same per-user location, no admin prompt); it relaunches the app.
- **Mac** unzips to a temp folder, and a small helper replaces `PTZ Tracker.app` once the app has quit, clears the quarantine flag and reopens it. If the app's folder isn't writable, it opens the download instead.
- From source (not a packaged app) it only tells you an update exists and opens the release page.

If tracking is on it asks to stop tracking first, and nothing ever installs on its own. If anything fails it shows the error and opens the downloaded file (or the release page). **Builds older than 1.2** (Windows 1.1.x, Mac 1.0) can't update themselves: install 1.2.0 by hand once.

## Branches

`windows-port` is the cross-platform source of truth: the Mac and Windows apps, packaging for both, and the release workflow. `master` is the older Mac-only line and is fast-forwarded to `windows-port` once 1.2 ships. The version lives in `ptztracker/version.py`; the specs, `build_win.ps1`, the installer and the release workflow all read it.

## Releasing

Bump `ptztracker/version.py`, update `packaging/RELEASE_NOTES.md` (the *What's new* section also becomes the in-app notes), commit, then `git tag v1.2.1 && git push --tags`. `.github/workflows/release.yml` builds Windows (`windows-latest`) and Mac (`macos-15`), self-tests each build (`--selftest`), and a publish job writes `latest.json` and creates the GitHub release. *Run workflow* on its own builds and tests both without publishing.

## Windows

Settings are in `%APPDATA%\PTZ Tracker\config.json`, logs in `%LOCALAPPDATA%\PTZ Tracker\Logs\` (`perf.log`, and `app.log` for errors).
If the NDI camera isn't listed, allow PTZ Tracker through Windows Firewall, or connect once with *Camera IP* filled in: from the next launch the app also asks the camera directly instead of relying only on network discovery.
Build on a Windows PC with Python 3.12: `powershell -ExecutionPolicy Bypass -File packaging\build_win.ps1` → `dist\PTZ Tracker\PTZ Tracker.exe`, the zip, and the installer if Inno Setup is installed. PyInstaller can't cross-compile, so on a Mac push a `v*` tag (or run the *Release* workflow): GitHub Actions builds, smoke-tests and publishes it.

## Linux (Fedora KDE)

**AppImage** (from the release that first includes it): download `PTZ-Tracker-x86_64.AppImage` from Releases, put it somewhere you keep it (e.g. `~/Applications`), `chmod +x` it and run it. The first launch adds *PTZ Tracker* to the app menu with its icon (`~/.local/share/applications/ptz-tracker.desktop`; it is updated if you move the file). *Update now* swaps the AppImage in place, like the Mac app, as long as its folder is writable. It needs glibc 2.35 or newer (Ubuntu 22.04, Fedora 36 and later).

Build one yourself with `PYTHON=.venv/bin/python packaging/build_linux.sh` (needs `pyinstaller==6.22.3` in the venv, plus `binutils` and `file`; it downloads `appimagetool` 1.9.1 into `build/`) → `dist/PTZ-Tracker-x86_64.AppImage`. The release workflow builds it on Ubuntu 22.04 and self-tests it.

**From source:**

1. `sudo dnf install uv git` (uv fetches Python 3.12 itself; Fedora's own Python may be newer).
2. `./run.sh`: the first run creates `.venv` and installs `requirements.txt` (NDI comes inside `cyndilib`, no SDK install needed).
3. Optional: `packaging/linux/install-desktop.sh` adds *PTZ Tracker* to the KDE app menu (with its icon) pointing at this folder. The AppImage leaves this entry alone; delete it if you switch to the AppImage.

**NDI|HX decoder.** The CR-N300 sends NDI|HX (H.264). On Linux the NDI runtime decodes it with FFmpeg 7's `libavcodec.so.61`, which new distros no longer ship (Fedora 45 has FFmpeg 9), so the video shows NDI's *Video decoder not found* card. `packaging/linux/ffmpeg_ndi.sh` builds a small LGPL FFmpeg 7.1 with only the H.264 / HEVC / AAC decoders (signature checked against FFmpeg's release key) and puts it next to `libndi`. The AppImage has it built in; from source, `./run.sh` builds it once on first run (needs `sudo dnf install gcc make nasm gnupg2`, about a minute).

Settings are in `~/.config/PTZ Tracker/config.json`, logs in `~/.local/state/PTZ Tracker/`. Copy `config.json` over from `%APPDATA%\PTZ Tracker\` on the Windows PC to keep presets, keys and plans. NDI discovery needs `avahi-daemon` running (it is by default) and firewalld letting mDNS and TCP 5960-5990 through; the Workstation/KDE zone does. If the camera still isn't listed, connect once with *Camera IP* filled in. Detection runs on the CPU (`onnxruntime`); with an NVIDIA card, `onnxruntime-gpu` in the venv adds CUDA.

## Run

Double-click **`PTZ Tracker.command`** in Finder, or run `./run.sh`. The first run creates `.venv`, which needs `uv` (`brew install uv`).
The first time it connects, macOS will ask to allow **Local Network** access. Click Allow, or the app will find NDI sources but get no video.

## Connecting to the CR-N300

| Setting | Value |
|---|---|
| Video | NDI → `LWNRA-PTZ_CAM (Channel 1)` (press ↻ to refresh) |
| Control | **Canon API** (the camera's own web API, the same one Canon's Remote Camera Control Application uses) → camera IP `192.168.254.122`, plus the camera's web login in *Settings → Camera* if it asks for one. Or **NDI PTZ** (uses the same NDI link), or **VISCA over IP** (port `52381`). |

The Camera IP is used whatever the control choice: it reads the position (stage boundary), the presets and the picture settings. VISCA over IP must be turned on in the camera's web settings. If it doesn't respond, try ticking "Raw VISCA". If the camera's DHCP address changes, update the IP. RTSP and webcams also work as video inputs, but RTSP adds latency, so NDI is better for tracking. The Canon API path was built from Canon's app and is not yet checked on the church CR-N300: run `python -m tests.canon_probe 192.168.254.122 > canon-probe.txt` there first (it moves nothing).

### Program monitor

*Program monitor…* (top bar) opens a small resizable window with a second NDI source, for watching the program feed while the main view stays on the PTZ camera (tracking always uses the main view). It uses its own low-bandwidth receiver and drops frames when busy, and remembers the source (`"monitor_ndi"`). The Osee GoStream Deck has no NDI output, so to see the program feed on other PCs install the DistroAV (OBS NDI) plugin in OBS on the streaming PC, enable *NDI Main Output* there, and pick that source in Program monitor.

## Using it

The window is the video with a bar floating at its bottom (**✕** release · **Start tracking** · **Stop**), and a column of cards on the right: the status card (target, pan/tilt step, zoom speed, *Auto-pick*), Presets, Manual, then *Picture* and *Stage*, which fold open with a click on their title (folded by default; the app remembers). While tracking, the video shows a lime frame, corner brackets on the person and *● TRACKING* with a clock. The last recalled preset lights up lime until you move the camera by hand. Animations are short and never slow the video; *Settings → About → Reduce motion* turns them off, and they pause by themselves while the video runs under 15 fps.

- **Drag on the video** to move the camera (drag toward where it should look; further = faster, up to the dashed ring). An arrow shows the drag. The speed comes from the drag length, not the Pan / tilt speed slider. **Scroll wheel** zooms. A click turns the camera to centre that spot (Canon API; tracking stops). *Move the camera from the video* under Manual turns dragging and click-to-aim off; then a click picks the head to follow, as before.
- **Presets:** click any of the 20 slots; the number keys follow the bank. Right-click a slot to store the current shot over it, rename it, or set its recall speed.
- **Click a head** in the video to follow that person, or turn on *Auto-pick* to follow the biggest head.
- The **shaded bottom zone** (Ignore below) is for the audience. Heads in it are never picked.
- Locks: *pan* / *tilt* / *zoom* (tilt and zoom are locked by default, like the Windows config).
- Using any manual control pauses tracking output until you let go.
- Settings are saved to `~/Library/Application Support/PTZ Tracker/config.json` (`%APPDATA%\PTZ Tracker\config.json` on Windows).

### Remote control (tablet / phone)
*Settings → Remote → Allow phones and tablets to control the camera* starts a small web server on port 8765 (only while the app is open). On the tablet, scan the QR code, or open the address shown (`http://<PC address>:8765`) and enter the PIN. Each device pairs once and keeps a token; *New PIN* changes the PIN for new devices, *Forget all paired devices* unpairs everyone. The page is `ptztracker/web/remote.html` (plain HTML/JS, no build step); the server is `ptztracker/remote.py` (aiohttp on its own thread) and the window glue is `ptztracker/remote_ui.py`. Every remote button calls the same window method as the keyboard. Held controls (joystick, zoom, focus) repeat every 100 ms and the PC lets go of any that stay quiet for 300 ms, or when the device disconnects. Settings live under `"remote"` in `config.json`.

#### Who drives (one at a time)
The PC drives the camera until a phone takes over: the remote shows *This PC is driving* with a **Take control** button. Once a phone has control, any key or click in the PTZ Tracker window takes it straight back (the phone gets *The PC took control*), and a phone that disconnects hands control back to the PC. Only the driver can move the camera; **Stop camera works from every device, always.**

#### OBS scenes on the phone
Like the OBS Blade app: a *Scenes* tab (on a tablet, a row under the presets) with one button per OBS scene, in OBS's order. A tap makes that scene live straight away with OBS's own transition, also in Studio Mode. The button says *Switching…* until OBS reports the change, then *● LIVE* in red, so the mark is always what OBS really shows, also after a switch made in OBS.

1. In OBS (28+): *Tools → WebSocket Server Settings → Enable*, then *Show Connect Info*.
2. In PTZ Tracker: *Settings → Switcher*, type the OBS address and password, and turn on *Let phones switch OBS scenes* (off by default; it applies to every paired phone).

Scenes don't move the camera, so they work without *Take control*: one person can drive the camera while another switches scenes. If OBS closes, the buttons grey out and the page says why. The GoStream is not touched: OBS gets its finished picture, so OBS scenes don't choose the camera.

#### From outside the church network (Tailscale)
The remote only listens on the local network. To use it from anywhere (home, mobile data), put the PC and your phone on the same [Tailscale](https://tailscale.com) account; nothing is opened to the internet and the church router needs no changes.

1. On the church PC: install Tailscale, sign in, and in the Tailscale admin console turn off *key expiry* for this PC so it doesn't drop off after 180 days. Set Tailscale to start with Windows (it does by default).
2. On your phone: install the Tailscale app and sign in with the same account (or a user invited to it).
3. In PTZ Tracker, *Settings → Remote* now shows a second address under *From anywhere (Tailscale)*, `http://100.x.y.z:8765`. Open it on the phone with Tailscale connected and pair with the PIN as usual. The QR code is still the local Wi-Fi address.
4. If the phone can't connect on Windows: the Tailscale adapter may be classed as a Public network, so allow PTZ Tracker through the firewall on Public networks too, or set the Tailscale network to Private.

Optional, for an HTTPS address (lets the page keep the phone screen awake): on the PC run `tailscale serve --bg 8765` (Administrator console on Windows) and open the `https://<pc-name>.<tailnet>.ts.net` address it prints. Don't use `tailscale funnel`: that makes the page public.

Off-network, held controls go through mobile data: a lag spike over 300 ms makes the PC stop the camera until the next repeat arrives, and the video preview uses data. PTZ Tracker must be open on the PC.

### Keys
Every key can be changed in *Settings → Shortcuts* (click a key, press the new one; Esc cancels, Backspace clears; a key already in use moves to the new action). Each action holds two keys. Defaults:

| Held while pressed | Pressed once |
|---|---|
| Pan left `A` `←` · right `D` `→` | Start/stop tracking `Space` |
| Tilt up `W` `↑` · down `S` `↓` | Release target `Esc` · Stop camera `X` |
| Zoom in `E` `+` · out `Q` `-` | Home `H` |
| Focus near `[` · far `]` | Pan/tilt speed slower `V` · faster `B` |
| | Zoom speed slower `F` · faster `G` |
| | Recall preset `1`–`9`, `0` · store with `Shift` + the key |
| | GoStream AUTO `F1` · Auto director on/off `F2` |
| | Mark a chapter `F3` · Mark the sermon start `F4` |

`⌘,` / `Ctrl+,` opens Settings and isn't rebindable. Keys are saved as `"keys"` in the config; missing entries fall back to the defaults, so old configs keep working. Go to stage shot, Focus once and Next preset bank have no key by default (set one in Settings → Shortcuts). Binds from 1.4 lose their old F / G / B / Z / C defaults so the new speed keys can have them; keys you chose yourself are kept.

### Speed
The Manual card has two dot meters (click or drag a dot), as in Canon's camera app: *Pan / tilt* in 16 steps (default 8) and *Zoom* from 1 to 100 %. Over the Canon API they send exactly what Canon's app sends for the same numbers. `V` / `B` move pan/tilt one step down / up and `F` / `G` move zoom 5 % down / up (no wraparound; set both increments in *Settings → Shortcuts*, saved as `"pt_step_inc"` and `"zoom_step_inc"`), with a toast on the video; the remote has *Slower* / *Faster*. Configs from 1.4 start at the nearest step. Manual pan/tilt starts and stops at once (a tap moves only as long as the key is down), and diagonals are normalised. A stop that does not reach the camera is sent again. *Slow down pan/tilt when zoomed in* is Canon's zoom-linked speed: over the Canon API the camera does it, otherwise the app does it from the position readout. Tracking is not affected; Stop camera is instant.

### Key layouts and Save
*Settings → Shortcuts → Key layouts* saves the current keys under a name and switches between saved sets. *Save* at the bottom of Settings writes everything to disk without closing the window; *Done* saves and closes.

### Presets
20 slots in a 5 × 4 grid. The number keys recall 1–10; `B` switches them to 11–20 (the grid dims the other bank). `Shift` + a number stores. With the Camera IP set the grid shows the camera's own preset names; right-click a slot to give it a name here instead (saved as `"preset_names"`). Over the Canon API, right-click → *Recall speed…* sets a speed for that preset (camera units, saved as `"preset_speeds"`, and sent with it when you store); without one, the camera recalls at the speed it saved with the preset. The stage-shot preset is marked *Stage* and asks before it is overwritten.

Each slot shows a **picture of its shot**. Storing a preset takes one from the video; a preset with no picture gets one a few seconds after you recall it, once the camera has stopped there. Right-click → *Retake picture from the video* or *Clear picture* if the camera's preset was changed somewhere else. Pictures live in `preset-pictures/` next to `config.json`.

### Preflight check
**Check** (top bar) runs a list of green / amber / red checks before the service: camera connected, video frame rate, the Camera IP's position readout, head detection on the GPU, the stage shot, ProPresenter's API, the GoStream, the on-air tally and the phone remote. Network checks run in the background, so the window never freezes; *Check again* reruns them.

### On-air tally and OBS (Settings → Switcher)
**GoStream tally** (on by default): the app keeps a connection to the GoStream (`gostream_ip`) and asks which input is on program. When it is the PTZ's input (*PTZ input*, same as the planner's Setup), the video shows the red *ON AIR* ring, also after a cut made by hand on the switcher. While the switcher reports nothing, the ring falls back to the auto director's guess. It only reads. The reply format comes from GoStream Control and is not yet checked on the real switcher: watch the *Status* line in that tab at a rehearsal.

**OBS** (off by default) is for chapter times and for [scenes on the phone](#obs-scenes-on-the-phone): OBS sees the GoStream's mixed output, so it cannot tell which camera is live, but it knows when the stream started. Turn it on with the streaming PC's address and password (OBS 28+: *Tools → WebSocket Server Settings → Enable*, then *Show Connect Info*). It changes nothing in OBS unless you let phones switch scenes, and reconnects by itself.

### Chapters (sermon markers)
**Chapters** (top bar) builds YouTube chapters for the service. `F4` marks the sermon, `F3` marks any other chapter (rename it in the window afterwards), and with a ProPresenter address set each new presentation (song titles) becomes a chapter by itself once the first mark is made. Times count from OBS's stream start when the OBS link knows it, else from *Stream started now*, else from the first mark. Marks closer than 10 s merge (the later title wins). *Copy for YouTube* puts the `00:00 Title` lines on the clipboard; they are also written to `chapters/<date>.txt` next to `config.json` after every mark, and the marks survive a restart. *New service* clears them; marks older than 12 hours are dropped at launch.

### Picture settings
With the Camera IP set, the **Picture** section on the main window shows the camera's own picture settings (exposure, AE level, iris, gain, shutter, ND, white balance and colour temperature, sharpness, black level, knee: whichever the camera reports), starting from its current values and following changes made elsewhere. Changes go out live, and every 2 seconds the app reads the real values back from the camera: if the camera didn't take a change, the control goes back to what the camera has and a note says so ("The camera kept Gain at 4 dB"). Iris, gain, ND, shutter and colour temperature are sliders; iris, gain and ND have an *Auto* tick box, and shutter and colour temperature have their mode drop-down on the same row. Preset buttons show the camera's own preset names unless you rename them here. Click *Picture* to fold it away. The value scales come from Canon's app and are unconfirmed on the CR-N300.

### Auto director (GoStream switching for worship)
**Auto director** in the top bar (or `F2`) switches the GoStream on its own between the fixed wide camera and this PTZ. It only switches at musical moments: a new song part (verse → chorus → bridge…), a slow or instrumental part, or a solo. Press `F2` again and it stops at once; it sends nothing more and the switcher is yours. While it runs, a red ring and *ON AIR* on the video mean this camera is on program (moves are seen live); an amber ring and *PROGRAM ?* mean the director has not switched yet, so it may be. It does not see what you do on the GoStream panel, so turn it off before switching by hand.

- **Cues.** ProPresenter is the main cue: each slide's *group* name (Verse 1, Pre-Chorus, Chorus, Bridge, Tag, Instrumental / Interlude / Intro / Outro, Solo) is the song part, and a change of group is a part change. A blank slide inside a part counts as instrumental. When ProPresenter is not set or has not changed slide for 30 s, the worship audio is the backup: a big change in the sound is a new part, a drop in loudness is an instrumental. Silence (between songs) gives no cues. Switches are at least 4 s apart.
- **Wide → PTZ: the PTZ moves off program.** The director cuts to wide, waits for the dissolve to finish, recalls the preset, and cuts to the PTZ once the position readout says it has stopped (or after 3 s without a Camera IP).
- **PTZ → PTZ: a slow pan on air.** When the PTZ is on program and the next part is another PTZ shot, the director stays on the PTZ and moves to the new preset on air, taking the **PTZ → PTZ move** time. Set it per lyric slide, per part, per song (the box above the song), or for everything in Setup (2–99 s, default 5); the most specific one wins. "Check plan" shows the time each pan will take. Over NDI/VISCA there is no timed move, so it uses a slow speed instead.
- **Director planner** (top bar) is where you prepare the service. Type ProPresenter's address (*ProPresenter → Settings → Network → Enable network*, e.g. `192.168.254.50:50001`), press *Load songs*, and pick a song. Each part gets a *Camera shot* (Wide, a PTZ preset, or Hold = no switch); open a part to change the shot at a given lyric line (e.g. the guitarist's preset where the solo starts). *Check plan* lists what will go on program and warns about PTZ → PTZ moves and presets with no name. Parts you leave alone use the *Suggested shot per part type* table at the bottom. *Open live song* jumps to whatever ProPresenter shows now. Plans save straight away (`"director_plans"`, by ProPresenter song id).
  - Each part has its own shot, even when a song repeats it (two *Interlude*s can use different presets). Plans from before this kept one shot per part name; every repeat starts with that shot, and the first change in the planner splits them.
  - A PTZ cue to the preset the PTZ is already on (on program) does nothing: no recall, no move.
  - Pre-roll: while the wide camera is on program, the PTZ already goes to the preset the *next* slide asks for, so on that slide it can cut at once.
  - The shot lists offer only presets stored on the camera (the ones with a name, 1–100); with no camera connected they offer 1–20.
  - *New move… → Slow zoom out*: the PTZ goes to the preset (or stays, if it is already there on air), then zooms out at the slowest speed for the set seconds, with no second preset used (`"14~20"` in the plan). A later cue back to that preset glides in again.
  - *Gain* (Canon API, camera in manual gain): per part or lyric slide, e.g. 12 dB on a dark slide. The director sets it when that slide comes up and puts the camera's earlier gain back on the next slide without one, or when it is turned off.
  - *Files → Export training data…*: every song in the loaded list, one JSON line per slide (`.jsonl`): song, part, part type, slide text, the switch made there (`cue`), the shot on program (`shot`, `shot_name`), move time and gain. It reads the slides from ProPresenter or the open snapshot.
- **Plan the day before**: at practice, someone at the church PC opens the planner and presses *Save snapshot…* (today's playlist, lyrics and slide pictures in one `.zip`) and sends you the file. On your laptop, *Open snapshot…* loads the songs with no ProPresenter, and you plan as usual. *Export plans…* saves every song's plan and the suggested shots to a `.json`; on the church PC, *Import plans…* adds them (a song in the file replaces the same song there; other songs stay). Typing a ProPresenter address leaves the snapshot.
- **Setup** (bottom of the planner): GoStream input of the wide cam (default 2) and of the PTZ (default 3), and the sound input that carries the worship mix. The switcher's address is `"gostream_ip"` in the config.
- Unconfirmed on the real gear: GoStream input numbering (input 3 is sent as index 2), ProPresenter's API on the church version (7.9+ needed), and the audio thresholds. Try it at a rehearsal first.

### Stage boundary (return to the stage shot)
1. Connect with **Camera IP** filled in. The app reads the camera's pan/tilt/zoom from the CR-N300's web API.
2. Frame the wide stage shot, press **Draw stage…**, and drag a box around the stage. That shot is saved as the *stage shot preset* (default 10, shown as *Stage* in the preset grid).
3. With tracking on, if the speaker stays outside the box for *Left stage for* seconds, or nobody is tracked for *Lost for* seconds, the camera goes back to the stage shot. The camera also never pans past the stage edges.
4. With *Resume tracking* on, it picks up whoever steps back onto the stage.

On the way back the app recalls the preset and checks the position readout to confirm the camera arrived. It retries once, and if the camera still isn't there it drives to the saved angles itself. If the camera reports a VISCA error, it shows in the Connection status.

### Tests
Run from the repo root (use the venv's Python; add `QT_QPA_PLATFORM=offscreen` on a machine without a display):
- `python -m tests.test_keys` key binds: defaults, round trip, conflicts, old configs, Shift+digit store, preset banks.
- `python -m tests.test_speed` speed steps and migration, ramp, diagonals, zoom scaling, and the window's manual move loop.
- `python -m tests.test_canon_http` the Canon API client against a fake camera: session, newest-write-wins, Canon's speed maths, preset recall / store, picture writes.
- `python -m tests.test_presets` key handling in the window: banks, names, the stage slot, rebinding, camera preset names and per-preset speed.
- `python -m tests.test_picture` VISCA picture bytes through a fake socket, NDI calls on a fake receiver, throttling, looks.
- `python -m tests.test_updater` version compare, `latest.json`, asset pick, SHA-256 (no network).
- `python -m tests.test_homing` runs a simulated camera, no hardware needed.
- `python -m tests.test_director` the auto director with fakes: part names, plans and *Check plan*, the switching state machine (PTZ never moves on program), audio cues on synthetic sound, ProPresenter parsing against a fake server, the GoStream cut bytes.
- `python -m tests.test_ui_anim` the animated widgets: switches, dot meters and folding cards keep their Qt behaviour, *Reduce motion* snaps them, old configs load.
- `python -m tools.ui_shots <folder>` renders the main window, Settings and Planner to PNGs with a fake frame (temporary config; add `QT_QPA_FONTDIR=C:/Windows/Fonts` offscreen on Windows).
- `python -m tests.test_worker` checks the worker with fake video: stall stop, homing without video, GUI frame dropping.
- Every second the app writes fps and timings to `~/Library/Logs/PTZ Tracker/perf.log` (also shown in the video HUD).
- `python -m tests.canon_probe <camera IP> [user password]` reads the real camera's web API (info list, session open/close) and moves nothing.
- `python -m tests.camera_stage_test` uses the real camera on the church network. It moves the camera and stores preset 10, then puts the camera back where it started.

### Editing the stage and the return trip
- **Edit stage** shows handles on the stage box. Drag an edge or corner to adjust it, or drag the middle to move the whole box. No need to redraw.
- **Return to stage speed** (1.00 = the camera's own preset speed). Lower it and the app drives the camera back itself at that capped speed, using the saved stage shot angles.
- **Resume zoom**: zoom to the level you want when someone comes back, press *Set resume zoom from current view*, and tick *When they return, ease to a set zoom while tracking*. Tracking restarts straight away and the position follows the person; only the zoom eases to that level. *Resume zoom speed* caps the zoom and pan/tilt speed while it does.
- *Resume tracking when someone is back on stage* turns the follow-again behaviour on or off.

### Tuning
- **Speed / Max speed**: how hard the camera chases, and the cap on that.
- **Deadzone**: the dashed box. The camera only moves once the head leaves it, which keeps it from hunting.
- **Curve**: above 1 means gentle near the target and faster when far away.
- **Frame X/Y**: where the head should sit in the shot (Y 0.33 = rule-of-thirds headroom).
- **Head size**: target head height for auto-zoom (only when zoom is unlocked).

## Building the Mac app

`packaging/build_app.sh` builds `dist/PTZ Tracker.app` and `dist/PTZ-Tracker-mac.zip` with PyInstaller (installs into `.venv`: `uv pip install --python .venv/bin/python pyinstaller`; set `PYTHON` to use another interpreter). It is ad-hoc signed, so the first launch needs right-click → Open. The app bundles the NDI library and the detection model; settings and the perf log stay in `~/Library`.
