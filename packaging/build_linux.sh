#!/usr/bin/env bash
# Builds dist/ptz-tracker/ with PyInstaller and wraps it as dist/PTZ-Tracker-x86_64.AppImage.
# PYTHON overrides the interpreter (CI uses the one from setup-python). Build on the oldest distro you want to support
# (CI uses Ubuntu 22.04): the AppImage needs a glibc at least as new as the build machine's.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-.venv/bin/python}"
TOOL_VERSION=1.9.1
TOOL="build/appimagetool-$TOOL_VERSION-x86_64.AppImage"

"$PY" -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging/ptz_tracker_linux.spec
# NDI|HX (the camera's H.264) needs FFmpeg 7's libavcodec next to libndi; newer distros ship a newer one
ndi_dirs=$(find dist/ptz-tracker/_internal -name 'libndi*.so*' -exec dirname {} \; | sort -u)
[ -n "$ndi_dirs" ] || { echo "libndi not found in the build"; exit 1; }
packaging/linux/ffmpeg_ndi.sh $ndi_dirs

APPDIR=build/AppDir
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/256x256/apps"
cp -a dist/ptz-tracker "$APPDIR/usr/lib/ptz-tracker"
cp assets/icon.png "$APPDIR/ptz-tracker.png"
cp assets/icon.png "$APPDIR/usr/share/icons/hicolor/256x256/apps/ptz-tracker.png"
cat > "$APPDIR/ptz-tracker.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=PTZ Tracker
Comment=Head tracking and PTZ control for the Canon CR-N300
Exec=ptz-tracker
Icon=ptz-tracker
Terminal=false
Categories=AudioVideo;Video;
StartupWMClass=ptz-tracker
DESKTOP
cp "$APPDIR/ptz-tracker.desktop" "$APPDIR/usr/share/applications/"
cat > "$APPDIR/AppRun" <<'APPRUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/ptz-tracker/ptz-tracker" "$@"
APPRUN
chmod +x "$APPDIR/AppRun"

if [ ! -x "$TOOL" ]; then
  mkdir -p build
  curl -fL -o "$TOOL" "https://github.com/AppImage/appimagetool/releases/download/$TOOL_VERSION/appimagetool-x86_64.AppImage"
  chmod +x "$TOOL"
fi
# --appimage-extract-and-run: works without FUSE (CI runners, containers)
ARCH=x86_64 "$TOOL" --appimage-extract-and-run --no-appstream "$APPDIR" dist/PTZ-Tracker-x86_64.AppImage
echo "Built dist/PTZ-Tracker-x86_64.AppImage ($(du -h dist/PTZ-Tracker-x86_64.AppImage | cut -f1))"
