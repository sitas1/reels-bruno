"""Shared logic for the reel pipeline (used by prep.py, render_graph.py and the checks).

Everything is driven by one config file per reel (reel.json, see templates/reel.example.json).
Times in reel.json are SOURCE times (seconds in the raw file), exactly as in transcricao.json.

Two fixes from reel #3 live here and must not be removed:
  * FRAME-GRID FIX  - every EDL boundary is snapped to the 1/30 s frame grid. Without it each
    trimmed segment is rounded to whole frames by ffmpeg and the error accumulates
    (reel #3: +0.25 s over 40 segments), so captions and cards drift late.
  * WORD-TIMESTAMP FIX - Whisper sometimes places a word on top of a measured silence
    (reel #3: "um" at 60.50-61.32 over the silence 60.69-61.15). Such a word is re-timed to
    start right after the silence, otherwise the cut removes it from the captions.
"""
import json
import os
import re
import subprocess

FPS = 30
W, H = 1080, 1920

DEFAULTS = {
    "speed": 1.15,                 # final video speed (applied to video AND audio in the same pass)
    "freeze": 2.5,                 # end screen length in FINAL seconds (last frame held)
    "lufs": -14.0,
    "silence_db": -42,
    "silence_min_detect": 0.25,
    "min_cut": 0.30,               # only silences at least this long are shortened
    "keep_pause": 0.22,            # pause left in place of a removed silence
    "keep_after_question": 0.35,   # dramatic pause after a question
    "merge_silence_gap": 0.10,
    "alt_zoom": [1.0, 1.04],
    "anchor": [560, 1340],         # zoom fixed point (x, chin line y) in 1080x1920 coords
    "extra_cuts": [],
    "punch_in": [],
    "word_fixes": [],
    "word_retime": [],
    "forbidden_caption_words": ["CLOUD"],
    "allow_number_cards": False,
    "cards": [],
}


# ---------------------------------------------------------------- config / paths
def load_cfg(path):
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    for k, v in DEFAULTS.items():
        cfg.setdefault(k, v)
    cfg["_dir"] = os.path.dirname(os.path.abspath(path))
    cfg.setdefault("work", "work")
    cfg.setdefault("output", "renders/reel-final.mp4")
    return cfg


def P(cfg, rel):
    return rel if os.path.isabs(rel) else os.path.join(cfg["_dir"], rel)


def WORK(cfg, name=""):
    d = P(cfg, cfg["work"])
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, name)


def repo_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fr(x):
    """FRAME-GRID FIX: snap a time to the 1/30 s grid."""
    return round(round(x * FPS) / FPS, 4)


# ---------------------------------------------------------------- source analysis
def source_duration(src):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
         "-show_entries", "stream=nb_read_packets,r_frame_rate", "-of", "json", src],
        capture_output=True, text=True, check=True).stdout
    s = json.loads(out)["streams"][0]
    num, den = map(int, s["r_frame_rate"].split("/"))
    if num / den != FPS:
        print(f"WARNING: source is {num/den:.3f} fps; pipeline output is {FPS} fps")
    return round(int(s["nb_read_packets"]) * den / num, 4)


def detect_silences(cfg):
    """Audio analysis only (no video is decoded or written)."""
    cache = WORK(cfg, "silences.json")
    src = P(cfg, cfg["source"])
    key = [os.path.getsize(src), cfg["silence_db"], cfg["silence_min_detect"]]
    if os.path.exists(cache):
        c = json.load(open(cache))
        if c.get("key") == key:
            return [tuple(x) for x in c["silences"]]
    err = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", src, "-vn", "-af",
         f"silencedetect=noise={cfg['silence_db']}dB:d={cfg['silence_min_detect']}", "-f", "null", "-"],
        capture_output=True, text=True).stderr
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    sil = list(zip(starts, ends))
    merged = []
    for s, e in sil:
        if merged and s - merged[-1][1] < cfg["merge_silence_gap"]:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    json.dump({"key": key, "silences": merged}, open(cache, "w"))
    return merged


# ---------------------------------------------------------------- words
def raw_words(cfg):
    data = json.load(open(P(cfg, cfg["transcript"]), encoding="utf-8"))
    words = []
    for seg in data["segments"]:
        for w in seg.get("words", []):
            text = w.get("word", w.get("w", "")).strip()
            s, e = w.get("start", w.get("s")), w.get("end", w.get("e"))
            if text.startswith("-") and words:          # "pré" + "-venda," -> "pré-venda,"
                words[-1]["w"] += text
                words[-1]["e"] = e
            else:
                words.append({"w": text, "s": s, "e": e, "orig": text})
    return words


def fixed_words(cfg, silences=None, log=None):
    """Transcript words with the brief's corrections and the WORD-TIMESTAMP FIX applied."""
    log = log if log is not None else []
    words = raw_words(cfg)
    for fx in cfg["word_fixes"]:
        m = [w for w in words if abs(w["s"] - fx["t"]) < 0.06 and w["w"] == fx["from"]]
        if len(m) != 1:
            raise SystemExit(f"word_fix not found exactly once: {fx}")
        m[0]["w"] = fx["to"]
        log.append(f"fix  {fx['t']:7.2f}  {fx['from']!r} -> {fx['to']!r}")
    for rt in cfg["word_retime"]:
        m = [w for w in words if abs(w["s"] - rt["t"]) < 0.06 and w["orig"] == rt["word"]]
        if len(m) != 1:
            raise SystemExit(f"word_retime not found exactly once: {rt}")
        m[0]["s"] = rt["start"]
        log.append(f"retime {rt['t']:7.2f} {rt['word']!r} -> starts {rt['start']}")
    if silences:
        for w in words:
            d = w["e"] - w["s"]
            for s, e in silences:
                ov = min(w["e"], e) - max(w["s"], s)
                if d > 0.15 and ov > 0.5 * d and w["e"] > e + 0.05:
                    log.append(f"auto-retime {w['s']:7.2f} {w['w']!r}: over silence {s:.2f}-{e:.2f} "
                               f"-> starts {e + 0.02:.2f}")
                    w["s"] = round(e + 0.02, 3)
                    break
    return words


# ---------------------------------------------------------------- EDL
def build_edl(cfg, words, silences, dur):
    cta = cfg["cta_start"]
    q_ends = [w["e"] for w in words if w["w"].rstrip().endswith("?")]
    cuts = []
    for s, e in silences:
        if e > cta - 0.05 or e - s < cfg["min_cut"]:        # NEVER cut inside the CTA
            continue
        after_q = any(abs(s - qe) < 0.35 for qe in q_ends)
        keep = cfg["keep_after_question"] if after_q else cfg["keep_pause"]
        a, b = s + keep * 0.45, e - keep * 0.55
        if b - a > 0.06:
            cuts.append((a, b, "pause"))
    for c in cfg["extra_cuts"]:
        if c[1] > cta:
            raise SystemExit(f"extra_cut {c} is inside the CTA - refused")
        cuts.append((c[0], c[1], c[2] if len(c) > 2 else "extra"))
    cuts.sort()
    keep_iv, t = [], 0.0
    for a, b, _ in cuts:
        keep_iv.append([t, a])
        t = b
    keep_iv.append([t, dur])
    splits = []
    for p in cfg["punch_in"]:
        splits += [p["from"]] + ([p["to"]] if p.get("to") else [])
    segs = []
    for s, e in keep_iv:
        pts = [s] + sorted(x for x in splits if s < x < e) + [e]
        segs += [[pts[i], pts[i + 1]] for i in range(len(pts) - 1)]
    out, alt = [], 0
    for s, e in segs:
        z, note = None, ""
        for p in cfg["punch_in"]:
            if p["from"] - 1e-6 <= s and (p.get("to") is None or s < p["to"] - 1e-6):
                z, note = p["zoom"], "PUNCH-IN " + p.get("name", "")
        if z is None:
            z = cfg["alt_zoom"][alt % len(cfg["alt_zoom"])]
            alt += 1
        end = dur if abs(e - dur) < 1e-6 else fr(e)
        out.append({"start": fr(s), "end": end, "zoom": z, "t": note.strip()})
    out = [x for x in out if x["end"] - x["start"] > 1e-6]
    return {"source": P(cfg, cfg["source"]), "anchor": cfg["anchor"], "duration": dur,
            "cuts": [[round(a, 3), round(b, 3), n] for a, b, n in cuts], "segments": out}


def kept_total(edl):
    return sum(s["end"] - s["start"] for s in edl["segments"])


def map_t(edl, t):
    """source time -> edited (1.0x) time; a time inside a removed gap maps to the next kept frame."""
    off = 0.0
    for s in edl["segments"]:
        if t < s["start"]:
            return round(off, 3)
        if t < s["end"]:
            return round(off + t - s["start"], 3)
        off += s["end"] - s["start"]
    return round(off, 3)


def final_words(edl, words):
    out, off = [], 0.0
    for sg in edl["segments"]:
        s, e = sg["start"], sg["end"]
        for w in words:
            mid = (w["s"] + w["e"]) / 2
            if s <= mid < e:
                out.append({"w": w["w"], "s": max(w["s"], s) - s + off, "e": min(w["e"], e) - s + off,
                            "src": w["s"]})
        off += e - s
    for i in range(1, len(out)):       # zero-length Whisper words still get >= 0.07 s highlighted
        if out[i]["s"] < out[i - 1]["s"] + 0.07:
            out[i]["s"] = out[i - 1]["s"] + 0.07
        out[i]["e"] = max(out[i]["e"], out[i]["s"] + 0.07)
    return out


def load_json(cfg, name):
    return json.load(open(WORK(cfg, name), encoding="utf-8"))
