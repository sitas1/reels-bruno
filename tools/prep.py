"""Prepare everything a render needs, from reel.json. No video is decoded or written here.

Usage: python3 tools/prep.py reel.json

Writes into <work>/:
  words_fixed.json  transcript with brief corrections + WORD-TIMESTAMP FIX (see reel_lib.py)
  edl.json          cuts on the 1/30 s frame grid (FRAME-GRID FIX), zoom per segment
  words_final.json  every caption word on the edited 1.0x timeline
  subs.ass          word-by-word captions (style: templates/caption-style.md)
  cards/*.png       one transparent 1080x1920 PNG per card state, from templates/cards.html
  timeline.json     when each card state is on screen (edited 1.0x time) + end/freeze/speed
  prep.log          what was corrected / re-timed / cut
"""
import concurrent.futures as cf
import hashlib
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reel_lib import (W, H, WORK, P, build_edl, detect_silences, final_words, fixed_words, kept_total,
                      load_cfg, map_t, repo_root, source_duration)

# ---------------------------------------------------------------- caption style (caption-style.md)
CAP_FONT, CAP_SIZE, CAP_MARGIN_V = "Bebas Neue", 80, 440
GOLD, WHITE = "&H0000B8F5&", "&H00FFFFFF&"        # ASS colours are BGR: #F5B800 -> 00B8F5
MAX_WORDS, MAX_GAP = 3, 0.6


def ts(x):
    x = max(x, 0)
    h, r = divmod(x, 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def write_subs(path, words, end_limit):
    lines, cur = [], []
    for w in words:
        if cur and (len(cur) >= MAX_WORDS or w["s"] - cur[-1]["e"] > MAX_GAP or cur[-1]["w"][-1] in ".?!,"):
            lines.append(cur)
            cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    ev = []
    for li, l in enumerate(lines):
        nxt = lines[li + 1][0]["s"] if li + 1 < len(lines) else None
        for i, a in enumerate(l):
            txt = " ".join((r"{\c" + GOLD + r"\fscx110\fscy110}" if j == i else r"{\c" + WHITE + r"\fscx100\fscy100}")
                           + x["w"].upper().rstrip(".,") for j, x in enumerate(l))
            st = a["s"]
            en = l[i + 1]["s"] if i + 1 < len(l) else a["e"] + 0.3
            if i + 1 == len(l) and nxt is not None:
                en = min(en, nxt - 0.02)
            en = max(en, st + 0.08)
            ev.append([st, en, txt])
    for e in ev:                                  # no caption over the end freeze
        e[1] = min(e[1], end_limit - 0.01)
    ev.sort()
    for a, b in zip(ev, ev[1:]):                 # never two caption lines at once
        if a[1] > b[0]:
            a[1] = b[0]
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{CAP_FONT},{CAP_SIZE},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,2,0,1,6,3,2,80,80,{CAP_MARGIN_V},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write(hdr + "\n".join(f"Dialogue: 0,{ts(s)},{ts(e)},Cap,,0,0,0,,{t}" for s, e, t in ev if e > s) + "\n")
    return len(ev)


# ---------------------------------------------------------------- cards
def load_templates():
    src = open(os.path.join(repo_root(), "templates", "cards.html"), encoding="utf-8").read()
    css = re.search(r'<style id="card-css">(.*?)</style>', src, re.S).group(1)
    tpl = dict(re.findall(r'<template id="tpl-([\w-]+)">(.*?)</template>', src, re.S))
    return css, tpl


def fill(t, **kv):
    return re.sub(r"{{(\w+)}}", lambda m: str(kv.get(m.group(1), "")), t)


def card_states(cfg, tpl, END, FRZ):
    """Turns cfg['cards'] into [(id, html, in, out, fin, fout)] in SOURCE time (end items: edited time)."""
    S = []

    def seq(base, states, times, end, fin=True, fout=True):
        for i, html in enumerate(states):
            a = times[i]
            b = times[i + 1] if i + 1 < len(states) else end
            S.append((f"{base}_{i}", html, a, b,
                      0.18 if (i == 0 and fin) else 0.0,
                      0.18 if (i == len(states) - 1 and fout) else 0.0, False))

    badge = lambda t: fill(tpl["badge"], TEXT=t) if t else ""
    for n, c in enumerate(cfg["cards"]):
        base = c.get("id", f"c{n:02d}_{c['type']}")
        fin, fout = c.get("fade_in", True), c.get("fade_out", True)
        if c["type"] == "pill":
            seq(base, [fill(tpl["pill"], TEXT=c["text"])], [c["in"]], c["out"], fin, fout)
        elif c["type"] == "checklist":
            def ck(k, done=False):
                items = "".join(fill(tpl["check-item"], TEXT=t, CLASS="on" if i < k else "", MARK="✓" if i < k else "")
                                for i, t in enumerate(c["items"]))
                return fill(tpl["checklist"], TITLE=c["title"], ITEMS=items,
                            BADGE=badge(c.get("done_badge")) if done else "")
            states = [ck(k) for k in range(len(c["ticks"]) + 1)]
            times = [c["in"]] + list(c["ticks"])
            if c.get("done_at"):
                states.append(ck(len(c["ticks"]), True))
                times.append(c["done_at"])
            seq(base, states, times, c["out"], fin, fout)
        elif c["type"] == "toggle":
            ks = [0, 0.2, 0.45, 0.7, 0.9, 1.0]           # knob positions, one per frame (33 ms)
            def tg(p):
                st = "<span class='off'>DESLIGADO</span>" if p < 0.5 else "<span class='on'>LIGADO</span>"
                return fill(tpl["toggle"], LABEL=c.get("label", "AGENTE PESSOAL"),
                            TITLE=c.get("title", "PILOTO AUTOMÁTICO"), STATE=st,
                            SW_BG="#3a3a3f" if p < 0.5 else "#f5b800", KNOB_X=f"{8 + p * 74:.0f}")
            seq(base, [tg(p) for p in ks], [c["in"]] + [c["switch_at"] + i / 30 for i in range(1, len(ks))],
                c["out"], fin, fout)
        elif c["type"] == "sector":
            chips = c.get("chips", [])                   # [[text, at], ...]
            events = sorted({c["in"]} | {max(a, c["in"]) for _, a in chips} |
                            ({c["badge"][1]} if c.get("badge") else set()))
            states = []
            for t in events:
                done = bool(c.get("badge")) and t >= c["badge"][1]
                ch = "".join(fill(tpl["chip"], TEXT=x, CLASS="ok" if done else "") for x, a in chips if a <= t)
                states.append(fill(tpl["sector"], LABEL=c.get("label", "SETOR"), TITLE=c["title"], CHIPS=ch,
                                   BADGE=badge(c["badge"][0]) if done else ""))
            seq(base, states, events, c["out"], fin, fout)
        elif c["type"] == "cta_cue":
            S.append((base, fill(tpl["cta-cue"], CTA=c["cta"]), c["in"], None, 0.18, 0.0, "cta"))
        elif c["type"] == "endscreen":
            S.append((base, fill(tpl["endscreen"], CTA=c["cta"], HANDLE=c.get("handle", "@bruno.sitas"),
                                 KICKER=c.get("kicker", "")), None, None, 0.25, 0.0, "end"))
        else:
            raise SystemExit(f"unknown card type {c['type']}")
    return S


def find_chrome():
    c = ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"]
    c += sorted(glob.glob("/opt/pw-browsers/chromium-*/chrome-linux*/chrome"))
    for p in c:
        if os.path.exists(p):
            return p
    raise SystemExit("Chrome/Chromium not found - run tools/setup.sh")


def render_pngs(cfg, css, jobs):
    out_dir = WORK(cfg, "cards")
    os.makedirs(out_dir, exist_ok=True)
    chrome, tmp = find_chrome(), tempfile.mkdtemp(prefix="cards_")

    def one(job):
        cid, html = job
        page = f"<!doctype html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{html}</body></html>"
        h = hashlib.sha1(page.encode()).hexdigest()[:12]
        png, stamp = os.path.join(out_dir, cid + ".png"), os.path.join(out_dir, cid + ".hash")
        if os.path.exists(png) and os.path.exists(stamp) and open(stamp).read() == h:
            return cid, "cached"
        hp = os.path.join(tmp, cid + ".html")
        open(hp, "w", encoding="utf-8").write(page)
        subprocess.run([chrome, "--headless", "--disable-gpu", "--no-sandbox", "--hide-scrollbars",
                        "--force-device-scale-factor=1", "--default-background-color=00000000",
                        f"--window-size={W},{H}", f"--screenshot={png}", "--virtual-time-budget=1500",
                        f"file://{hp}?render"], capture_output=True)
        if not os.path.exists(png):
            return cid, "FAIL"
        open(stamp, "w").write(h)
        return cid, "ok"

    with cf.ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, jobs))
    bad = [c for c, r in res if r == "FAIL"]
    if bad:
        raise SystemExit(f"card render failed: {bad}")
    return res


# ---------------------------------------------------------------- main
def main():
    cfg = load_cfg(sys.argv[1])
    log = []
    src = P(cfg, cfg["source"])
    dur = source_duration(src)
    sil = detect_silences(cfg)
    words = fixed_words(cfg, sil, log)
    edl = build_edl(cfg, words, sil, dur)
    END = kept_total(edl)
    FRZ = cfg["freeze"] * cfg["speed"]           # freeze length on the 1.0x timeline
    fw = final_words(edl, words)

    json.dump(words, open(WORK(cfg, "words_fixed.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    json.dump(edl, open(WORK(cfg, "edl.json"), "w"), indent=1)
    json.dump(fw, open(WORK(cfg, "words_final.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    nev = write_subs(WORK(cfg, "subs.ass"), fw, END)

    css, tpl = load_templates()
    states = card_states(cfg, tpl, END, FRZ)
    tl = []
    for cid, html, a, b, fin, fout, kind in states:
        if kind == "cta":
            a_, b_ = map_t(edl, a), END + FRZ
        elif kind == "end":
            a_, b_ = END, END + FRZ
        else:
            a_, b_ = map_t(edl, a), map_t(edl, b)
        if b_ - a_ < 1 / 30 - 1e-6:
            b_ = a_ + 1 / 30                          # a state is at least one frame long
        tl.append({"id": cid, "in": round(a_, 3), "out": round(b_, 3), "fin": fin, "fout": fout,
                   "src_in": a, "text": re.sub(r"<[^>]+>", " ", html)})
    res = render_pngs(cfg, css, [(s[0], s[1]) for s in states])
    json.dump({"end": round(END, 4), "freeze_1x": round(FRZ, 4), "speed": cfg["speed"], "items": tl},
              open(WORK(cfg, "timeline.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    log += [f"cut  {a:7.2f}-{b:7.2f}  {n}" for a, b, n in edl["cuts"] if n != "pause"]
    open(WORK(cfg, "prep.log"), "w", encoding="utf-8").write("\n".join(log) + "\n")
    final_len = (END + FRZ) / cfg["speed"]
    print("\n".join(log))
    print(f"source {dur:.2f}s | {len(edl['segments'])} segments, kept {END:.2f}s (removed {dur - END:.2f}s) | "
          f"{len(fw)} caption words, {nev} events | {len(tl)} card states "
          f"({sum(1 for _, r in res if r == 'cached')} cached) | final at {cfg['speed']}x = {final_len:.2f}s")


if __name__ == "__main__":
    main()
