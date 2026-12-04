"""Caption + card text lint - run BEFORE rendering (and again by preflight.sh). Exit code 1 if any FAIL.

Usage: python3 tools/lint-captions.py reel.json

Checks the burned-in captions (<work>/subs.ass) and the card texts against the transcript:
  * every kept transcript word appears in the captions, in order, each one highlighted once
  * the brief's corrections are applied (e.g. CLAUDE, COMERCIAL, AGÊNCIA DE MARKETING)
  * forbidden words never appear - "CLOUD" always (Whisper mishears "Claude" in Bruno's speech)
  * no invented numbers: every digit in a caption or card must have been spoken
  * CTA intact: every CTA word present, in order, nothing dropped
  * caps, Bebas Neue 80, no overlapping caption lines, no caption over the end freeze
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reel_lib import WORK, load_cfg, raw_words

cfg = load_cfg(sys.argv[1])
fails = []


def check(ok, msg):
    print(("PASS " if ok else "FAIL ") + msg)
    if not ok:
        fails.append(msg)


norm = lambda s: re.sub(r"[^\wÀ-ÿ?-]", "", s.upper())
ass_text = open(WORK(cfg, "subs.ass"), encoding="utf-8-sig").read()
ev = [l for l in ass_text.splitlines() if l.startswith("Dialogue")]
sec = lambda t: (lambda h, m, s: int(h) * 3600 + int(m) * 60 + float(s))(*t.split(":"))
txt = [re.sub(r"\{[^}]*\}", "", l.split(",", 9)[9]).strip() for l in ev]
active = [norm(re.search(r"\\c&H0000B8F5&[^}]*\}([^{]*)", l.split(",", 9)[9]).group(1)) for l in ev]
fw = json.load(open(WORK(cfg, "words_final.json"), encoding="utf-8"))
fixed = json.load(open(WORK(cfg, "words_fixed.json"), encoding="utf-8"))
edl = json.load(open(WORK(cfg, "edl.json")))
tl = json.load(open(WORK(cfg, "timeline.json"), encoding="utf-8"))
all_caps = " ".join(txt)

# 1. words: captions highlight exactly the kept words, in order
check([norm(w["w"]) for w in fw] == active,
      f"{len(active)} highlighted words = {len(fw)} kept transcript words, same order")
kept = lambda t: any(s["start"] <= t < s["end"] for s in edl["segments"])
dropped = [w for w in fixed if not kept((w["s"] + w["e"]) / 2)]
declared = [w for w in dropped if any(c[0] - 0.05 <= w["s"] and w["e"] <= c[1] + 0.05 for c in cfg["extra_cuts"])]
check(len(dropped) == len(declared),
      f"words missing from captions only from declared extra_cuts: {[w['w'] for w in declared]}"
      + (f"; UNDECLARED: {[(round(w['s'], 2), w['w']) for w in dropped if w not in declared]}" if len(dropped) != len(declared) else ""))

# 2. corrections + forbidden words
for fx in cfg["word_fixes"]:
    check(any(norm(w["w"]) == norm(fx["to"]) and abs(w["src"] - fx["t"]) < 0.06 for w in fw)
          or not kept(fx["t"]), f"correction {fx['from']!r} -> {fx['to'].upper()!r} at {fx['t']} s")
cards_text = " ".join(it["text"] for it in tl["items"]).upper()
for bad in sorted(set(["CLOUD"] + [b.upper() for b in cfg["forbidden_caption_words"]])):
    hit = re.search(rf"\b{re.escape(bad)}\b", all_caps) or re.search(rf"\b{re.escape(bad)}\b", cards_text)
    check(not hit, f"forbidden word {bad!r} absent from captions and cards")
for phrase in cfg.get("required_caption_phrases", []):
    check(norm(phrase).replace("-", "") in "".join(norm(w["w"]) for w in fw).replace("-", ""),
          f"required phrase {phrase!r} present")

# 3. numbers: nothing invented
spoken_nums = {re.sub(r"\D", "", w["w"]) for w in raw_words(cfg) if re.search(r"\d", w["w"])}
cap_nums = {re.sub(r"\D", "", t) for t in all_caps.split() if re.search(r"\d", t)}
check(cap_nums <= spoken_nums, f"numbers in captions were spoken: {sorted(cap_nums) or 'none'}")
card_nums = set(re.findall(r"\d[\d.,%]*", cards_text))
if cfg["allow_number_cards"]:
    check({re.sub(r"\D", "", n) for n in card_nums} <= spoken_nums, f"numbers in cards were spoken: {sorted(card_nums)}")
else:
    check(not card_nums, f"no numbers on cards (allow_number_cards=false): {sorted(card_nums) or 'none'}")

# 4. CTA intact
cta_src = [w for w in fixed if w["s"] >= cfg["cta_start"]]
cta_cap = [w for w in fw if w["src"] >= cfg["cta_start"] - 1e-6]
check([norm(w["w"]) for w in cta_src] == [norm(w["w"]) for w in cta_cap],
      f"CTA: all {len(cta_src)} words captioned in order: " + " ".join(w["w"].upper() for w in cta_src))

# 5. form
check(all(t == t.upper() for t in txt), "captions in caps")
overl, prev = 0, 0.0
for l in ev:
    p = l.split(",", 4)
    overl += sec(p[1]) < prev - 1e-3
    prev = sec(p[2])
check(overl == 0, f"{len(ev)} caption events, no two lines on screen at once")
check(max(sec(l.split(",")[2]) for l in ev) <= tl["end"] + 1e-3, "no caption over the end freeze")
check("Style: Cap,Bebas Neue,80," in ass_text, "caption style Bebas Neue 80 (caption-style.md)")
long = [t for t in txt if len(t) > 26]
check(not long, f"every caption line fits the width (<=26 chars) {long[:3]}")
print(f"\nLINT: {'OK' if not fails else str(len(fails)) + ' FAIL'}")
sys.exit(1 if fails else 0)
