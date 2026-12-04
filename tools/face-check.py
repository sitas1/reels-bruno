"""Face rule check. Exit code 1 if any card or caption touches the face.

  python3 tools/face-check.py reel.json --calibrate   on the RAW file, before prep: measures where the face
                                                      is and suggests "anchor" (chin line) for reel.json
  python3 tools/face-check.py reel.json [video]       on the preview (default <work>/preview.mp4, 540x960)
                                                      or on the final; checks every 0.5 s of the video

Face box = OpenCV Haar frontal face, extended down 5% of the frame height to include chin and beard
(the Haar box ends around the lower lip). Cards: the opaque area of each card PNG active at that time.
Captions: subs.ass rendered alone on black (tiny, 2 fps), real pixel extent.
Writes <work>/face-check.png: sample frames with face box (green), cards (yellow), captions (blue).
"""
import json
import os
import subprocess
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reel_lib import H, W, WORK, P, load_cfg

cfg = load_cfg(sys.argv[1])
CASC = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
CHIN_EXT = 0.05


def faces(frame, scale):
    g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    fs = CASC.detectMultiScale(g, 1.1, 6, minSize=(int(g.shape[1] * 0.15),) * 2)
    if not len(fs):
        return None
    x, y, w, h = max(fs, key=lambda r: r[2] * r[3])
    return [int(x * scale), int(y * scale), int((x + w) * scale), int((y + h) * scale + CHIN_EXT * H)]


def calibrate():
    cap = cv2.VideoCapture(P(cfg, cfg["source"]))
    fps, n = cap.get(cv2.CAP_PROP_FPS), int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    scale = W / cap.get(3)
    boxes = []
    for f in range(0, n, int(fps / 2)):
        cap.set(cv2.CAP_PROP_POS_FRAMES, f)
        ok, fr = cap.read()
        if ok and (b := faces(fr, scale)):
            boxes.append(b)
    b = np.array(boxes)
    chin, top = int(np.percentile(b[:, 3], 98)), int(b[:, 1].min())   # p98: ignore 1-2 detector outliers
    chin_max = int(b[:, 3].max())
    hair = int(top - 0.06 * H)
    print(f"face found in {len(b)} samples | x {b[:, 0].min()}-{b[:, 2].max()} | face top {top} (hair ~{hair}) | "
          f"chin p98 {chin}, max {chin_max} (1080x1920 coords, chin = Haar box + 5% margin)")
    print(f'suggested reel.json: "anchor": [{int(np.median((b[:, 0] + b[:, 2]) / 2))}, {chin - 10}]')
    cap_top = H - 440 - 90
    print(f"caption band starts ~{cap_top}px -> gap to chin {cap_top - chin}px "
          f"{'OK' if cap_top > chin + 15 else 'TOO TIGHT: raise MarginV in caption-style'} "
          "(estimate; the per-frame check on the preview is the one that counts)")
    print(f"top cards must end above ~{hair - 15}px at zoom 1.0 (punch-in pushes the hair higher)")


def check(video):
    tl = json.load(open(WORK(cfg, "timeline.json")))
    speed, end1x = tl["speed"], tl["end"]
    bb = {}
    for it in tl["items"]:
        a = cv2.imread(WORK(cfg, f"cards/{it['id']}.png"), cv2.IMREAD_UNCHANGED)[:, :, 3]
        ys, xs = np.where(a > 8)
        bb[it["id"]] = (xs.min(), ys.min(), xs.max(), ys.max())
    so = WORK(cfg, "subs_only.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"color=c=black:s={W}x{H}:r=2:d={end1x:.3f}", "-vf",
                    f"subtitles=subs.ass:fontsdir={os.path.expanduser('~/.fonts')}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", so], cwd=WORK(cfg), check=True)
    cs, cap = cv2.VideoCapture(so), cv2.VideoCapture(video)
    scale = W / cap.get(3)
    dur = cap.get(cv2.CAP_PROP_FRAME_COUNT) / cap.get(cv2.CAP_PROP_FPS)
    bad, n, nf, gap_card, gap_cap, thumbs = [], 0, 0, 1e9, 1e9, []
    t = 0.1
    while t < dur:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, f = cap.read()
        if not ok:
            break
        t1 = t * speed                                   # timeline/caption time (edited 1.0x)
        face = faces(f, scale)
        if face is None:
            nf += 1
            t += 0.5
            continue
        n += 1
        act = [it for it in tl["items"] if it["in"] <= t1 < it["out"]]
        for it in act:
            x0, y0, x1, y1 = bb[it["id"]]
            if not (x1 < face[0] or x0 > face[2] or y1 < face[1] or y0 > face[3]):
                bad.append(f"{t:6.2f}s card {it['id']} {bb[it['id']]} touches face {face}")
            if y1 < face[1]:
                gap_card = min(gap_card, face[1] - y1)
        caprow = None
        if t1 < end1x:
            cs.set(cv2.CAP_PROP_POS_MSEC, t1 * 1000)
            ok2, sf = cs.read()
            if ok2:
                rows = np.where(sf.max(axis=(1, 2)) > 40)[0]
                if len(rows):
                    caprow = (rows.min(), rows.max())
                    gap_cap = min(gap_cap, rows.min() - face[3])
                    if rows.min() < face[3]:
                        bad.append(f"{t:6.2f}s caption top {rows.min()} above chin line {face[3]}")
        if len(thumbs) < 24 and (act or int(t * 2) % 16 == 0):
            th = cv2.resize(f, (W, H))
            cv2.rectangle(th, tuple(face[:2]), tuple(face[2:]), (0, 255, 0), 6)
            for it in act:
                cv2.rectangle(th, tuple(map(int, bb[it["id"]][:2])), tuple(map(int, bb[it["id"]][2:])), (0, 215, 255), 6)
            if caprow:
                cv2.rectangle(th, (40, int(caprow[0])), (W - 40, int(caprow[1])), (255, 120, 0), 6)
            cv2.putText(th, f"{t:.1f}s", (30, 1880), cv2.FONT_HERSHEY_SIMPLEX, 3, (255, 255, 255), 6)
            thumbs.append(cv2.resize(th, (180, 320)))
        t += 0.5
    if thumbs:
        while len(thumbs) % 8:
            thumbs.append(np.zeros_like(thumbs[0]))
        rows = [cv2.hconcat(thumbs[i:i + 8]) for i in range(0, len(thumbs), 8)]
        cv2.imwrite(WORK(cfg, "face-check.png"), cv2.vconcat(rows))
    print(f"frames checked {n} (no face detected {nf}) | violations {len(bad)}")
    for b in bad[:15]:
        print("  FAIL", b)
    print(f"smallest gap card-bottom -> face-top {gap_card if gap_card < 1e9 else '-'} px | "
          f"chin -> caption-top {gap_cap if gap_cap < 1e9 else '-'} px")
    print(f"sheet: {WORK(cfg, 'face-check.png')}")
    if nf > 0.2 * max(n + nf, 1):
        print("WARN: face not detected in >20% of samples - inspect the sheet by eye")
    print(f"\nFACE: {'OK' if not bad else 'FAIL'}")
    sys.exit(1 if bad else 0)


if "--calibrate" in sys.argv:
    calibrate()
else:
    args = [a for a in sys.argv[2:] if not a.startswith("--")]
    check(args[0] if args else WORK(cfg, "preview.mp4"))
