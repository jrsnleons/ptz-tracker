"""Puts the AppImage in the KDE / GNOME app menu: a .desktop file and icon under ~/.local/share, refreshed each launch.

Only for the packaged AppImage (from source, packaging/linux/install-desktop.sh does the same for run.sh).
"""
import logging
import os
import shutil

log = logging.getLogger(__name__)

APP_ID = "ptz-tracker"


def desktop_entry(appimage, icon):
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=PTZ Tracker\n"
        "Comment=Head tracking and PTZ control for the Canon CR-N300\n"
        f'Exec="{appimage}" %U\n'
        f"Icon={icon}\n"
        "Terminal=false\n"
        "Categories=AudioVideo;Video;\n"
        f"StartupWMClass={APP_ID}\n"
        "X-PTZ-Tracker-AppImage=true\n"
    )


def install(appimage, icon_src, data_home=None):
    """Writes (or rewrites, if the AppImage moved) the menu entry. Returns the .desktop path, or None if nothing changed.
    Leaves alone an entry the user wrote themselves (no X-PTZ-Tracker-AppImage line), e.g. the from-source one."""
    data_home = data_home or os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    apps = os.path.join(data_home, "applications")
    icons = os.path.join(data_home, "icons", "hicolor", "256x256", "apps")
    path = os.path.join(apps, f"{APP_ID}.desktop")
    icon = os.path.join(icons, f"{APP_ID}.png")
    text = desktop_entry(appimage, icon)
    try:
        with open(path, encoding="utf-8") as f:
            old = f.read()
    except OSError:
        old = None
    if old == text:
        return None
    if old is not None and "X-PTZ-Tracker-AppImage=true" not in old:
        return None
    os.makedirs(apps, exist_ok=True)
    os.makedirs(icons, exist_ok=True)
    if os.path.isfile(icon_src):
        shutil.copyfile(icon_src, icon)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def install_for_running_appimage():
    """Called at startup; does nothing unless running as an AppImage. Never raises."""
    from . import platform_paths

    if not platform_paths.IS_LINUX:
        return
    img = os.environ.get("APPIMAGE")
    if not img or not os.path.isfile(img):
        return
    try:
        p = install(img, os.path.join(platform_paths.resource_dir(), "assets", "icon.png"))
        if p:
            log.info("added the app menu entry %s", p)
    except Exception:
        log.warning("could not add the app menu entry", exc_info=True)
