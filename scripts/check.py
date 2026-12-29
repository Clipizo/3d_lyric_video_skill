#!/usr/bin/env python3
"""Checks a finished film against its song file: is the sound where it belongs, and does every word light up on its frame?

    python check.py <film> <song.json> <Song.wav> [out folder]
    python check.py <film> <song.json> <Song.wav> <out folder> <first> <last>    a part, with the frames it was rendered with

Writes words.jpg (every word, two frames after its own) and flights.jpg (the camera on its way) into the out folder: look
at both. Needs numpy, pillow and ffmpeg."""

import json, os, shutil, subprocess, sys

import numpy as np

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import textizo3d_flight as T
from measure import ffmpeg, font, lag, sound

LONG = 640  # the longer side of the small picture everything is measured on


def pictures(film, w, h):
    p = subprocess.Popen([ffmpeg(), "-nostdin", "-v", "error", "-i", film, "-map", "0:v:0", "-vf", "scale=%d:%d:flags=area" % (w, h), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    out = []
    while True:
        b = p.stdout.read(w * h * 3)
        if len(b) < w * h * 3:
            break
        out.append(np.frombuffer(b, np.uint8).reshape(h, w, 3))
    p.wait()
    if not out:
        raise SystemExit("can't read any picture from " + film)
    return np.stack(out)


def sheet(cells, cols, path):
    from PIL import Image, ImageDraw

    ims = []
    for pic, label in cells:
        if pic is None:
            ims.append(None)
            continue
        im = Image.fromarray(pic).resize((480, round(480 * pic.shape[0] / pic.shape[1])), Image.LANCZOS)
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, 12 + 9 * len(label), 20), fill=(0, 0, 0))
        d.text((5, 2), label, fill=(120, 255, 180), font=font(15, True))
        ims.append(im)
    w, h = ims[0].size
    rows = (len(ims) + cols - 1) // cols
    big = Image.new("RGB", (cols * (w + 4), rows * (h + 4)), (70, 70, 70))
    for i, im in enumerate(ims):
        if im:
            big.paste(im, (i % cols * (w + 4), i // cols * (h + 4)))
    big.save(path, quality=88)


def main(film, spec_path, song, out="check", first=None, last=None):
    spec = json.load(open(spec_path, encoding="utf-8-sig"))
    F = T.Flight(spec)
    fps, start = float(spec["fps"]), int(spec["start"])
    W, H = spec.get("size") or [1920, 1080]
    w, h = (LONG, round(LONG * H / W / 2) * 2) if W >= H else (round(LONG * W / H / 2) * 2, LONG)
    os.makedirs(out, exist_ok=True)
    v = pictures(film, w, h)
    skip = int(first) - start if first else 0  # the film's first picture is this frame of the plan
    want = int(last) - int(first) + 1 if first else F.frames
    here = range(skip, skip + len(v))
    bad = 0
    print("%d pictures, the plan has %d" % (len(v), want))
    if abs(len(v) - want) > 1:
        bad += 1
        print("  LOOK: the film is not as long as the plan")
    # the sound
    heard = len(v) > 1.2 * fps
    if heard:
        a = sound(film, 22050)
        s = sound(song, 22050)[int((start + skip) / fps * 22050) :][: len(a) + 22050]
        off = -lag(s, a) / 22050 * 1000
        print("the film's sound is %d ms off the song" % round(off))
        if abs(off) > 20:
            bad += 1
            print("  LOOK: the song lies in the wrong place under the film")
    else:
        print("the sound of such a short part can't be compared")
    # the light of every word: when does its place in the picture jump up in brightness? A neighbour's light comes slower.
    # The steepest jump lies on the word's frame or on the one before it.
    g = v.max(3).astype(np.float32)
    def lit(part, q):
        """with a "world" a word doesn't get brighter, it takes its own colour: how far it is on its way there"""
        wait = np.array(F.world.wait)
        way = np.array(F.world.paint(q.look) if q.big else F.world.face) - wait
        return (part / 255 - wait) @ way / max(1e-6, way @ way) * 255

    seen, late, hard = 0, [], 0
    words = sorted((q for q in F.words if q.at in here and not (q.text != q.name and q.name[-2:-1] == " " and q.name[-1:].isdigit())), key=lambda q: q.at)
    for q in words:
        ps = [F.project(F.cam(q.at), p) for p in q.corners()]
        if any(p is None for p in ps) or min(p[2] for p in ps) < 0.2:
            continue
        x = np.clip([p[0] * w for p in ps], 0, w - 1).astype(int)
        y = np.clip([p[1] * h for p in ps], 0, h - 1).astype(int)
        spot = (slice(y.min(), y.max() + 1), slice(x.min(), x.max() + 1))
        box = lambda f: lit(v[f - skip][spot], q) if F.world else g[f - skip][spot]
        lo, hi = max(here[0], q.at - 6), min(here[-1] + 1, q.at + 7)
        if hi - lo < 9 or box(lo).size < 12:
            continue
        m = np.array([np.percentile(box(f), 92) for f in range(lo, hi)])
        if m.max() - m[0] < 12:  # something bright stands there already
            hard += 1
            continue
        off = lo + 1 + int(np.argmax(np.diff(m))) - q.at
        seen += 1
        if off not in (-1, 0):
            late.append("%s %d (%+d)" % (q.name, q.at + start, off if off > 0 else off + 1))
    print("words that light up on their frame: %d of %d%s" % (seen - len(late), seen, " (%d more stand in front of something bright and can't be measured)" % hard if hard else ""))
    if late:
        print("  look at these on the sheet, it can be a neighbour's light: " + ", ".join(late))
    # stretches of black
    dark = (np.percentile(g.reshape(len(g), -1), 99.5, axis=1) < 22)[: max(0, int(F.leaves) - skip) if F.leaves else None]
    sung = min((q.at for q in words), default=here[-1])
    run = 0
    for f, d in enumerate(np.r_[dark, False]):
        if d:
            run += 1
        else:
            if run > 0.7 * fps and f + skip > sung:
                bad += 1
                print("  LOOK: the picture is black from song frame %d to %d" % (f - run + skip + start, f + skip + start))
            run = 0
    pic = lambda f: v[min(len(v) - 1, max(0, int(f) - skip))]
    done = []
    if words:
        done.append(os.path.abspath(os.path.join(out, "words.jpg")))
        sheet([(pic(q.at + 2), "%s %d" % (q.text, q.at + start)) for q in words], 6 if W >= H else 9, done[-1])
    cells = []
    for p, n in zip(F.stops, F.stops[1:]):
        a, b = p["words"][-1][1], n["words"][0][1]
        go = min(max(a + 4, b - round(0.7 * fps)), b)
        way = sorted({round(go + (b - go) * i / 5) for i in range(6)} & set(here))  # fewer pictures when two lines follow fast
        cells += [(pic(f), "%d" % (f + start)) for f in way] + [(None, "")] * (6 - len(way) if way else 0)
    if cells:
        done.append(os.path.abspath(os.path.join(out, "flights.jpg")))
        sheet(cells, 6 if W >= H else 12, done[-1])
    print("look at: " + " and ".join(done))
    print("%d things to look at" % bad if bad else "sound and length are right" if heard else "the length is right")


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) not in (4, 5, 7):
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
