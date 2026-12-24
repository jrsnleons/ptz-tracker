"""The settings file: defaults, load and save."""
import json
import logging
import os
from dataclasses import asdict


from . import motion, platform_paths
from .stage import StageSettings
from .tracking import TrackSettings

log = logging.getLogger("ptztracker")


CONFIG_DIR = platform_paths.config_dir()
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")

DEFAULT_CONFIG = {
    "video": "NDI",
    "ndi_name": "",
    "ndi_high_bandwidth": False,
    "rtsp_url": "rtsp://192.168.0.80/stream1",
    "webcam_index": 0,
    "control": "Canon API",
    "camera_ip": "192.168.254.122",  # LWNRA-PTZ_CAM (Canon CR-N300) on the church network
    "gostream_ip": "192.168.254.123",  # GoStream switcher; the gostream_auto key presses its AUTO button
    "camera_user": "",  # the camera's web login, for the Canon API
    "camera_password": "",
    "visca_port": 52381,
    "visca_raw": False,
    "zoom_scaled_speed": True,  # slow pan/tilt down when zoomed in
    "pt_step_inc": 1,  # Pan / tilt slower / faster keys move this many of the 16 steps
    "zoom_step_inc": 5,  # Zoom slower / faster keys move the zoom speed this many %
    "keys": {},  # action -> [keys]; missing actions use keys.DEFAULTS
    "key_layouts": {},  # name -> saved "keys" dict
    "video_drive": True,  # drag on the video moves the camera (speed = drag length); a click off a head aims there
    "preset_names": {},  # "3": "Pulpit"; the camera's own names show when there is none
    "preset_speeds": {},  # "3": 40; recall speed in camera units (Canon API), else the camera's saved speed
    "preset_speed_default": None,  # recall speed for presets without their own; None = the camera's saved speed
    "preset_recall_secs": None,  # Canon API: presets without their own speed arrive in this many seconds; beats the default speed
    "monitor_ndi": "",  # NDI source shown in the Program monitor window
    "monitor_docked": False,  # Program monitor sits left of the PTZ view (PTZ + Program)
    "picture": {},  # camera -> last picture values sent
    "looks": {},  # name -> picture values
    "update_auto": True,
    "update_skip": "",
    "auto_pick": True,
    "reduce_motion": False,  # Settings > About: animations off
    "picture_open": False,  # rail tiles folded open (Picture, Stage)
    "stage_open": False,
    "tracking": asdict(TrackSettings()),
    "stage": asdict(StageSettings()),
    "remote": {},  # phone/tablet remote control; remote_ui.DEFAULTS fills it in
    "chapters": {},  # sermon markers options; chapters_ui.DEFAULTS fills it in
    "gostream_tally": True,  # read the GoStream's program input for the ON AIR ring (Settings → Switcher)
    "obs": {},  # OBS link: chapter times, scenes on phones (enabled, address, password, phone_scenes); obs_link.DEFAULTS fills it in
    "director": {
        "wide_input": 2,  # GoStream input of the fixed wide camera
        "ptz_input": 3,  # GoStream input of this PTZ
        "shots": {},  # part type -> "wide" / preset number; director.DEFAULT_SHOTS fills the rest
        "audio_device": "",  # sound input name for the audio backup; blank = system default
        "propresenter": "",  # "host:port" of ProPresenter's network API; blank = audio only
        "glide_secs": 5,  # PTZ -> PTZ on air: seconds the camera takes to reach the next preset
    },
    # ProPresenter presentation uuid -> {"name", "parts": {"Chorus#2": shot}, "slides": {index: shot}, "secs",
    # "part_secs", "slide_secs", "part_gain", "slide_gain"}. Part keys are per occurrence ("Interlude#2"); older plans
    # keyed parts by name ("Interlude"), which still applies to every occurrence until the planner splits it.
    "director_plans": {},
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with open(CONFIG_PATH, encoding="utf-8-sig") as f:  # -sig: Notepad/PowerShell add a BOM
            saved = json.load(f)
        tracking = {**cfg["tracking"], **saved.pop("tracking", {})}
        stage = {**cfg["stage"], **saved.pop("stage", {})}
        remote = saved.pop("remote", {})
        director = {**cfg["director"], **saved.pop("director", {})}
        cfg.update(saved)
        cfg["tracking"] = tracking
        cfg["stage"] = stage
        cfg["remote"] = remote if isinstance(remote, dict) else {}
        cfg["director"] = director
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, AttributeError):
        # keep the unreadable file: the next save would otherwise overwrite it with defaults
        log.exception("config.json could not be read; kept as config.json.bad, starting from defaults")
        try:
            os.replace(CONFIG_PATH, CONFIG_PATH + ".bad")
        except OSError:
            pass
    return motion.migrate_speed(cfg)


def save_config(cfg):
    """Writes a temp file and swaps it in, so a crash mid-write never leaves a half-written config.json."""
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, CONFIG_PATH)
