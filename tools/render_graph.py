"""Single-pass render: cuts + zoom + cards + captions + end freeze + 1.15x + loudness, ONE ffmpeg encode.
Called by tools/render.sh (use that). Reads <work>/edl.json, timeline.json, subs.ass written by prep.py.

Usage: python3 tools/render_graph.py reel.json final|preview [--dry-run]

Order inside the graph (why it is in sync):
  cut/zoom/concat -> freeze (tpad) -> cards -> captions      all on the edited 1.0x timeline
  -> setpts=PTS/speed + fps=30  and  audio atempo=speed     speed-up applied LAST, video and audio together
Loudness: a quick AUDIO-ONLY measurement pass (no video decode), then loudnorm in linear mode in the
single encode, so the result lands on -14 LUFS.
Colour: no grade. The SDR BT.709 source (full-range yuvj420p from the phone) is converted once to
limited-range BT.709 and tagged as such. No HDR conversion, no transpose.
"""
import json
import os
import re
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reel_lib import FPS, H, W, WORK, P, load_cfg

AF = 0.03   # 30 ms audio fade at every cut: no clicks


def segment_chains(edl):
    px, py = edl["anchor"]
    v, a = [], []
    for i, s in enumerate(edl["segments"]):
        d, z = s["end"] - s["start"], s["zoom"]
        f = (f"[0:v]trim=start={s['start']}:end={s['end']},setpts=PTS-STARTPTS,"
             f"scale={W}:{H}:flags=lanczos:in_range=full:out_range=tv:in_color_matrix=bt709:out_color_matrix=bt709")
        if z != 1.0:   # punch-in around the chin line: face grows upwards, captions stay below the chin
            cw, ch = int(W / z) // 2 * 2, int(H / z) // 2 * 2
            f += f",crop={cw}:{ch}:{round(px - px / z)}:{round(py - py / z)},scale={W}:{H}:flags=lanczos"
        v.append(f + f",fps={FPS},setsar=1,format=yuv420p[v{i}]")
        a.append(f"[0:a]atrim=start={s['start']}:end={s['end']},asetpts=PTS-STARTPTS,"
                 f"afade=t=in:st=0:d={AF},afade=t=out:st={max(d - AF, 0):.3f}:d={AF},"
                 f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a{i}]")
    return v, a


def audio_tail(tl, speed):
    return f"apad=pad_dur={tl['freeze_1x']},atempo={speed}"


def measure_loudness(cfg, edl, tl):
    _, a = segment_chains(edl)
    n = len(edl["segments"])
    g = ";".join(a + ["".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1,"
                      f"{audio_tail(tl, cfg['speed'])},loudnorm=I={cfg['lufs']}:TP=-1.5:LRA=11:print_format=json[o]"])
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-vn", "-i", edl["source"], "-filter_complex", g,
                          "-map", "[o]", "-f", "null", "-"], capture_output=True, text=True).stderr
    return json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", err).group(0))


def build_cmd(cfg, mode, m=None):
    edl, tl = json.load(open(WORK(cfg, "edl.json"))), json.load(open(WORK(cfg, "timeline.json")))
    speed, frz, end = cfg["speed"], tl["freeze_1x"], tl["end"]
    total_final = (end + frz) / speed
    v, a = segment_chains(edl)
    n = len(edl["segments"])
    parts = v + a
    parts.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[vc][ac]")
    parts.append(f"[vc]tpad=stop_mode=clone:stop_duration={frz}[x0]")
    inputs, last = ["-i", edl["source"]], "x0"
    for k, it in enumerate(tl["items"], 1):
        d = it["out"] - it["in"]
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{d:.3f}", "-i", WORK(cfg, f"cards/{it['id']}.png")]
        f = f"[{k}:v]format=rgba"
        if it["fin"] > 0:
            f += f",fade=t=in:st=0:d={it['fin']}:alpha=1"
        if it["fout"] > 0:
            f += f",fade=t=out:st={max(d - it['fout'], 0):.3f}:d={it['fout']}:alpha=1"
        parts.append(f + f",setpts=PTS-STARTPTS+{it['in']}/TB[o{k}]")
        y = f"'-40*max(0,1-(t-{it['in']})/0.22)'" if it["fin"] > 0 else "0"     # entrance: slides down 40 px
        parts.append(f"[{last}][o{k}]overlay=x=0:y={y}:eof_action=pass:repeatlast=0:"
                     f"enable='between(t,{it['in']},{it['out'] - 0.001:.3f})'[x{k}]")
        last = f"x{k}"
    fonts = os.path.join(os.path.expanduser("~"), ".fonts")
    vtail = f"[{last}]subtitles=subs.ass:fontsdir='{fonts}',setpts=PTS/{speed},fps={FPS}"
    if mode == "preview":
        vtail += ",scale=540:960:flags=bilinear"
    parts.append(vtail + ",format=yuv420p[vout]")
    if m:
        ln = (f"loudnorm=I={cfg['lufs']}:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
              f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    else:
        ln = f"loudnorm=I={cfg['lufs']}:TP=-1.5:LRA=11"
    parts.append(f"[ac]{audio_tail(tl, speed)},{ln},aresample=48000[aout]")
    if mode == "preview":
        out = WORK(cfg, "preview.mp4")
        enc = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-c:a", "aac", "-b:a", "96k"]
    else:
        out = P(cfg, cfg["output"])
        os.makedirs(os.path.dirname(out), exist_ok=True)
        enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-profile:v", "high", "-level", "4.2",
               "-c:a", "aac", "-b:a", "192k"]
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-stats", *inputs,
           "-filter_complex", ";".join(parts), "-map", "[vout]", "-map", "[aout]", *enc,
           "-pix_fmt", "yuv420p", "-r", str(FPS), "-ar", "48000",
           "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-movflags", "+faststart", "-t", f"{total_final:.3f}", out]
    return cmd, out, total_final


def main():
    cfg = load_cfg(sys.argv[1])
    mode = sys.argv[2] if len(sys.argv) > 2 else "final"
    dry = "--dry-run" in sys.argv
    if mode not in ("final", "preview"):
        raise SystemExit("mode must be final or preview")
    if dry:
        cmd, out, tot = build_cmd(cfg, mode)
        print(" ".join(shlex.quote(c) for c in cmd))
        print(f"\n# dry-run: {mode} -> {out}  ({tot:.2f} s at {cfg['speed']}x); nothing was rendered", file=sys.stderr)
        return
    edl, tl = json.load(open(WORK(cfg, "edl.json"))), json.load(open(WORK(cfg, "timeline.json")))
    m = measure_loudness(cfg, edl, tl) if mode == "final" else None
    cmd, out, tot = build_cmd(cfg, mode, m)
    r = subprocess.run(cmd, cwd=WORK(cfg))          # cwd=work so subtitles=subs.ass needs no escaped path
    if r.returncode:
        sys.exit(r.returncode)
    print(f"{mode} ready: {out}  ({tot:.2f} s at {cfg['speed']}x)" + (f"; source loudness {m['input_i']} LUFS" if m else ""))


if __name__ == "__main__":
    main()
