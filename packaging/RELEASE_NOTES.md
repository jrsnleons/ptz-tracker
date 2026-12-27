## PTZ Tracker 1.7.1

### What's new
- **Picture settings show what the camera really has.** The app could say 15 dB of gain while the camera was still at 4 dB: when the camera ignored a change, or when a preset brought its own gain back. The app now reads the real values from the camera every 2 seconds, for every picture setting. If the camera didn't take a change, the control goes back and a note says so, for example "The camera kept Gain at 4 dB".

### In 1.7.0
- **Switch OBS scenes from your phone.** The phone remote has a *Scenes* tab with a button for every OBS scene, like the OBS Blade app. Tap one and OBS switches to it; the live scene is marked in red and follows changes made in OBS too. It works without *Take control*, so one person can drive the camera while another switches scenes. To turn it on, type the OBS address and password in *Settings → Switcher* and switch on *Let phones switch OBS scenes* (off by default; it applies to every paired phone).
- **OBS connects on the first try.** The connection sometimes failed at first and only came back 5 seconds later. This also affected chapter times.

### In 1.6.2
- **Stage shot knows where the camera is again.** Over the Canon API, 1.6.1 could keep an old camera position after a move, so the stage borders were drawn and checked in the wrong place and *Home* misjudged the trip back. The position now follows every move.

### In 1.6.1
- **ON AIR from the GoStream.** The red ring on the video now comes from the switcher itself: it shows whenever the PTZ's input is on program, also after a cut made by hand on the GoStream. If the switcher doesn't answer, the ring goes back to the auto director's guess. It only reads the switcher. Set it up in *Settings → Switcher* (switcher address and the PTZ's input).
- **OBS is only for chapter times now.** OBS sees the GoStream's mixed picture, so it can't tell which camera is live. In *Settings → Switcher*, OBS only gives the moment the stream started, so chapters line up with the YouTube video. If you set an OBS source in 1.6.0, it is no longer used.
- **Tidier top bar.** The buttons are in three groups: *PTZ + Program* and *Monitor*; *Check*, *Planner* and *Chapters*; then *Settings*.
- **Cleaner Check and Chapters windows.** Check says when it last ran and dims the old results while it checks again. Chapters has one big *Mark chapter* button, and **F3** / **F4** also work while the Chapters window is in front.
- **Planner: new song starts wide.** If the PTZ is on air when a new song begins, the director cuts to the wide shot first, so the move to the song's first PTZ shot isn't seen on the stream.
- **Planner: right parts when ProPresenter doesn't say the arrangement.** The director uses the arrangement the song's plan was saved with.
- **Canon API: position readout stays steady** while the camera is still.

### In 1.6.0
- **Preset pictures.** Each preset slot shows a picture of its shot. Storing a preset takes one; a preset without one gets it a few seconds after you recall it. Right-click a slot to retake or clear it.
- **Check before the service.** *Check* (top bar) lists the camera, video, camera position readout, head detection, stage shot, ProPresenter, GoStream and phone remote in green, amber or red.
- **Chapters (sermon markers).** **F4** marks the sermon, **F3** any other chapter, and each ProPresenter presentation (song titles) adds one by itself. *Copy for YouTube* gives the chapter list for the video description.
- **One driver at a time.** A phone must tap *Take control* before it can move the camera, and any key or click on the PC takes control back. *Stop camera* works from every device, always.
- **Less load while not tracking.** With tracking off, head detection runs a few times a second instead of on every frame, leaving more power for the stream.
- **Picture controls stay put.** Over the Canon API, controls such as light metering no longer disappear a couple of seconds after connecting ("not offered by this camera connection").
- **Choose how far the speed keys step.** *Settings → Shortcuts* sets how many steps Pan / tilt slower / faster move (default 1) and how many % Zoom slower / faster move (default 5).
- **Settings → Picture is gone.** Use the Picture panel on the main window (Canon API).

### In 1.5.4
- **Canon API works without a camera login.** The camera only lets a login ask for control priority, so without one the app got no session and preset names and picture changes never reached the camera. It now falls back to a normal session, like the camera's own web page.
- **Preset names go to the camera.** Storing a preset from the app saves its name on the camera too.
- **Preset recall in seconds.** Presets without their own speed can recall at the camera's saved speed, at a set speed, or arriving in a set number of seconds, like Canon's app.
- **Image stabilizer** (Off / On / Powered IS) in the Picture panel.
- **New keys** for gain up / down, colour temperature up / down and the next light metering mode. They start unset; pick keys in *Settings → Shortcuts*.
- **Zoom speed in 5 % steps**, preset names no longer clip, and dragging on the video has more room for a straight sideways pan.
- **Release (✕)** is greyed out unless someone is being followed, and its tooltip says what it does.
- **PTZ + Program** (top bar) shows the Program monitor beside the PTZ view, inside the main window.
- **Planner: each part has its own shot,** even when a song repeats it (two *Interlude*s can use different presets). Old plans start every repeat with the shot it had.
- **Planner: the PTZ gets there first.** While the wide shot is on air, the PTZ moves to the preset the next slide needs, so the cut is immediate. A cue to the preset the PTZ is already on does nothing.
- **Planner: right plan at a song change.** The director no longer falls back to the suggested shots (Wide, preset 1) on the first slides of a new song.
- **Planner: slow zoom out** from one preset, without using a second preset, and **gain per slide** (e.g. 12 dB on a dark slide, put back afterwards).
- **Planner: shot lists show the presets stored on the camera** (1–100), not just 1–20, and the white row highlight is gone.
- **Export training data** (*Files* in the planner): every slide with its song, part, text and the shot used, as a `.jsonl` file.
- **Update checks on Windows** use Windows' own certificate check, so a fresh PC can reach GitHub's download server.

### In 1.5.3.2
- **Picture panel sliders are easier to drag.** Gain, colour temperature and sharpness now have a full-width slider on their own row, and the − / + buttons show their symbols again.

### In 1.5.3.1
- **Linux build.** `PTZ-Tracker-x86_64.AppImage` runs on Fedora, Ubuntu and other distros (glibc 2.35+). Make it executable and run it; it adds itself to the app menu and updates itself like the Mac and Windows apps.
- **New look.** Warmer booth colours, speed dials for pan/tilt and zoom, short animations, and a tidier planner and Settings.
- **Keys let go when the window loses focus.** A camera move held on the keyboard stops if you click into another app, instead of carrying on.
- **Phone remote: Unpair removes just that device.** It can't reconnect without the PIN.
- **Safer updates.** A download that fails its checksum is deleted, never opened.

### In 1.5.3
- **Auto director.** Follows ProPresenter: each song part (verse, chorus, bridge…) gets a shot, and the app cuts the GoStream and moves the PTZ by itself. The worship audio is the backup cue. Turn it on with the *Auto director* switch or **F2**. A red tally on the video shows when the PTZ is on air.
- **Planner** (top bar). Pick a shot for each part of each song, or for one lyric line. *Check plan* shows what will go on program. Parts you skip use the suggested shot for their type.
- **Slow moves.** *New move* in a shot list makes a pan or a slow zoom-out from one preset to another over a set time (e.g. an audience pan 14 → 15). Fast and slow songs, and single parts, can set their own move time.
- **Plan the day before.** At practice, *Save snapshot…* in the planner saves today's playlist to one file. *Open snapshot…* plans from it on another computer with no ProPresenter. *Export plans…* / *Import plans…* move the plans to the church PC.
- **New look.** Dark side panel with tiles, a floating track bar, and easier-to-read hint text and selections.

### In 1.5.2
- **Camera control button.** *Camera control: On / Off* under the main video turns off click-to-aim, drag-to-move and scroll-zoom on the video. Off: a click picks the head to follow again.
- **Manual pan / tilt stops on release**, and a stop the camera misses is sent again. Taps no longer keep moving or overshoot.
- **Program monitor…** (top bar) opens a second NDI source in its own window, e.g. the program feed.
- **Presets** save the picture settings with them. Preset speed slider.
- **Picture panel** has −/+ buttons for gain, colour temperature (100 K steps) and sharpness. The mouse wheel no longer changes values there, so the panel scrolls.
- The side panel is wider.

### In 1.5.1
- **Settings are no longer lost.** Saving the config writes to a temp file first, so a crash mid-save can't wipe your settings. An unreadable config is kept as `config.json.bad`.
- **Canon login fixed.** The camera login is sent only when the camera asks for it. A refused login is retried at most every 10 seconds, and the status line says *needs the camera login*.
- **Zoom and presets.** Repeated zoom commands are no longer sent every frame, and recalling a preset no longer drops the next move.
- **Click to aim works without a stage.** It reads the camera position itself.
- **Picture panel.** Light metering shows one row, not two.
- **Phone remote.** Pairing uses a 6-digit PIN (old 4-digit PINs are replaced on start). The Manual panel layout no longer shifts on phones.

### In 1.5.0
- **Canon API control.** A new *Control* choice drives the CR-N300 the way Canon's Remote Camera Control Application does, over the camera's own web API. Enter the camera's web login in *Settings → Camera* if it asks for one. Existing setups keep their current control choice; NDI PTZ and VISCA still work.
- **Speeds like Canon's app.** Pan / tilt goes in 16 steps and zoom from 1 to 100 %. **V / B** step pan/tilt down / up and **F / G** step zoom. The five speed stops are gone; 1.4 settings start at the nearest step. *Focus once*, *Go to stage shot* and *Next preset bank* no longer have a key by default (set one in *Settings → Shortcuts* if you want it).
- **Camera presets.** The preset grid shows the names saved in the camera. Right-click a preset → *Recall speed…* to set how fast it moves there, or to store over that slot.
- **Picture on the main window.** Iris, gain, ND, shutter, colour temperature, shooting mode and light metering, built from what the camera reports. *Settings → Picture* stays for NDI PTZ / VISCA.
- **Move from the video.** Drag shows an arrow and its length sets the speed; a click turns the camera to that spot. A checkbox under Manual turns both off.
- **GoStream AUTO key (F1).** One key presses the switcher's AUTO button (preview to program) without GoStream Control open.
- **Phone remote:** *Slower* / *Faster* with the real speeds.
- Manual moves now start at full speed, and the Canon connection is kept open instead of reconnecting for each command.

### In 1.4.0
- **Separate speed sliders for Pan / tilt and Zoom.** The Manual panel now has two sliders instead of the 1-5 speed buttons, so you can set pan/tilt and zoom speed on their own, to any value you like.
- **Z and C still work.** They (and the speed buttons on the phone remote) move both sliders to the next of five speed stops: Crawl, Slow, Medium, Fast, Max. You can change each stop in *Settings → Shortcuts*.
- **Save button in Settings.** *Save* keeps your changes without closing the window. *Done* still saves and closes.
- **Key layouts.** In *Settings → Shortcuts → Key layouts* you can save your current keys under a name (like "Church" or "Laptop"), switch between saved layouts, and delete ones you don't need.

### In 1.3.0
- **Control the camera from a tablet or phone.** While PTZ Tracker is open on the PC, an iPad, Android tablet or phone on the same Wi-Fi can run it from the browser. There's nothing to install. Turn it on in *Settings → Remote*, then scan the QR code (or type the address and the 4-digit PIN). Use *Add to Home Screen* to open it like an app.
- The remote has a live preview (tap a head to follow it, drag to move the camera), start/stop tracking, Release, Auto-pick, Stage shot, presets 1–20, a joystick, zoom, focus, the five speed levels and Stop camera. On a phone, Move and Presets are two tabs.
- **Safe by design.** Remote control is off until you turn it on, works only on your own network, and each device pairs once with the PIN. *New PIN* changes the PIN; *Forget all paired devices* unpairs every device. If the tablet drops off Wi-Fi, locks or switches apps while you hold the joystick or zoom, the camera stops within a third of a second.
- The PC and any remotes can all drive at once, the last touch wins, and tracking, speed and preset names stay in sync on every screen. Storing presets from a remote is off by default (*Let remotes store presets*), and the stage shot preset can only be stored from the PC.
- On Windows, allow PTZ Tracker through the firewall on **Private networks** when asked, or the tablet can't connect.

### In 1.2.1
- Checks that updating from inside the app works. Nothing else changed since 1.2.0.

### In 1.2.0
- **Pick your own keys.** *Settings → Shortcuts* lists every action with its key. Click a key, press the new one, done. If the key was already used, the old action is cleared and shows a note, so a key never does two things. *Restore default keys* undoes it all.
- **Five speed levels from the keyboard.** Press **Z** for slower and **C** for faster (Crawl, Slow, Medium, Fast, Max). A short message on the video tells you the level, and the Manual panel has buttons for it too. Each level's speed can be changed in *Settings → Shortcuts*.
- **Smoother arrow keys / WASD.** The camera now eases in and out instead of jerking, diagonals are no faster than straight moves, and when you are zoomed in the camera pans more gently (it needs the Camera IP filled in).
- **20 presets**, in two banks. The number keys use presets 1–10; press **B** to switch them to 11–20. Right-click a preset to give it a name like "Pulpit". The stage shot preset is marked *Stage*, and the app asks before you save over it.
- **Picture settings.** *Settings → Picture* has exposure (auto or manual brightness, iris, gain, shutter) and white balance (auto, indoor, outdoor, once, manual). Changes happen live while you drag. *Save look…* keeps a named combination such as "Sunday morning"; *Reset camera to auto* undoes your changes. Contrast, saturation and sharpness only appear when the camera allows them (they can't be sent over NDI); the app logs what the camera offers so they can be added later.
- **Updates from inside the app.** When a newer version is out, a bar appears at the top: *What's new*, *Update now*, *Later*. Nothing installs by itself, and if tracking is on the app asks you to stop it first. *Settings → About* has *Check for updates* and a switch for automatic checks.
- One download page for Windows and Mac, one version number.

### Updating from an older version
**1.1.x on Windows and 1.0 on Mac can't update themselves.** Install 1.2.0 by hand once (below). After that, updates come from inside the app. Your settings and presets are kept.

### Install
**Windows (10/11):** download `PTZ-Tracker-Setup.exe` and run it (no admin needed). Or download `PTZ-Tracker-windows.zip`, unzip it anywhere and double-click `PTZ Tracker.exe`.
On first run, when Windows Firewall asks, allow PTZ Tracker on **Private networks** so it can find the NDI camera. Windows may show "Windows protected your PC" because the app isn't code-signed: click **More info → Run anyway**.

**Mac (Apple Silicon, macOS 13+):** download `PTZ-Tracker-mac.zip`, unzip it and drag *PTZ Tracker.app* to Applications. The first time, right-click it and choose **Open** (it isn't notarized). Allow **Local Network** access when macOS asks.

If the app ever closes by itself, send `app.log` and `crash.log` (*Settings → Camera → Open log folder*).
