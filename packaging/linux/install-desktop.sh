#!/usr/bin/env bash
# Adds PTZ Tracker to the app menu (KDE / GNOME) for the current user, pointing at this checkout's run.sh.
# Undo: rm ~/.local/share/applications/ptz-tracker.desktop
set -e
root="$(cd "$(dirname "$0")/../.." && pwd)"
dest="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$dest"
cat > "$dest/ptz-tracker.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=PTZ Tracker
Comment=Head tracking and PTZ control for the Canon CR-N300
Exec="$root/run.sh"
Path=$root
Icon=$root/assets/icon.png
Terminal=false
Categories=AudioVideo;Video;
StartupWMClass=ptz-tracker
DESKTOP
command -v update-desktop-database >/dev/null && update-desktop-database "$dest" || true
echo "Added PTZ Tracker to the app menu ($dest/ptz-tracker.desktop)"
