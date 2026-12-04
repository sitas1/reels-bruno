#!/usr/bin/env bash
# Session setup: Bebas Neue + OpenCV + checks. Idempotent; ~20-60 s on a fresh container.
#   bash tools/setup.sh
# Can also be used as the cloud environment's setup script (run from the folder holding the checkout):
#   if [ -d reels-bruno ]; then bash reels-bruno/tools/setup.sh; fi
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
ok(){ echo "OK   $*"; }; die(){ echo "FAIL $*" >&2; exit 1; }

# 1. fonts: Bebas Neue (captions + cards) - shipped in the repo (SIL OFL), download as fallback
mkdir -p "$HOME/.fonts"
if [[ -f "$ROOT/templates/fonts/BebasNeue-Regular.ttf" ]]; then
  cp -f "$ROOT/templates/fonts/BebasNeue-Regular.ttf" "$HOME/.fonts/"
elif ! fc-list | grep -i >/dev/null "Bebas Neue"; then
  curl -sSfL -o "$HOME/.fonts/BebasNeue-Regular.ttf" \
    https://github.com/google/fonts/raw/main/ofl/bebasneue/BebasNeue-Regular.ttf || die "could not get Bebas Neue"
fi
# Inter (small labels on cards) - optional, cards fall back to Arial/sans
if ! fc-list | grep -i >/dev/null "Inter"; then
  (apt-get install -y -qq fonts-inter >/dev/null 2>&1 || true)
fi
fc-cache -f >/dev/null
fc-list | grep -i >/dev/null "Bebas Neue" && ok "font Bebas Neue" || die "Bebas Neue not visible to fontconfig"
fc-list | grep -i >/dev/null "Inter" && ok "font Inter" || echo "WARN Inter missing - card labels use Arial"

# 2. python deps (OpenCV 4: version 5 dropped CascadeClassifier used by face-check.py)
python3 -c "import cv2; assert int(cv2.__version__.split('.')[0])==4; cv2.CascadeClassifier" 2>/dev/null \
  || pip install -q "opencv-python-headless>=4.8,<5" "numpy" 2>&1 | grep -v -i "warning" || true
python3 -c "import cv2,numpy; cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_default.xml')" \
  && ok "opencv $(python3 -c 'import cv2;print(cv2.__version__)')" || die "opencv"

# 3. ffmpeg with libass + libx264; headless Chrome for the card PNGs
command -v ffmpeg >/dev/null || { apt-get install -y -qq ffmpeg >/dev/null 2>&1 || die "ffmpeg missing"; }
ffmpeg -hide_banner -filters 2>/dev/null | grep >/dev/null " subtitles " && ok "ffmpeg libass" || die "ffmpeg without libass (subtitles filter)"
ffmpeg -hide_banner -encoders 2>/dev/null | grep >/dev/null libx264 && ok "ffmpeg libx264" || die "ffmpeg without libx264"
CH=$(ls /usr/bin/google-chrome /usr/bin/chromium /usr/bin/chromium-browser /opt/pw-browsers/chromium-*/chrome-linux*/chrome 2>/dev/null | head -1 || true)
[[ -n "$CH" ]] && ok "chrome $CH" || die "no Chrome/Chromium for card rendering"
chmod +x "$HERE"/*.sh
echo "setup done"
