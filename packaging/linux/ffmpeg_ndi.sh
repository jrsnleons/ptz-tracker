#!/usr/bin/env bash
# The NDI runtime on Linux decodes NDI|HX video (H.264 / HEVC, what the CR-N300 sends) and AAC audio by loading
# FFmpeg 7's libavcodec.so.61 + libavutil.so.59 at run time. New distros ship a newer FFmpeg (Fedora 45: .so.63), so
# without this the video shows NDI's "Video decoder not found" card.
# This builds a small LGPL FFmpeg 7.1 with only those decoders (cached in build/ffmpeg-ndi) and copies the two
# libraries into each folder given: put them next to libndi, which looks in its own folder ($ORIGIN) first.
# Needs gcc, make, nasm (Fedora: sudo dnf install gcc make nasm). Usage: packaging/linux/ffmpeg_ndi.sh <dir> [dir...]
set -euo pipefail
cd "$(dirname "$0")/../.."
VER=7.1.4
KEY_FPR=FCF986EA15E6E293A5644F10B4322F04D67658D8  # FFmpeg release signing key, as listed on ffmpeg.org/download.html
OUT="$PWD/build/ffmpeg-ndi/$VER"

if [ ! -e "$OUT/lib/libavcodec.so.61" ]; then
  for t in gcc make nasm gpg; do command -v $t >/dev/null || { echo "Needs $t to build the NDI|HX decoder: sudo dnf install gcc make nasm gnupg2"; exit 1; }; done
  src="$PWD/build/ffmpeg-src"
  mkdir -p "$src"
  tarball="$src/ffmpeg-$VER.tar.xz"
  [ -f "$tarball" ] || curl -fL -o "$tarball" "https://ffmpeg.org/releases/ffmpeg-$VER.tar.xz"
  curl -fsSL -o "$tarball.asc" "https://ffmpeg.org/releases/ffmpeg-$VER.tar.xz.asc"
  # Check the release signature with FFmpeg's key, in a throwaway keyring (the user's own keyring is not touched)
  gh="$(mktemp -d)"; trap 'rm -rf "$gh"' EXIT
  curl -fsSL https://ffmpeg.org/ffmpeg-devel.asc | GNUPGHOME="$gh" gpg -q --import
  GNUPGHOME="$gh" gpg -q --with-colons --fingerprint | grep -q "^fpr:*$KEY_FPR:" || { echo "FFmpeg signing key fingerprint changed"; exit 1; }
  GNUPGHOME="$gh" gpg -q --status-fd 1 --verify "$tarball.asc" "$tarball" 2>/dev/null | grep -q "VALIDSIG $KEY_FPR" \
    || { echo "ffmpeg-$VER.tar.xz is not signed by the FFmpeg release key"; rm -f "$tarball"; exit 1; }
  rm -rf "$src/ffmpeg-$VER" && tar -xf "$tarball" -C "$src"
  (
    cd "$src/ffmpeg-$VER"
    ./configure --prefix="$OUT" --enable-shared --disable-static --disable-programs --disable-doc \
      --disable-autodetect --disable-network --disable-everything \
      --disable-avdevice --disable-avformat --disable-avfilter --disable-swscale --disable-swresample \
      --enable-decoder=h264,hevc,aac,aac_latm --enable-parser=h264,hevc,aac,aac_latm >/dev/null
    make -j"$(nproc)" >/dev/null
    make install >/dev/null
  )
  rm -rf "$src/ffmpeg-$VER"
fi

for dest in "$@"; do
  mkdir -p "$dest"
  cp -P "$OUT"/lib/libavcodec.so.61* "$OUT"/lib/libavutil.so.59* "$dest"/
  echo "NDI|HX decoder (FFmpeg $VER) -> $dest"
done
