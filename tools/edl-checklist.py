"""EDL checklist - run BEFORE rendering (takes ~1 s). Exit code 1 if any FAIL.

Usage: python3 tools/edl-checklist.py reel.json
Needs prep.py output (<work>/edl.json, words_fixed.json, silences.json).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reel_lib import FPS, WORK, load_cfg

cfg = load_cfg(sys.argv[1])
edl = json.load(open(WORK(cfg, "edl.json")))
words = json.load(open(WORK(cfg, "words_fixed.json"), encoding="utf-8"))
sil = [tuple(x) for x in json.load(open(WORK(cfg, "silences.json")))["silences"]]
segs, dur, cta = edl["segments"], edl["duration"], cfg["cta_start"]
fails, warns = [], []


def check(ok, msg, warn=False):
    tag = "PASS" if ok else ("WARN" if warn else "FAIL")
    print(f"{tag} {msg}")
    if not ok:
        (warns if warn else fails).append(msg)


on_grid = lambda x: abs(x * FPS - round(x * FPS)) < 5e-3
check(all(on_grid(s["start"]) and (on_grid(s["end"]) or abs(s["end"] - dur) < 1e-6) for s in segs),
      "every cut on the 1/30 s frame grid (no caption/card drift)")
check(all(s["end"] - s["start"] > 0 for s in segs) and all(a["end"] <= b["start"] + 1e-6 for a, b in zip(segs, segs[1:])),
      f"{len(segs)} segments ordered, no overlap, no empty segment")
short = [s for s in segs if s["end"] - s["start"] < 0.25]
check(not short, f"no segment shorter than 0.25 s {[(s['start'], s['end']) for s in short]}", warn=True)
check(segs[0]["start"] <= max(0.0, words[0]["s"] - 0.05), f"first word kept (video starts at {segs[0]['start']})")
check(abs(segs[-1]["end"] - dur) < 1e-6, f"video runs to the end of the source ({dur:.3f} s)")

# every removed gap must be a measured silence or a declared extra cut (stutter)
gaps = [(a["end"], b["start"]) for a, b in zip(segs, segs[1:]) if b["start"] - a["end"] > 1e-6]
extra = [(c[0], c[1], c[2] if len(c) > 2 else "extra") for c in cfg["extra_cuts"]]
bad = []
for a, b in gaps:
    in_sil = any(s - 0.04 <= a and b <= e + 0.04 for s, e in sil)
    in_extra = any(x - 0.04 <= a and b <= y + 0.04 for x, y, _ in extra)
    if not (in_sil or in_extra):
        bad.append((a, b))
check(not bad, f"{len(gaps)} cuts, all inside measured silences or declared extra_cuts {bad}")
removed = dur - sum(s["end"] - s["start"] for s in segs)
check(removed < 0.25 * dur, f"removed {removed:.2f} s of {dur:.2f} s ({100 * removed / dur:.0f}%)", warn=True)

# no spoken word lost except inside declared extra cuts
def kept(t):
    return any(s["start"] <= t < s["end"] for s in segs)
lost = [w for w in words if not kept((w["s"] + w["e"]) / 2)]
undeclared = [w for w in lost if not any(x - 0.05 <= w["s"] and w["e"] <= y + 0.05 for x, y, _ in extra)]
check(not undeclared, "no spoken word removed outside declared extra_cuts "
      + str([(round(w['s'], 2), w['w']) for w in undeclared]))
for x, y, label in extra:
    print(f"     extra cut {x:.2f}-{y:.2f} '{label}' removes: {' '.join(w['w'] for w in lost if x - 0.05 <= w['s'] <= y)}")

# CTA: from cta_start to the end of the source, contiguous, never cut
cov = [(s["start"], s["end"]) for s in segs if s["end"] > cta]
contig = all(abs(cov[i][1] - cov[i + 1][0]) < 1e-6 for i in range(len(cov) - 1))
check(cov and cov[0][0] <= cta and abs(cov[-1][1] - dur) < 1e-6 and contig,
      f"CTA {cta:.2f}-{dur:.2f} s kept whole, no cut inside")
cta_words = [w for w in words if w["s"] >= cta]
check(cta_words and all(kept((w["s"] + w["e"]) / 2) for w in cta_words), f"all {len(cta_words)} CTA words kept")

# framing
for p in cfg["punch_in"]:
    hit = [s for s in segs if s["zoom"] == p["zoom"] and s["start"] >= p["from"] - 1 / FPS - 1e-6]
    check(bool(hit), f"punch-in {p.get('name', '')} x{p['zoom']} at {p['from']} s present")
normal = [s["zoom"] for s in segs if not s["t"]]
check(all(a != b for a, b in zip(normal, normal[1:])), "zoom alternates between consecutive normal segments")
check(edl["anchor"][1] >= 1250, f"zoom anchor on the chin line (y={edl['anchor'][1]}) - captions stay below the face")
check(abs(cfg["speed"] - 1.15) < 1e-6, f"speed {cfg['speed']}x (padrão 1.15x)", warn=True)
check(abs(cfg["lufs"] + 14) < 0.01, f"loudness target {cfg['lufs']} LUFS")
print(f"\nEDL: {'OK' if not fails else str(len(fails)) + ' FAIL'}" + (f", {len(warns)} WARN" if warns else ""))
sys.exit(1 if fails else 0)
