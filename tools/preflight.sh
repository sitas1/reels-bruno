#!/usr/bin/env bash
# Post-render preflight + lint. Exit code 1 if any FAIL.
#   tools/preflight.sh reel.json [video]      (default video = "output" from reel.json)
# Checks: H.264 + AAC, 1080x1920, 30 fps, SDR BT.709 limited range (no HDR, no rotation), faststart,
# A/V same length, duration = (kept + freeze*speed)/speed (proves 1.15x applied, CTA not cut),
# loudness -14 +/-1 LUFS, true peak <= -1 dBTP; then re-runs lint-captions.py and edl-checklist.py,
# and writes a frame sheet (<work>/preflight-frames.png) at every card, punch-in and the end screen
# to inspect by eye: colours as the raw, face free, captions below the chin.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CFG="${1:?usage: preflight.sh reel.json [video]}"
HERE_DIR="$HERE" python3 - "$CFG" "${2:-}" <<'PY'
import json, os, re, subprocess, sys
sys.path.insert(0, os.environ["HERE_DIR"])
from reel_lib import load_cfg, WORK, P
cfg = load_cfg(sys.argv[1]); F = sys.argv[2] or P(cfg, cfg["output"])
fails = []
def ok(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c: fails.append(m)
p = json.loads(subprocess.run(["ffprobe","-v","error","-show_streams","-show_format","-of","json",F],
                              capture_output=True,text=True).stdout)
v = [s for s in p["streams"] if s["codec_type"]=="video"][0]; a = [s for s in p["streams"] if s["codec_type"]=="audio"][0]
ok(v["codec_name"]=="h264" and a["codec_name"]=="aac", f"codecs {v['codec_name']} + {a['codec_name']}")
ok((v["width"],v["height"])==(1080,1920), f"resolution {v['width']}x{v['height']}")
ok(v["r_frame_rate"]=="30/1" and v["avg_frame_rate"]=="30/1", f"fps {v['r_frame_rate']}")
ok((v.get("color_space"),v.get("color_transfer"),v.get("color_primaries"),v.get("color_range"))==("bt709","bt709","bt709","tv"),
   f"SDR BT.709 tv range ({v.get('color_space')}/{v.get('color_transfer')}/{v.get('color_primaries')}/{v.get('color_range')}), no HDR")
ok("rotation" not in json.dumps(v.get("side_data_list",[])) and v.get("tags",{}).get("rotate") in (None,"0"), "no rotation")
ok(int(a.get("sample_rate",0))==48000, f"audio {a.get('sample_rate')} Hz {a.get('channels')} ch")
with open(F,"rb") as fh: head = fh.read(1<<20)
ok(head.find(b"moov") != -1 and (head.find(b"mdat") == -1 or head.find(b"moov") < head.find(b"mdat")), "faststart (moov before mdat)")
vd, ad, dur = float(v["duration"]), float(a["duration"]), float(p["format"]["duration"])
ok(abs(vd-ad) < 0.1, f"A/V length {vd:.2f}/{ad:.2f} s")
tl = json.load(open(WORK(cfg,"timeline.json")))
exp = (tl["end"] + tl["freeze_1x"]) / tl["speed"]
ok(abs(dur-exp) < 0.1, f"duration {dur:.2f} s = (kept {tl['end']:.2f} + freeze) / {tl['speed']}x -> expected {exp:.2f} s")
err = subprocess.run(["ffmpeg","-hide_banner","-nostats","-i",F,"-af","loudnorm=print_format=json","-vn","-f","null","-"],
                     capture_output=True,text=True).stderr
L = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", err).group(0))
ok(abs(float(L["input_i"]) - cfg["lufs"]) <= 1.0 and float(L["input_tp"]) <= -0.9,
   f"loudness {L['input_i']} LUFS, true peak {L['input_tp']} dBTP (target {cfg['lufs']})")
print(f"     file {F}: {int(p['format']['size'])/1e6:.1f} MB, {dur:.2f} s")
# frame sheet: middle of each card's first state, punch-ins, last caption, end screen
edl = json.load(open(WORK(cfg,"edl.json")))
ts, seen = [], set()
for it in tl["items"]:
    base = it["id"].rsplit("_",1)[0]
    if base not in seen:
        seen.add(base); ts.append(((it["in"]+it["out"])/2)/tl["speed"])
off = 0
for s in edl["segments"]:
    if s["t"]: ts.append((off+0.6)/tl["speed"])
    off += s["end"]-s["start"]
ts += [0.5, dur-0.3]
ts = sorted(set(round(t,2) for t in ts if 0 <= t < dur))[:24]
tiles = []
for i,t in enumerate(ts):
    o = WORK(cfg, f"_pf{i:02d}.png")
    subprocess.run(["ffmpeg","-y","-loglevel","error","-ss",f"{t}","-i",F,"-frames:v","1","-vf",
                    f"scale=270:480,drawtext=text='{t:.1f}s':x=8:y=448:fontsize=24:fontcolor=white:box=1:boxcolor=black",o])
    tiles.append(o)
if tiles:
    cols = 8
    blank = WORK(cfg, "_pf_blank.png")
    subprocess.run(["ffmpeg","-y","-loglevel","error","-f","lavfi","-i","color=c=black:s=270x480","-frames:v","1",blank])
    while len(tiles) % cols: tiles.append(blank)
    args = sum((["-i",t] for t in tiles), [])
    rows = len(tiles)//cols
    layout = "|".join(f"{(i%cols)*270}_{(i//cols)*480}" for i in range(len(tiles)))
    subprocess.run(["ffmpeg","-y","-loglevel","error",*args,"-filter_complex",
                    f"xstack=inputs={len(tiles)}:layout={layout}","-frames:v","1",WORK(cfg,"preflight-frames.png")])
    for t in set(tiles): os.remove(t)
    print(f"     frame sheet for visual check: {WORK(cfg,'preflight-frames.png')}")
print(f"\nPREFLIGHT: {'OK' if not fails else str(len(fails))+' FAIL'}")
sys.exit(1 if fails else 0)
PY
r1=$?
echo; python3 "$HERE/lint-captions.py" "$CFG"; r2=$?
echo; python3 "$HERE/edl-checklist.py" "$CFG" >/dev/null; r3=$?; [[ $r3 -eq 0 ]] && echo "EDL: OK" || echo "EDL: FAIL (run edl-checklist.py)"
echo; if (( r1 || r2 || r3 )); then echo "RESULT: FAIL - do not deliver"; exit 1; else echo "RESULT: ALL PASS - inspect the frame sheet, then deliver"; fi
