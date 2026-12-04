#!/usr/bin/env bash
# Single-pass render of a reel (cuts, zoom, cards, captions, end freeze, 1.15x, -14 LUFS) - ONE encode.
#
#   tools/render.sh reel.json             -> final  (libx264 veryfast crf 17, 1080x1920, 30 fps, AAC 192k)
#   tools/render.sh reel.json preview     -> <work>/preview.mp4 (540x960 ultrafast, same timing) for face-check.py
#   tools/render.sh reel.json final --dry-run   -> only prints the ffmpeg command
#
# Recommended flow (preview and final in parallel, checks while the final encodes):
#   python3 tools/prep.py reel.json
#   python3 tools/edl-checklist.py reel.json && python3 tools/lint-captions.py reel.json
#   tools/render.sh reel.json preview && python3 tools/face-check.py reel.json &   # ~1 min
#   tools/render.sh reel.json                                                       # final
#   wait; tools/preflight.sh reel.json
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CFG="${1:?usage: render.sh reel.json [final|preview] [--dry-run]}"
MODE="${2:-final}"
shift $(( $# >= 2 ? 2 : 1 ))
for f in edl.json timeline.json subs.ass; do
  WORKDIR="$(python3 -c "import sys;sys.path.insert(0,'$HERE');from reel_lib import load_cfg,WORK;print(WORK(load_cfg('$CFG')))")"
  [[ -f "$WORKDIR/$f" ]] || { echo "missing $WORKDIR/$f - run: python3 tools/prep.py $CFG" >&2; exit 1; }
done
# refuse to render if the reel.json changed after prep (stale cuts/captions)
if [[ "$CFG" -nt "$WORKDIR/timeline.json" ]]; then
  echo "reel.json is newer than the prep output - run: python3 tools/prep.py $CFG" >&2; exit 1
fi
time python3 "$HERE/render_graph.py" "$CFG" "$MODE" "$@"
