#!/usr/bin/env python3
"""Measures a song, so that nobody has to hear it: the frame of every sung word (where its vowel starts), of every kick
and of every clap or snare.

    python measure.py song  <folder> [--fps 30] [--out work]      measure everything, write times.json and pictures
    python measure.py draft <times.json> --lines 1-11 --title "MY SONG" [--out song.json]
                                                                  the song file for textizo3d_flight.py, for these lyric lines
    python measure.py zoom  <times.json> <first> <last> [out.png] the voice close up, one line per frame

The folder holds the song, its drums alone, its voice alone and the lyrics (Song.wav, Drums.wav, Vocals.wav, lyrics.txt;
any format, the names only have to contain "drum", "vocal" or "voice", "lyric"). Or name them: --song --drums --voice
--lyrics. Lyrics: one line per sung line, [Verse] and [Chorus] allowed, every repeat written out.

Needs: numpy, pillow, onnxruntime, and ffmpeg (or the package imageio-ffmpeg). The first run downloads a small open
speech model (wav2vec2-base-960h, Apache 2.0, 95 MB) that lines the lyrics up with the voice on this computer."""

import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, unicodedata, urllib.error, urllib.request

try:
    import numpy as np
except ImportError:
    raise SystemExit("numpy is missing: python -m pip install numpy pillow onnxruntime imageio-ffmpeg")

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = "https://huggingface.co/Xenova/wav2vec2-base-960h/resolve/main/onnx/model_quantized.onnx"
MODEL_SHA = "cd5040c147381580ed73258143dd8e0c28e800a09e74ee42ee2b3e8cb4d760a3"
LETTERS = {c: i for i, c in enumerate("|ETAONIHSRDLUMWCFGYPBVK'XJQZ", 4)}
SOUND = (".wav", ".mp3", ".flac", ".m4a", ".ogg", ".aif", ".aiff", ".mp4")
SR = 16000


# ---------------------------------------------------------------------------------------------------------------- sound
def ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        raise SystemExit("ffmpeg is missing: install it, or python -m pip install imageio-ffmpeg")


def sound(path, sr):
    """a file as mono samples"""
    r = subprocess.run(
        [ffmpeg(), "-nostdin", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
        capture_output=True,
    )
    x = np.frombuffer(r.stdout, np.float32).astype(np.float64)
    if len(x) < sr:
        raise SystemExit("can't read %s: %s" % (path, r.stderr.decode(errors="replace").strip() or "too short"))
    return x


def lag(song, part):
    """by how many samples a separated track comes too early (+) against the song"""
    n = 1 << int(np.ceil(np.log2(len(song) + len(part))))
    c = np.fft.irfft(np.fft.rfft(song, n) * np.conj(np.fft.rfft(part, n)), n)
    m = min(len(song), 3 * 22050)
    c = np.r_[c[-m:], c[:m]]
    return int(np.argmax(c)) - m


def moved(x, n):
    return np.r_[np.zeros(n), x] if n >= 0 else x[-n:]


def bands(x, sr, hop, win, **ranges):
    """the level in dB of each band, one value every `hop` seconds, each window centred on its time"""
    n = int(win * sr)
    at = np.round(np.arange(0, len(x) / sr, hop) * sr).astype(int)  # (rounding the step itself would run ahead of the song)
    size = 1 << int(np.ceil(np.log2(n)))
    x = np.pad(x, (n // 2, n))
    view = np.lib.stride_tricks.sliding_window_view(x, n)
    w, f = np.hanning(n), np.fft.rfftfreq(size, 1 / sr)
    pick = {k: (f >= a) & (f < b) for k, (a, b) in ranges.items()}
    out = {k: [] for k in ranges}
    for i in range(0, len(at), 4000):
        p = np.abs(np.fft.rfft(view[at[i : i + 4000]] * w, size, axis=1)) ** 2
        for k, m in pick.items():
            out[k].append(p[:, m].sum(1))
    return {k: 10 * np.log10(np.concatenate(v) + 1e-7) for k, v in out.items()}


def peaks(y, least, gap):
    """places where y has a peak of at least `least`, the higher one when two are closer than `gap`"""
    p = np.where((y[1:-1] >= y[:-2]) & (y[1:-1] > y[2:]) & (y[1:-1] >= least))[0] + 1
    keep = []
    for i in p[np.argsort(-y[p])]:
        if all(abs(i - k) >= gap for k in keep):
            keep.append(i)
    return sorted(int(k) for k in keep)


# ---------------------------------------------------------------------------------------------------------------- drums
def tempo(at, weight):
    """the steady beat the hits sit on: (beats a minute, the time of one beat, how well it fits from 0 to 1)"""
    bpm = np.arange(70, 180, 0.02)
    best = None
    for div, bonus in ((1, 1.0), (2, 0.92)):  # beats, or beats with the off-beats
        step = 60 / bpm / div
        z = np.zeros(len(bpm), complex)
        for t, w in zip(at, weight):
            z += w * np.exp(2j * np.pi * t / step)
        fit = np.abs(z) / weight.sum()
        i = int(np.argmax(fit * (1 - 0.0008 * abs(bpm - 115))))
        if best is None or fit[i] * bonus > best[0]:
            best = (fit[i] * bonus, bpm[i], np.angle(z[i]) / (2 * np.pi) * step[i], fit[i])
    return float(best[1]), float(best[2]), float(best[3])


def drums(x, sr):
    """every hit of the drum track: its start in seconds, how loud its low end, its crack and its ring are (dB under the
    loudest ones), and what it is"""
    hop = 0.001
    q = bands(x, sr, hop, 0.012, wide=(300, 9000), crack=(2000, 9000), mid=(700, 3000))
    s = bands(x, sr, hop, 0.040, low=(30, 120), body=(200, 1000))
    top = {k: np.percentile(v, 99.3) for k, v in {**q, **s}.items()}
    up = lambda v, k, d: np.r_[np.zeros(d), v[2 * d :] - v[: -2 * d], np.zeros(d)]
    wide, low = np.maximum(q["wide"], top["wide"] - 34), np.maximum(s["low"], top["low"] - 24)
    found = sorted(peaks(up(wide, "wide", 8), 9, 80) + peaks(up(low, "low", 14), 8, 80))
    hits = []
    for p in found:
        if hits and p - hits[-1]["p"] <= 75:
            continue
        a, b = max(0, p - 30), p + 60
        lo = float(s["low"][p : p + 130].max() - top["low"])
        crack, mid = (float(q[k][max(0, p - 10) : p + 60].max() - top[k]) for k in ("crack", "mid"))
        ring = float(s["body"][p + 80 : p + 200].mean() - top["body"]) if p + 200 < len(s["body"]) else -60.0
        rise = float(low[min(len(low) - 1, p + 45)] - low[max(0, p - 35)])
        line = q["wide"] if max(crack, mid) > -14 else s["low"]
        seg = line[a:b]
        start = a + int(np.argmax(seg > seg.max() - (14 if line is q["wide"] else 10)))
        hits.append(dict(p=p, t=start * hop, low=lo, crack=crack, mid=mid, ring=ring, rise=rise))
    for h in hits:
        h["kick"] = h["low"] > -9 and h["rise"] > 5
        h["clap"] = h["crack"] > -4.5 and h["mid"] > -4
    # kicks with a hard click are as loud up there as a snare: then the ring tells which ones are snares
    both = [h for h in hits if h["kick"] and h["clap"]]
    if len(both) > 0.6 * max(1, sum(h["kick"] for h in hits)) and len(both) >= 8:
        r = np.array([h["ring"] for h in both])
        lo, hi = np.percentile(r, 15), np.percentile(r, 85)
        if hi - lo > 5:
            cut = (lo + hi) / 2
            for h in both:
                h["clap"] = h["ring"] > cut
    return [h for h in hits if h["kick"] or h["clap"]]


# ---------------------------------------------------------------------------------------------------------------- words
ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "- - twenty thirty forty fifty sixty seventy eighty ninety".split()


def spelled(w):
    """a word the way the speech model writes it: capital letters A to Z and the apostrophe"""

    def number(m):
        n = int(m.group(0))
        if n < 20:
            return ONES[n]
        if n < 100:
            return TENS[n // 10] + (ONES[n % 10] if n % 10 else "")
        return "".join(ONES[int(c)] for c in m.group(0))

    w = unicodedata.normalize("NFD", re.sub(r"\d+", number, w.replace("’", "'"))).upper()
    return "".join(c for c in w if c in LETTERS and c != "|").strip("'")


def split(row):
    """the words of a line as they are written, without lonely dashes and notes"""
    return [w for w in re.findall(r"[^\s/]+", row) if re.search(r"\w", w)]


def shown(w):
    """a word as the film shows it: capitals, and no punctuation around it except ' ! ?"""
    w = w.replace("’", "'")
    edge = lambda c, keep: c not in keep and unicodedata.category(c)[0] in "PSZC"
    while w and edge(w[0], "'"):
        w = w[1:]
    while w and edge(w[-1], "'!?"):
        w = w[:-1]
    return w.upper()


def read_lyrics(path):
    """[{section, text, words: [as written], sounds: [as the speech model spells them]}] of every sung line. In another alphabet
    a line says behind a | how it sounds, word for word:  Свет в ночи | svet v nochi"""
    out, section = [], ""
    for n, row in enumerate(open(path, encoding="utf-8-sig").read().splitlines(), 1):
        m = re.fullmatch(r"\s*[\[(]([^\])]*)[\])]\s*:?\s*", row)
        if m and (row.strip()[0] == "[" or m.group(1).lower().split(" ")[0] in ("verse", "chorus", "bridge", "intro", "outro", "hook")):
            section = m.group(1).strip()
            continue
        row = re.sub(r"\[[^\]]*\]", " ", row)
        row, _, sound = row.partition("|")
        words, sounds = split(row), split(sound) or split(row)
        if len(words) != len(sounds):
            raise SystemExit("the lyrics, row %d: %d words before the | but %d behind it. Write how every word sounds, one for one." % (n, len(words), len(sounds)))
        if not all(spelled(w) for w in sounds):
            raise SystemExit("the lyrics, row %d: the speech model only knows the letters A to Z. Write behind every such line how it sounds, word for word:  Свет в ночи | svet v nochi" % n)
        if words:
            out.append(dict(section=section, text=" ".join(row.split()), words=words, sounds=[spelled(w) for w in sounds]))
    if not out:
        raise SystemExit("no words in " + path)
    return out


def fetch(url, part):
    """downloads into `part` and goes on where an earlier try stopped"""
    told = 0
    for turn in range(8):
        have = os.path.getsize(part) if os.path.exists(part) else 0
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"Range": "bytes=%d-" % have} if have else {}), timeout=40)
            if have and r.status != 206:
                have = 0
            total = have + int(r.headers.get("Content-Length") or 0)
            with open(part, "ab" if have else "wb") as f:
                while True:
                    data = r.read(1 << 16)
                    if not data:
                        break
                    f.write(data)
                    have += len(data)
                    if time.time() - told > 10:
                        told = time.time()
                        print("  %.0f of %.0f MB" % (have / 1e6, total / 1e6), flush=True)
            if have >= total:
                return
        except urllib.error.HTTPError as e:
            if e.code == 416:  # nothing left to fetch
                return
            print("  the server says:", e, flush=True)
        except OSError as e:
            print("  the connection broke off:", e, flush=True)
            if "CERTIFICATE" in str(e).upper() and shutil.which("curl"):  # Python on a Mac without its certificates
                if subprocess.run(["curl", "-L", "--retry", "5", "-C", "-", "-o", part, url]).returncode == 0:
                    return
        time.sleep(2 + turn)


def model(folder):
    path = os.path.join(folder, "wav2vec2-base-960h.onnx")
    part, told = path + ".part", False
    good = lambda p: os.path.exists(p) and hashlib.sha256(open(p, "rb").read()).hexdigest() == MODEL_SHA
    size = lambda: os.path.getsize(part) if os.path.exists(part) else -1
    while not good(path):
        have = size()
        if have >= 0 and time.time() - os.path.getmtime(part) < 60:  # two runs must not write into the same file
            time.sleep(8)
            if size() != have:
                if not told:
                    print("an earlier run is still downloading the speech model: waiting for it", flush=True)
                told = True
                continue
        os.makedirs(folder, exist_ok=True)
        print("downloading the speech model, once (95 MB), to", path)
        print("if this is stopped halfway, run the same command again: it goes on where it was", flush=True)
        fetch(MODEL, part)
        if not good(part):
            if size() >= 95_000_000:
                open(part, "wb").close()
            raise SystemExit("the speech model isn't complete yet. Run the same command again. The file: " + MODEL)
        os.replace(part, path)
    return path


def heard(voice, path):
    """for every 10 ms the logarithm of how likely each letter is (the model steps by 20 ms, so it listens twice)"""
    try:
        import onnxruntime as ort
    except ImportError:
        raise SystemExit("onnxruntime is missing: python -m pip install onnxruntime")
    o = ort.SessionOptions()
    o.intra_op_num_threads = min(6, os.cpu_count() or 4)
    net = ort.InferenceSession(path, o, providers=["CPUExecutionProvider"])
    name, both = net.get_inputs()[0].name, []
    chunk, pad = 20 * SR, 2 * SR
    for late in (0, 160):
        x, out = voice[late:], []
        for a in range(0, len(x), chunk):
            lo, hi = max(0, a - pad), min(len(x), a + chunk + pad)
            y = x[lo:hi]
            y = (y - y.mean()) / (y.std() + 1e-7)
            rows = min(chunk, len(x) - a) // 320
            if rows < 1 or len(y) < 800:
                break
            e = net.run(None, {name: y[None].astype(np.float32)})[0][0]
            out.append(e[(a - lo) // 320 : (a - lo) // 320 + rows])
        e = np.concatenate(out).astype(np.float64)
        m = e.max(1, keepdims=True)
        both.append(e - m - np.log(np.exp(e - m).sum(1, keepdims=True)))
    n = min(map(len, both))
    return np.stack([both[0][:n], both[1][:n]], 1).reshape(2 * n, -1)


def stretches(voice):
    """stretches of voice with silence around them, in steps of 10 ms"""
    v = bands(voice, SR, 0.01, 0.04, all=(90, 7900))["all"]
    on = v > np.percentile(v, 98) - 34
    out, a = [], None
    for i, q in enumerate(np.r_[on, False]):
        if q and a is None:
            a = i
        elif not q and a is not None:
            if out and a - out[-1][1] < 6:
                out[-1][1] = i
            else:
                out.append([a, i])
            a = None
    return [(a, b) for a, b in out if b - a >= 12]


def front(w):
    """how many letters stand before the first vowel; Y is a vowel too, but not at the start of a word"""
    skip = 2 if w[:2] == "QU" else 1 if w[0] == "Y" else 0
    v = re.search(r"[AEIOUY]", w[skip:])
    return skip + v.start() if v else 0


def lined_up(e, words, alone, ends):
    """the known words on the sound (CTC forced alignment): the row and the likelihood of every letter of every word.
    Three things are added to the usual method, because sung words fool the model: the consonants before a vowel stay
    together, a long pause inside a line costs something, and so does a stretch of voice that gets no letter at all.
    `ends`: the numbers of the words that end a line"""
    tokens, early, inside = [], [], []
    for i, w in enumerate(words):
        n = front(w)
        tokens += [LETTERS[c] for c in w] + [LETTERS["|"]]
        early += [j < n and w[0] != "H" for j in range(len(w))] + [False]
        inside += [False] * len(w) + [i not in ends]
    tokens, early, inside = np.array(tokens[:-1]), np.array(early[:-1]), np.array(inside[:-1])
    rows, count = len(e), len(tokens)
    if rows < 2 * count:
        raise SystemExit("the lyrics are longer than the song: is every repeat really sung, and is it the right file?")
    states = 2 * count + 1
    label = np.zeros(states, int)
    label[1::2] = tokens
    twice = np.zeros(states, bool)
    twice[3::2] = label[3::2] == label[1:-2:2]
    emit = e[:, label]
    emit[:, 2::2] -= np.where(early, 0.08, 0)  # every row between a word's first consonant and its vowel
    emit[:, 1::2] -= np.where(inside, 0.015, 0)  # every row of a pause inside a line
    emit[:, 2::2] -= np.where(inside, 0.015, 0)
    low, pos = -1e18, np.arange(states)
    even, sung = pos % 2 == 0, (pos % 2 == 1) & (label != LETTERS["|"])
    quiet = ~sung & np.r_[False, True, ~sung[1:-1] & ~sung[:-2]]  # "|" and the blank after it: no letter is sung there
    starts, stops = {a for a, _ in alone}, {min(b, rows - 1): min(20.0, 6 + (b - a) / 8) for a, b in alone}
    new, old = np.full(states, low), np.full(states, low)  # old: no letter yet since this stretch of voice began
    new[:2] = emit[0, :2]
    back = np.zeros((rows, 2, states), np.int8)  # how many states back; +4: from the other layer
    one, two = lambda v: np.r_[low, v[:-1]], lambda v: np.where(twice | even, low, np.r_[low, low, v[:-2]])
    for t in range(1, rows):
        if t in starts:  # both layers become `old`
            k = old > new
            back[t, 0], old, new = np.where(k, 104, 100), np.maximum(new, old) + emit[t], np.full(states, low)
            continue
        q = np.stack([new, one(new), two(new), np.where(sung, one(old), low), np.where(sung, two(old), low)])
        k = q.argmax(0)
        back[t, 1], new = np.where(k < 3, k, k + 2), q[k, pos] + emit[t]
        q = np.stack([old, np.where(quiet, one(old), low), np.where(quiet, two(old), low)])
        k = q.argmax(0)
        back[t, 0], old = k, q[k, pos] + emit[t]
        if t in stops:  # both layers become `new`; a stretch without a letter costs
            old = old - stops[t]
            back[t, 1] = np.where(old > new, 50, back[t, 1])
            new, old = np.maximum(new, old), np.full(states, low)
    s = states - 1 if max(new[-1], old[-1]) >= max(new[-2], old[-2]) else states - 2
    layer = 1 if new[s] >= old[s] else 0
    first, like = np.zeros(count, int), np.full(count, -1e9)
    for t in range(rows - 1, -1, -1):
        if s % 2:
            first[s // 2] = t
            like[s // 2] = max(like[s // 2], e[t, label[s]])
        k = int(back[t, layer, s])
        if layer and k == 50:  # the stretch ended here without a letter
            layer, k = 0, int(back[t, 0, s])
        if k >= 100:  # the stretch began here
            layer = 0 if k == 104 else 1
        elif k >= 4:
            s, layer = s - (k - 4), 0
        else:
            s -= k
    out, i = [], 0
    for w in words:
        out.append((first[i : i + len(w)] * 0.01, np.exp(like[i : i + len(w)])))
        i += len(w) + 1
    return out


#            where the vowel can start, counted from the letter before it (frames of 1/30 s): from, to, usually, spread
KINDS = {
    "vowel": (-8, 1, -3.0, 1.5),  # nothing before it: the letter itself, which the model hears late
    "h": (-3, 4, 0.5, 1.5),
    "hard": (-1, 4, 1.8, 1.0),  # p t k
    "voiced": (-1.5, 3.5, 0.6, 1.0),  # b d g j
    "hiss": (-0.5, 4, 1.8, 1.0),  # s f sh
    "th": (-2.5, 2.5, -0.1, 1.0),
    "soft": (-2.5, 4.5, 0.6, 1.2),  # l r w y m n
}
#        how much each band's rise counts: 250-1250 Hz, 1250-3000, 520-1250, the mouth opening, a hiss ending
MIX = {"hiss": (0.3, 0.3, 0.3, 0, 0.5), "hard": (0.3, 0.3, 0.3, 0, 0.5), "soft": (0, 0.5, 0, 0.8, 0)}
PLAIN = (0, 0.5, 0.5, 0, 0)


def kind(word):
    w = {"ONE": "UN", "ONCE": "UNCE", "HOUR": "OUR", "HONEST": "ONEST"}.get(word, word)
    c = w[: front(w)]
    if w.startswith("QU"):
        return "soft"
    if not c:
        return "vowel"
    if c[-1] in "LRWYMN":
        return "soft"
    if c in ("TH", "V", "Z"):
        return "th"
    if c == "H":
        return "h"
    if c[-1] in "SFXZH":
        return "hiss"
    return "hard" if c[-1] in "PTKCQ" else "voiced"


def rises(voice):
    """how much louder the voice gets over its whole range, every 10 ms: a new syllable does that, a held note doesn't"""
    edges = np.geomspace(150, 6000, 21)
    b = bands(voice, SR, 0.01, 0.03, **{str(i): (edges[i], edges[i + 1]) for i in range(20)})
    x = np.stack(list(b.values()), 1)
    x = np.maximum(x, np.percentile(x, 99.5) - 52)
    n, c, t = len(x), np.r_[np.zeros((1, 20)), np.cumsum(x, 0)], np.arange(len(x))
    mean = lambda a, z: (c[np.clip(z, 0, n)] - c[np.clip(a, 0, n)]) / np.maximum(np.clip(z, 0, n) - np.clip(a, 0, n), 1)[:, None]
    return np.maximum(mean(t, t + 6) - mean(t - 7, t - 1), 0).mean(1)


def anchors(words, letters, alone, rise):
    """for each word: the time of the letter its vowel follows, the earliest time the word can start, the time the voice
    comes in when the word starts with a vowel after a silence, and whether the word was moved.
    On long notes the model hears a word late, at the note's end, or not at all. Two rules put that right:
    a word whose letter comes without any rise in the voice goes back to where the note starts, and words the model
    didn't hear go to the strongest starts of notes between their neighbours, in order"""
    ks, count = [kind(w) for w in words], len(words)
    lead = lambda i: float(letters[i][0][0] if ks[i] == "th" or words[i] in ("ONE", "ONCE") or front(words[i]) == 0 else letters[i][0][front(words[i]) - 1])
    needs = lambda i: {"vowel": 0.03, "soft": 0.12, "h": 0.1, "voiced": 0.1}.get(ks[i], 0.2)  # its consonants
    part = lambda a, z: rise[max(0, int(a * 100)) : max(0, int(z * 100))]
    here = lambda t: float(part(t - 0.12, t + 0.12).max(initial=0))

    def back(i, low):
        a = lead(i)
        z = part(low, a - 0.12)
        if ks[i] in ("vowel", "soft", "h") and a - low > (0.45 if ks[i] == "soft" else 0.32) and len(z) and z.max() >= max(5, 2.2 * here(a)):
            return low + int(z.argmax()) * 0.01

    lost = [ks[i] in ("vowel", "soft", "h") and max(letters[i][1]) < 0.05 and here(lead(i)) < 3 for i in range(count)]
    out, place, before, vowel = [], {}, 0.0, 0.0
    for i, k in enumerate(ks):
        if lost[i] and not (i and lost[i - 1]):
            n = next((j for j in range(i, count) if not lost[j]), count)
            low, high = vowel + 0.1, vowel + 5
            taken = []  # the notes the next word needs itself
            if n < count:
                a = lead(n)
                high = min(high, a - needs(n))
                if here(a) >= 5:
                    taken.append(a - 0.12 + int(part(a - 0.12, a + 0.12).argmax()) * 0.01)
                if n == i + 1:
                    taken.append(back(n, low))
            z = part(low, high)
            p = [(low + j * 0.01, float(z[j])) for j in (peaks(z, 5, 15) if len(z) > 4 else [])]
            p = [q for q in p if all(t is None or abs(q[0] - t) > 0.1 for t in taken)]
            if n == i + 1:  # a single word doesn't go far
                p = [q for q in p if q[1] - 4.5 * abs(q[0] - lead(i)) >= 4]
            if len(p) >= n - i:
                place.update(zip(range(i, n), sorted(q[0] for q in sorted(p, key=lambda q: -q[1])[: n - i])))
        a = place.get(i)
        if a is None and not lost[i]:
            a = back(i, max(before + 0.05, vowel + 0.1, next((q[0] * 0.01 - 0.02 for q in alone if q[0] * 0.01 - 0.05 <= lead(i) <= q[1] * 0.01 + 0.05), lead(i))))
        if a is None and i and max(letters[i][1]) < 0.05 and here(lead(i)) < 5 and lead(i) - vowel > 1.5:
            # not heard, long after the word before it and with no clear start of a note there: singers hold the last word
            # of a line, not the one before it, so it starts soon after that
            low = max(before, vowel) + 0.1
            z = part(low, lead(i) - 0.12)
            if any(u * 0.01 - 0.05 <= vowel and lead(i) <= v * 0.01 + 0.05 for u, v in alone) and len(z) > 4:
                q = [(float(z[j]) * 0.5 ** (j * 0.01), low + j * 0.01) for j in peaks(z, 3, 15)]
                a = max(q)[1] if q else None
        moved = a is not None
        a = a if moved else lead(i)
        ins = [q[0] * 0.01 for q in alone if before - 0.02 < q[0] * 0.01 < a + 0.03 and a - q[0] * 0.01 < 0.45]
        out.append((a, before, ins[-1] if ins and k == "vowel" and not moved else None, moved))
        sure = [float(t) for t, q in zip(*letters[i]) if q > 0.2]  # a silent letter can lie anywhere in a long note
        z = part(a - 0.02, a + 0.17)
        before, vowel = max(a, sure[-1] if sure else 0), a + (int(z.argmax()) * 0.01 - 0.02 if len(z) else 0)
    return out


def together(scores, least=3.0):
    """the best place for every word, all of them chosen together: nobody sings two vowels within a tenth of a second"""
    best, back = scores[0][1], []
    for (t0, _), (t, s) in zip(scores, scores[1:]):
        top = np.maximum.accumulate(best)
        where = np.maximum.accumulate(np.where(best >= top, np.arange(len(best)), 0))
        j = np.searchsorted(t0, t - least, side="right") - 1  # the last place of the word before that is early enough
        back.append(np.where(j < 0, 0, where[j]))
        best = s + np.where(j < 0, best[0] - 1000, top[j])
    j = [int(best.argmax())]
    for b in back[::-1]:
        j.append(int(b[j[-1]]))
    return j[::-1]


def vowels(voice, words, letters, beat, at_beat, alone):
    """where each word's vowel starts, in seconds, and how sure that is: the letters' places are the guide, the rise
    of the voice itself decides"""
    hop, frame = 0.0025, 1 / 30
    b = bands(voice, SR, hop, 0.016, voice=(90, 500), f1=(250, 1250), open=(520, 1250), mid=(1250, 3000), wide=(300, 3000), hiss=(4000, 7900))
    top = {k: np.percentile(v, 99) for k, v in b.items()}
    lift = {k: np.maximum(v, top[k] - 40) for k, v in b.items()}
    curves = (lift["f1"], lift["mid"], lift["open"], lift["open"] - lift["voice"], lift["wide"] - lift["hiss"])
    sums = [np.r_[0, np.cumsum(c)] for c in curves]
    per = frame / hop
    h = int(per)
    ks, ats = [kind(w) for w in words], anchors(words, letters, alone, rises(voice))
    after = [{"soft": 3, "h": 4}.get(k, 4 if w in ("ONE", "ONCE") else 0.5) for w, k in zip(words, ks)]  # from the note's start
    options = []
    for k, (a, before, ins, moved), late in zip(ks, ats, after):
        lo, hi = a / frame + KINDS[k][0], a / frame + KINDS[k][1]
        if ins is not None:
            lo = min(lo, ins / frame - 1.5)
        if moved:
            lo, hi = a / frame + (2 if k == "h" else -1), a / frame + late + 3
        lo = min(max(lo, before / frame - 2), hi - 2)
        t = np.arange(max(h, int(lo * per)), min(len(curves[0]) - h, int(hi * per)))
        if len(t) < 3:
            t = np.arange(h, h + 3)
        r = np.array([np.maximum((c[t + h] - 2 * c[t] + c[t - h]) / h, 0) for c in sums])
        options.append((t * hop / frame, np.dot(MIX.get(k, PLAIN), r)))
    step, best = beat / 4 / frame, None
    for start in (-1.0, -3.0, -5.0):  # how late the model hears a vowel differs from singer to singer: the best fit wins
        usual = {k: v[2] for k, v in KINDS.items()}
        usual["vowel"] = start
        for turn in range(4):
            at, scores, fit = [], [], 0.0
            for k, (a, _, ins, moved), (t, r), late in zip(ks, ats, options, after):
                wide = KINDS[k][3] * (2 if turn == 0 or moved and late > 1 else 1)
                s = r - ((t - (a / frame + late if moved else a / frame + usual[k] if ins is None else ins / frame + 0.5)) / wide) ** 2 * 3.0
                if beat:  # a light pull to the sixteenths
                    off = abs((t - at_beat / frame + step / 2) % step - step / 2)
                    s = s - np.minimum(off, 2) ** 2 * 0.5
                scores.append((t, s))
                at.append(t[int(s.argmax())])
                fit += s.max()
            if turn == 3:
                break
            for k in usual:  # every singer has a habit
                d = [t - a / frame for t, (a, _, ins, moved), q in zip(at, ats, ks) if q == k and ins is None and not moved]
                if len(d) >= 4:
                    m = float(np.median(d))
                    usual[k] = m if len(d) >= 8 else (m + KINDS[k][2]) / 2
        if best is None or fit > best[0]:
            best = fit, scores, usual
    _, scores, usual = best
    at, sure = [], []
    for (t, s), j, (_, _, _, moved) in zip(scores, together(scores), ats):
        other = np.r_[False, (s[1:-1] >= s[:-2]) & (s[1:-1] >= s[2:]), False] & (abs(t - t[j]) > 2.2)
        at.append(t[j] * frame)
        sure.append(0.0 if moved or j != int(s.argmax()) else float(s[j] - (s[other].max() if other.any() else s.min())))
    return at, sure, usual


# ------------------------------------------------------------------------------------------------------------- pictures
def font(size, bold=False):
    from PIL import ImageFont

    for f in ("arialbd.ttf" if bold else "arial.ttf", "Arial Bold.ttf" if bold else "Arial.ttf", "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def strip(d, voice, a, b, w, h, marks, every):
    """a stretch of the voice as a picture: dark is loud, low sounds at the bottom (0 to 4.5 kHz); d = PIL's draw"""
    from PIL import Image

    n, size = int(0.016 * SR), 512
    t = np.linspace(a, b, w)
    x = np.pad(voice, (n, n + size))
    seg = np.stack([x[int(v * SR) + n // 2 : int(v * SR) + n // 2 + n] if 0 <= v * SR < len(voice) else np.zeros(n) for v in t])
    p = 10 * np.log10(np.abs(np.fft.rfft(seg * np.hanning(n), size, axis=1)) ** 2 + 1e-7)[:, : int(4500 / (SR / size))]
    hi = max(np.percentile(p, 99.5), -30)
    g = np.clip((p.T[::-1] - (hi - 50)) / 50, 0, 1)
    im = Image.fromarray((255 * (1 - g)).astype("uint8")).resize((w, h), Image.BILINEAR).convert("RGB")
    return im


def picture_words(voice, fps, lines, hits, path):
    """one row a lyric line: every word's mark in red with its frame, the unsure ones in orange; kicks blue, claps green"""
    from PIL import Image, ImageDraw

    W, H, top, rows = 1800, 150, 44, []
    alone, last = stretches(voice), 0
    for l in lines:
        fs = [w[1] for w in l["words"]]
        a, b = fs[0] - 12, max(fs[-1] + 26, fs[0] + 60)
        if len(l["words"][0]) > 2:
            a = min([a] + [q[0] * 0.01 * fps - 6 for q in alone if q[1] * 0.01 * fps > last + 4 and q[0] * 0.01 * fps < fs[0]])
            a = int(max(a, last + 2, fs[0] - 150))
        last = fs[-1]
        im = Image.new("RGB", (W, H + top + 20), "white")
        im.paste(strip(None, voice, a / fps, b / fps, W, H, None, 0), (0, top))
        d = ImageDraw.Draw(im)
        X = lambda f: (f - a) / (b - a) * W
        for f in range(int(np.ceil(a / 5)) * 5, int(b) + 1, 5):
            d.line((X(f), top + H, X(f), top + H + 4), fill="black")
            if f % 10 == 0:
                d.text((X(f) - 10, top + H + 4), str(f), fill="black", font=font(12))
        for f, k, c in hits:
            if a <= f <= b:
                if k:
                    d.line((X(f), top + H - 34, X(f), top + H), fill=(30, 90, 255), width=3)
                if c:
                    d.line((X(f), top + H - 68, X(f), top + H - 36), fill=(0, 150, 60), width=3)
        for i, w in enumerate(l["words"]):
            col = (215, 20, 20) if len(w) < 3 else (240, 130, 0)
            d.line((X(w[1]), top - 4, X(w[1]), top + H - 70), fill=col, width=2)
            d.text((X(w[1]) + 2, 2 if i % 2 == 0 else 20), "%s %d%s" % (w[0], w[1], "" if len(w) < 3 else " ?"), fill=col, font=font(16, True))
        rows.append(im)
    files = []
    for i in range(0, len(rows), 6):
        part = rows[i : i + 6]
        im = Image.new("RGB", (W, sum(r.height + 6 for r in part)), (90, 90, 90))
        y = 0
        for r in part:
            im.paste(r, (0, y))
            y += r.height + 6
        files.append("%s-%d.png" % (path, i // 6 + 1))
        im.save(files[-1])
    return files


def picture_drums(x, sr, fps, hits, beat, beat_at, path):
    """8 seconds a row: the low end in blue, the crack of snares and claps in green, what was found marked with frames"""
    from PIL import Image, ImageDraw

    q = bands(x, sr, 0.005, 0.03, low=(30, 120), crack=(2000, 9000))
    W, H, span, rows = 1800, 150, 8 * fps, []
    last = len(x) / sr * fps
    for a in np.arange(0, last, span):
        im = Image.new("RGB", (W, H + 34), "white")
        d = ImageDraw.Draw(im)
        X = lambda f: (f - a) / span * W
        if beat:
            for n in range(int(np.ceil((a / fps - beat_at) / beat)), int((a + span) / fps / beat) + 2):
                d.line((X((beat_at + n * beat) * fps), 14, X((beat_at + n * beat) * fps), H + 14), fill=(225, 225, 225))
        for k, col in (("crack", (120, 200, 140)), ("low", (90, 140, 255))):
            v = q[k][int(a / fps / 0.005) : int((a + span) / fps / 0.005)]
            top = np.percentile(q[k], 99.5)
            d.line([(X(a + i * 0.005 * fps), 14 + H * (1 - np.clip((z - top + 40) / 42, 0, 1))) for i, z in enumerate(v)], fill=col, width=2)
        for h in hits:
            f = h["t"] * fps
            if a <= f < a + span:
                if h["kick"]:
                    d.line((X(f), H - 20, X(f), H + 16), fill=(0, 40, 220), width=3)
                    d.text((X(f) - 9, H + 18), str(round(f)), fill=(0, 40, 220), font=font(12))
                if h["clap"]:
                    d.line((X(f), 14, X(f), 50), fill=(0, 130, 40), width=3)
                    d.text((X(f) - 9, 0), str(round(f)), fill=(0, 130, 40), font=font(12))
        rows.append(im)
    files = []
    for i in range(0, len(rows), 8):
        part = rows[i : i + 8]
        im = Image.new("RGB", (W, (H + 40) * len(part)), (90, 90, 90))
        for j, r in enumerate(part):
            im.paste(r, (0, j * (H + 40)))
        files.append("%s-%d.png" % (path, i // 8 + 1))
        im.save(files[-1])
    return files


def zoom(times, first, last, out):
    """a few frames of the voice, large: one thin line per frame, the level of the vowel's bands below"""
    from PIL import Image, ImageDraw

    t = json.load(open(times, encoding="utf-8"))
    fps, voice = t["fps"], moved(sound(t["files"]["voice"], SR), int(round(t["late"]["voice"] * SR)))
    W, H, low, top = 1800, 520, 220, 40
    im = Image.new("RGB", (W, top + H + low + 22), "white")
    im.paste(strip(None, voice, first / fps, last / fps, W, H, None, 0), (0, top))
    d = ImageDraw.Draw(im)
    X = lambda f: (f - first) / (last - first) * W
    b = bands(voice[: int((last / fps + 1) * SR)], SR, 0.002, 0.014, f1=(250, 1250), open=(520, 1250), mid=(1250, 3000), hiss=(4000, 7900))
    for f in range(int(np.ceil(first)), int(last) + 1):
        d.line((X(f), top, X(f), top + H + low), fill=(255, 190, 150) if f % 5 else (240, 120, 60))
        if last - first <= 40 or f % 5 == 0:
            d.text((X(f) - 10, top + H + low + 4), str(f), fill="black", font=font(13))
    for k, col in (("f1", (40, 80, 255)), ("open", (0, 0, 140)), ("mid", (0, 140, 60)), ("hiss", (220, 0, 0))):
        v = b[k][int(first / fps / 0.002) : int(last / fps / 0.002)]
        hi = b[k].max()
        d.line([(i / max(1, len(v) - 1) * W, top + H + low * (1 - np.clip((q - hi + 45) / 45, 0, 1))) for i, q in enumerate(v)], fill=col, width=3)
    free, row = 0, 0
    for l in t["lines"]:
        for w in l["words"]:
            if first <= w[1] <= last:
                d.line((X(w[1]), 0, X(w[1]), top + H), fill=(215, 20, 20), width=3)
                tag, at = "%s %d" % (w[0], w[1]), X(w[1]) + 4
                row = 1 if at < free and row == 0 else 0  # two words close together: one label under the other
                d.text((at, 2 + 18 * row), tag, fill=(215, 20, 20), font=font(15, True))
                free = at + 11 * len(tag)
    im.save(out)
    print("%s  blue: 250-1250 Hz, dark blue: 520-1250 (the open vowel), green: 1250-3000, red: hiss" % out)


# ------------------------------------------------------------------------------------------------------------ the jobs
def find(folder, args):
    got = {"song": args.song, "drums": args.drums, "voice": args.voice, "lyrics": args.lyrics}
    names = sorted(os.listdir(folder)) if folder else []
    for n in names:
        low, ext = n.lower(), os.path.splitext(n)[1].lower()
        p = os.path.join(folder, n)
        if ext == ".txt" and not got["lyrics"] and "lyric" in low:
            got["lyrics"] = p
        elif ext in SOUND and "back" not in low:
            k = "drums" if "drum" in low else "voice" if "vocal" in low or "voice" in low else "song"
            if k != "song" or not re.search(r"bass|guitar|key|synth|string|brass|wood|percussion|fx|other|instrument", low):
                got[k] = got[k] or p
    if not got["lyrics"]:
        txt = [n for n in names if n.lower().endswith(".txt")]
        got["lyrics"] = os.path.join(folder, txt[0]) if len(txt) == 1 else None
    miss = [k for k, v in got.items() if not v]
    if miss:
        raise SystemExit("missing: %s. The drums and the voice come from a stem splitter (vocal remover); the lyrics are a .txt with every line as it is sung. A file that lies somewhere else: --song, --drums, --voice or --lyrics <file>." % ", ".join(miss))
    return {k: os.path.abspath(v) for k, v in got.items()}


def measure(args):
    files, fps = find(args.folder, args), args.fps
    args.out = args.out or os.path.join(args.folder or ".", "work")
    os.makedirs(args.out, exist_ok=True)
    song = sound(files["song"], 22050)
    late = {}
    parts = {}
    for k in ("drums", "voice"):
        x = sound(files[k], 22050)
        n = lag(song, x)
        late[k] = n / 22050
        parts[k] = moved(x, n)[: len(song)]
    seconds = len(song) / 22050
    print("song %.1f s. Against the song, the drums are moved by %+.0f ms and the voice by %+.0f ms" % (seconds, late["drums"] * 1000, late["voice"] * 1000))
    for k, v in late.items():
        if abs(v) > 0.5:
            print("  NOTE: %.2f s is a lot. Are the %s from the same version of the song?" % (v, k))
    hits = drums(parts["drums"], 22050)
    if len(hits) >= 8:
        bpm, beat_at, fit = tempo(np.array([h["t"] for h in hits]), np.array([1.0 if h["kick"] else 0.7 for h in hits]))
    else:
        bpm, beat_at, fit = 0, 0, 0
    beat = 60 / bpm if fit > 0.55 else 0
    voice = moved(sound(files["voice"], SR), int(round(late["voice"] * SR)))[: int(seconds * SR)]
    lines = read_lyrics(files["lyrics"])
    words = [w for l in lines for w in l["sounds"]]
    alone, last = stretches(voice), set(np.cumsum([len(l["words"]) for l in lines]) - 1)
    letters = lined_up(heard(voice, model(args.models)), words, alone, last)
    at, sure, _ = vowels(voice, words, letters, beat, beat_at, alone)
    clear = [float(np.mean(like)) for _, like in letters]
    i = 0
    out = []
    for l in lines:
        ws = []
        for w in l["words"]:
            f = round(at[i] * fps)
            if out or ws:
                f = max(f, (ws[-1][1] if ws else out[-1]["words"][-1][1]) + 1)
            ws.append([shown(w), f] + (["look"] if sure[i] < 9 or clear[i] < 0.05 else []))
            i += 1
        for a, b in zip(ws, ws[1:]):  # a long hole inside a line: one of the two may stand in the wrong place
            if b[1] - a[1] > 2 * fps:
                a[2:] = b[2:] = ["look"]
        c = float(np.mean(clear[i - len(ws) : i]))
        until = next((b for a, b in alone if a - 5 <= at[i - 1] * 100 < b), at[i - 1] * 100) / 100 * fps  # here the voice is gone
        out.append(dict(section=l["section"], text=l["text"], words=ws, clear=round(c, 2), until=round(until)))
    hit = lambda k: [round(h["t"] * fps) for h in hits if h[k]]
    # where the music itself stops
    lev = bands(song, 22050, 0.02, 0.05, all=(30, 9000))["all"]
    calm = lev < np.percentile(lev, 75) - 24
    stops, a = [], None
    for j, q in enumerate(np.r_[calm, False]):
        if q and a is None:
            a = j
        elif not q and a is not None:
            if (j - a) * 0.02 >= 0.25 and a > 0:
                stops.append([round(a * 0.02 * fps), round(j * 0.02 * fps)])
            a = None
    res = dict(
        fps=fps, files=files, late={k: round(v, 5) for k, v in late.items()}, last_frame=int(seconds * fps),
        bpm=round(bpm, 2) if beat else None, beat_frames=round(beat * fps, 3) if beat else None, first_beat=round(beat_at % beat * fps, 2) if beat else None,
        kicks=hit("kick"), claps=hit("clap"), music_stops=stops, lines=out,
    )
    path = os.path.join(args.out, "times.json")
    text = json.dumps(res, ensure_ascii=False, indent=1)
    text = re.sub(r"\[\s+(-?[\d.]+(?:,\s+-?[\d.]+)*)\s+\]", lambda m: "[" + re.sub(r"\s+", " ", m.group(1)) + "]", text)
    text = re.sub(r'\[\s+("(?:[^"\\]|\\.)*",\s+\d+(?:,\s+"look")?)\s+\]', lambda m: "[" + re.sub(r"\s+", " ", m.group(1)) + "]", text)
    open(path, "w", encoding="utf-8").write(text)
    if beat:
        print("%.2f beats a minute (%.2f frames a beat, a beat on frame %.1f), fit %.2f" % (bpm, beat * fps, beat_at % beat * fps, fit))
    else:
        print("no steady beat found (fit %.2f)" % fit)
    print("%d kicks, %d claps or snares, %s" % (len(res["kicks"]), len(res["claps"]), "the music stops at " + ", ".join("%d-%d" % tuple(s) for s in stops) if stops else "the music never stops"))
    for n, l in enumerate(out, 1):
        a, b = l["words"][0][1], l["words"][-1][1]
        nxt = out[n]["words"][0][1] if n < len(out) else res["last_frame"]
        k = sum(a - 3 <= f < nxt - 3 for f in res["kicks"])
        c = sum(a - 3 <= f < nxt - 3 for f in res["claps"])
        print("%3d %-9s %s   [%d kicks, %d claps]%s" % (n, l["section"][:9], "  ".join("%s %d%s" % (w[0], w[1], "?" if len(w) > 2 else "") for w in l["words"]), k, c, "  NOT CLEAR: is this line sung like this?" if l["clear"] < 0.12 else ""))
    marks = [(round(h["t"] * fps), h["kick"], h["clap"]) for h in hits]
    print("written:", path)
    print("look at:", *picture_words(voice, fps, out, marks, os.path.join(args.out, "words")), *picture_drums(parts["drums"], 22050, fps, hits, beat, beat_at, os.path.join(args.out, "drums")))


QUIET = ("verse", "intro", "outro", "bridge", "interlude")
LEANS = set("a an the of in on at to for from with by and or but if as my your his her our their this that is are was be i you we it's i'm".split())  # no line ends on these
TRAILS = set("me him them us it out up off away back too again".split())  # and none begins on these


def staged(line, fps):
    """a lyric line as one or more lines of the film: a countdown in digits, a verse dark, long lines cut where the singer
    breathes"""
    ws = [[w[0], w[1]] for w in line["words"]]
    said = split(line["text"])
    bare = [re.sub(r"[^a-z0-9']", "", w.lower()) for w in said]
    if len(said) != len(ws):
        said = bare = [w[0].lower() for w in ws]
    if 2 <= len(ws) <= 5 and all(b in ONES[:11] or b.isdigit() for b in bare):
        return [{"words": [[str(ONES.index(b)) if b in ONES else w[0], w[1]] for b, w in zip(bare, ws)], "each": True}]
    dark = line.get("section", "").lower().startswith(QUIET)
    n, most = len(ws), 4 if dark else 6
    if n <= most:
        cuts = [0, n]
    else:
        gaps = [b[1] - a[1] for a, b in zip(ws, ws[1:])]
        usual, best = sorted(gaps)[len(gaps) // 2] or 1, [(0, [0])]
        for b in range(1, n + 1):
            ways = []
            for a in range(max(0, b - most), b):
                k = b - a
                cost = best[a][0] + (4 if k == 1 else 0.7 * (k - (3 if dark else 4)) ** 2)
                if b < n:
                    cost -= 1.5 * min(3, gaps[b - 1] / usual) + (3 if said[b - 1][-1] in ",;:.!?" else 0) - (3 if bare[b - 1] in LEANS else 0)
                    cost -= 3 * min(2, max(0, gaps[b - 1] / fps - 0.7))  # a real pause ends the line, however short it is
                    cost += 1.5 if bare[b] in TRAILS else 0
                    cost += 0 if dark else 5 * max(0, 1 - gaps[b - 1] / (0.5 * fps))  # the camera needs time to fly there
                ways.append((cost, best[a][1] + [b]))
            best.append(min(ways))
        cuts = best[n][1]
    return [dict({"words": ws[a:b]}, **({"mood": "dark", "big": False} if dark else {})) for a, b in zip(cuts, cuts[1:])]


def draft(args):
    t = json.load(open(args.times, encoding="utf-8"))
    a, _, b = args.lines.partition("-")
    a, b = int(a), int(b or a)
    ls = t["lines"][a - 1 : b]
    if not ls:
        raise SystemExit("there are lines 1 to %d" % len(t["lines"]))
    fps, first, last = t["fps"], ls[0]["words"][0][1], ls[-1]["words"][-1][1]
    after = t["lines"][b]["words"][0][1] if b < len(t["lines"]) else t["last_frame"]
    before = t["lines"][a - 2]["words"][-1][1] + round(0.5 * fps) if a > 1 else 0
    start = max(before, first - round((3.0 if args.title else 1.2) * fps), 0)
    hits = [f for f in t["kicks"] + t["claps"] if last + 0.6 * fps < f < after - 0.3 * fps and f < last + 4 * fps]
    clear = after - round(0.25 * fps) if b < len(t["lines"]) else after  # the singer breathes in before the next line
    end = min(clear, t["last_frame"], (max(hits) if hits else last + round(1.6 * fps)) + round(0.6 * fps))
    held = min(ls[-1].get("until", last), last + round(8 * fps))  # a long last note: until the voice is gone
    end = max(end, last + round(0.5 * fps), min(held + round(0.5 * fps), clear, t["last_frame"]))
    inside = lambda k: [f for f in t[k] if start <= f < end]
    lines = [q for l in ls for q in staged(l, fps)]
    head = {"fps": fps, "start": start, "end": end, "kicks": inside("kicks"), "claps": inside("claps")}
    if args.title:
        head["title"] = args.title.upper()
    text = "{\n " + ",\n ".join(json.dumps(k) + ": " + json.dumps(v, ensure_ascii=False) for k, v in head.items())
    text += ',\n "lines": [\n  ' + ",\n  ".join(json.dumps(l, ensure_ascii=False) for l in lines) + "\n ]\n}\n"
    open(args.out, "w", encoding="utf-8").write(text)
    print("written: %s (frames %d to %d, %.1f s). Now direct it: looks and acts for the lines that ask for them." % (args.out, start, end, (end - start) / fps))
    if not any(l.get("mood") for l in lines):
        print("The lyrics don't say which lines are the verse: give the quiet lines \"mood\": \"dark\", \"big\": false yourself.")
    doubt = [w[0] + " " + str(w[1]) for l in ls for w in l["words"] if len(w) > 2 or not l.get("clear", True)]
    if doubt:
        print("look at these words in the pictures before you build: " + ", ".join(doubt))


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="job", required=True)
    q = sub.add_parser("song")
    q.add_argument("folder", nargs="?")
    for n in ("song", "drums", "voice", "lyrics"):
        q.add_argument("--" + n)
    q.add_argument("--fps", type=float, default=30)
    q.add_argument("--out", help="left out: the folder work in the song's folder")
    q.add_argument("--models", default=os.path.join(os.path.expanduser("~"), ".cache", "3d-lyric-video"))
    q = sub.add_parser("draft")
    q.add_argument("times")
    q.add_argument("--lines", required=True)
    q.add_argument("--title", default="")
    q.add_argument("--out", default="song.json")
    q = sub.add_parser("zoom")
    q.add_argument("times")
    q.add_argument("first", type=float)
    q.add_argument("last", type=float)
    q.add_argument("out", nargs="?", default="zoom.png")
    a = p.parse_args()
    if a.job == "song":
        a.fps = int(a.fps) if a.fps == int(a.fps) else a.fps
        measure(a)
    elif a.job == "draft":
        draft(a)
    else:
        zoom(a.times, a.first, a.last, a.out)
