# OBS scenes on the phone remote

Approved in conversation on 2026-12-24.

## Intent
Switch OBS scenes from the phone, as the OBS Blade app does, but on the same page that drives the camera, so one
person doesn't have to jump between two apps during a service.

## Goals
- A *Scenes* tab on the phone remote, next to *Move* and *Presets*: one button per OBS scene, same names and order as OBS.
- One tap makes that scene live straight away, with whatever transition is set in OBS.
- The live scene is marked in red and stays right when someone switches in OBS itself; added, renamed, removed and
  reordered scenes show up by themselves.
- When OBS is not connected the buttons grey out and the page says why.

## Non-goals (for now)
Audio levels, starting or stopping the stream or recording, scene pictures, preview / studio mode, scene buttons or
keys on the PC. The GoStream and the ON AIR ring are not touched.

## What must not happen
- A phone changing the live stream when nobody at the PC allowed it: *Let phones switch OBS scenes* is off by default,
  and the PC checks it, not only the page.
- A tap that did nothing looking as if it worked: a failed switch shows a message on that phone, and the red mark
  always comes from OBS, never from the tap.
- OBS being slow or closed freezing the app or the camera controls.

## Constraints
- obs-websocket 5 (OBS 28+), over the connection the app already has for chapter times (same address, password, thread).
- The chapter times keep working as they do. Old configs keep loading; the new setting defaults to off.
- Scene switching does not need *Take control*: it doesn't move the camera, so one person can drive while another
  switches scenes.

## Approaches
1. **Extend the existing OBS connection (picked).** One connection, one address and password, one status line.
   The connection stops being read-only, so the text that promises that has to change.
2. **The phone talks to OBS directly.** No PC in between, but the OBS password would live on every phone, it needs a second
   address the phone can reach, and the PC's "allow" switch could not be enforced.
3. **A second OBS connection just for scenes.** Leaves the chapter code alone, but doubles the settings and the
   reconnect handling for no gain.

## Left to the builder
Message names, the tablet layout (scenes under the presets), wording of the messages, tests against the fake OBS.
Not tested on the church's OBS: to be tried there outside a service first.
