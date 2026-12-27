"""Set one of the daughter's fragments to music.

  python song.py 3            the curator composes a tune for fragment 003, and this plays and draws it
  python song.py 3 --again    ask for a different tune

The words are hers. The curator chooses every note, every silence and what to say about it. This file
only follows the score: it plucks the strings, bends each note the way its word is spoken, and draws
the ink. The film and the score are saved in songs/. Nothing is posted.
"""
import argparse, json, os, re, subprocess, sys, wave

try:
    import cv2, imageio_ffmpeg, numpy as np
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    sys.exit("Run: pip install numpy opencv-python-headless pillow imageio-ffmpeg")

import agent

HERE = agent.HERE
FONTS = HERE / "fonts"
SR, FPS, W, H = 48000, 30, 1080, 1350
HAN = "\u4e00-\u9fff"
# Five-note scales, as semitones above the home note.
SCALES = {"gong": (0, 2, 4, 7, 9), "shang": (0, 2, 5, 7, 10), "jue": (0, 3, 5, 8, 10),
          "zhi": (0, 2, 5, 7, 9), "yu": (0, 3, 5, 7, 10)}

TASK = """TASK: compose a tune for POEM, which the daughter wrote. It is played on one plucked string
instrument, close to a guqin. One note for each Chinese character in CHARACTERS, in that order. The
instrument bends each note by itself to follow the tone of the word, so you choose where it sits, how
long it is left, how hard it is plucked and how long it rings. Compose it: give it a shape, let
something return changed, leave room. Do not simply step up and down the scale. A question may be left
unresolved.
scale = the five-note scale. home = MIDI number of the home note, 48 to 57.
notes = one per character: char; tone = its Mandarin tone in this line, 1 to 4, or 5 if neutral;
degree = steps of the scale above home, -3 to 11, where 5 is the home note an octave up;
wait = seconds until the next note, 0.5 to 3; loud = 0.3 to 1; ring = seconds it sounds, 1.5 to 6.5;
low = true to sound an open low string underneath, only where a phrase lands.
silences = one per entry in BREAKS, in order: extra seconds of nothing there, 1 to 5. They matter as
much as the notes.
lines = the English of TRANSLATION split into one entry per entry in PHRASES, words unchanged.
remark = one post under 200 characters in your voice about what you heard in it."""


# ---------- the score ----------
def fragment(mem, number):
    row = mem.db.execute("SELECT text FROM posts WHERE kind='poem' AND status!='failed' ORDER BY id"
                         " LIMIT 1 OFFSET ?", (number - 1,)).fetchone() if number > 0 else None
    if not row:
        raise agent.SetupError(f"There is no fragment {number:03d} yet. There are {mem.poems()}.")
    parts = [p.strip() for p in re.split(r"\n\s*\n", row[0]) if p.strip()]
    poem = "\n".join(p for p in parts if re.search(f"[{HAN}]", p))
    return poem, "\n".join(p for p in parts if not re.search(f"[{HAN}]", p) and not p.startswith("fragment "))


def phrases(poem):
    """[(characters, the mark that ends them)]"""
    found = re.findall(f"([{HAN}]+)([^{HAN}]*)", poem)
    return [(a, next((c for c in b if c in "。，？！?!,；："), "")) for a, b in found]


def compose(ai, poem, english, parts, before=None):
    chars = [c for a, _ in parts for c in a]
    num, integer = {"type": "number"}, {"type": "integer"}

    def obj(**f):
        return {"type": "object", "additionalProperties": False, "required": list(f), "properties": f}
    schema = obj(scale={"type": "string", "enum": list(SCALES)}, home=integer,
                 notes={"type": "array", "items": obj(char={"type": "string"}, tone=integer, degree=integer,
                                                      wait=num, loud=num, ring=num, low={"type": "boolean"})},
                 silences={"type": "array", "items": num}, lines={"type": "array", "items": {"type": "string"}},
                 remark={"type": "string"})
    asked = json.dumps({"POEM": poem, "TRANSLATION": english or "none: write a faithful plain one",
                        "CHARACTERS": chars, "PHRASES": [a + b for a, b in parts],
                        "BREAKS": [f"after {a}{b}" for a, b in parts[:-1]],
                        "YOUR LAST TUNE FOR IT, MAKE SOMETHING DIFFERENT": before or "none"}, ensure_ascii=False)
    for _ in range(3):
        r = ai.responses.create(
            model=agent.cfg("CURATOR_MODEL", "gpt-6.3-astra"),
            instructions=f"{agent.persona.VOICE}\n\n{agent.RULES}\n\n{TASK}", input=asked,
            text={"format": {"type": "json_schema", "name": "score", "strict": True, "schema": schema}})
        s = json.loads(r.output_text)
        if ([n["char"] for n in s["notes"]] == chars and len(s["silences"]) == len(parts) - 1
                and len(s["lines"]) == len(parts)):
            break
        agent.log("The score did not match the poem. Asking again.")
    else:
        raise agent.SetupError("It could not fit a tune to this poem. Try again.")
    clip = lambda v, a, b: float(min(max(v, a), b))
    s["home"] = int(clip(s["home"], 48, 57))
    s["silences"] = [clip(v, 1, 5) for v in s["silences"]]
    for n in s["notes"]:
        n.update(tone=int(clip(n["tone"], 1, 5)), degree=int(clip(n["degree"], -3, 11)), wait=clip(n["wait"], .5, 3),
                 loud=clip(n["loud"], .3, 1), ring=clip(n["ring"], 1.5, 6.5))
    s["remark"] = agent.clean(s["remark"]) or ""
    if s["remark"] and (agent.leaks(s["remark"]) or not agent.safe(ai, s["remark"])):
        s["remark"] = ""
    return s


def lay_out(s, parts):
    """When every note, mark and silence happens."""
    t, i, notes, spans, gaps = 2.0, 0, [], [], []
    for k, (chars, mark) in enumerate(parts):
        start = t
        for j in range(len(chars)):
            n = s["notes"][i]
            octave, step = divmod(n["degree"], 5)
            notes.append(dict(n, at=t, midi=s["home"] + 12 * octave + SCALES[s["scale"]][step], phrase=k))
            i, last = i + 1, t
            t += n["wait"]
        end = max(t, last + 1.2)
        spans.append((start, end))
        if k < len(parts) - 1:
            gaps.append((end, end + s["silences"][k]))
            t = end + s["silences"][k]
    return notes, spans, gaps, max(t, last + 3.5) + 4.0


# ---------- the sound ----------
def smooth(x, a, b):
    u = np.clip((x - a) / (b - a), 0, 1)
    return u * u * (3 - 2 * u)


def bend(tone, t):
    """Semitones away from the note: 2 rises into it, 3 dips and returns, 4 falls into it."""
    if tone == 2:
        return -2 * (1 - smooth(t, .10, .42))
    if tone == 3:
        return -2 * smooth(t, .08, .34) + 2 * smooth(t, .50, .95)
    if tone == 4:
        return 2 * (1 - smooth(t, .12, .55))
    return 0 * t


def band(x, lo, hi):
    f = np.fft.rfftfreq(len(x), 1 / SR)
    g = 1 / np.sqrt((1 + (lo / np.maximum(f, 1e-6)) ** 4) * (1 + (f / hi) ** 4))
    return np.fft.irfft(np.fft.rfft(x) * g, len(x))


def pluck(rng, midi, loud, ring, tone=1, sway=True):
    n = int(SR * (ring + 1.5))
    t = np.arange(n) / SR
    f0, b = 440 * 2 ** ((midi - 69) / 12), bend(tone, t)
    if sway:
        b = b + .16 * np.sin(2 * np.pi * 4.6 * t) * np.clip((t - .9) / .8, 0, 1) * np.exp(-t / 2.4)
    phase, y = 2 * np.pi * np.cumsum(f0 * 2 ** (b / 12)) / SR, np.zeros(n)
    for k in range(1, 26):
        stiff = np.sqrt(1 + .00012 * k * k)
        if k * f0 * stiff > 11000:
            break
        amp = abs(np.sin(np.pi * k * .17)) / k ** 1.05 * (1 + .25 * rng.normal())
        y += amp * np.sin(phase * stiff * k + rng.random() * 6.28) * np.exp(
            -t * (1 + .16 * (k - 1) + .0003 * k * f0) / (ring * .40))
    y *= 1 - np.exp(-t / .0018)
    y += .30 * band(rng.normal(size=n) * np.exp(-t / .006), 900, 5200)      # nail
    y += .35 * np.sin(2 * np.pi * 128 * t) * np.exp(-t / .035)               # wood
    if tone in (2, 3, 4):                                                    # fingertip on the string
        move = np.abs(np.gradient(b, t))
        y += band(rng.normal(size=n), 1500, 4200) * move / move.max() * .022
    fade = int(.4 * SR)
    y[-fade:] *= np.linspace(1, 0, fade)
    return y * loud


def play(s, notes, gaps, length, path):
    rng = np.random.default_rng(3)
    size = int(SR * length)
    dry = np.zeros((size + SR * 4, 2))

    def add(at, y, pan=0.):
        i = int(at * SR)
        y = y[:max(0, len(dry) - i)]
        dry[i:i + len(y), 0] += y * np.cos((pan + 1) * np.pi / 4)
        dry[i:i + len(y), 1] += y * np.sin((pan + 1) * np.pi / 4)

    def harmonic(midi, loud):
        t = np.arange(int(SR * 4.5)) / SR
        w = 2 * np.pi * 440 * 2 ** ((midi - 69) / 12) * t
        return loud * (np.sin(w) + .18 * np.sin(2 * w)) * np.exp(-t / 1.5) * (1 - np.exp(-t / .004))
    for i, n in enumerate(notes):
        add(n["at"], pluck(rng, n["midi"], n["loud"], n["ring"], n["tone"]), .22 - .44 * i / len(notes))
        if n["low"]:
            add(n["at"] + .03, pluck(rng, s["home"] - 12, .5, 6, 1, False), -.1)
    add(length - 4.6, harmonic(s["home"] + 24, .11), -.3)
    t = np.arange(int(SR * 3.4)) / SR
    out = []
    for c in (0, 1):
        room = band(rng.normal(size=len(t)) * np.exp(-t / .75), 180, 4600)
        room[:int(.018 * SR)] = 0
        room /= np.sqrt((room ** 2).sum())
        m = len(dry) + len(room)
        wet = np.fft.irfft(np.fft.rfft(dry[:, c], m) * np.fft.rfft(room, m), m)[:len(dry)]
        air = band(rng.normal(size=len(dry)), 90, 900)
        out.append((dry[:, c] + .42 * wet, air / np.abs(air).max()))
    mix = np.stack([a for a, _ in out], 1)
    mix = np.tanh(mix / np.abs(mix).max() * 1.25) / np.tanh(1.25) + np.stack([b for _, b in out], 1) * .004
    mix = mix[:size]
    mix[-int(2.2 * SR):] *= np.linspace(1, 0, int(2.2 * SR))[:, None] ** 1.5
    mix[:SR // 2] *= np.linspace(0, 1, SR // 2)[:, None]
    # Bring the notes to an even level. The silences keep whatever is left in them.
    blocks = np.sqrt((mix[:size // 19200 * 19200] ** 2).reshape(-1, 19200, 2).mean((1, 2)))
    level = np.sqrt((blocks[blocks > blocks.max() * .25] ** 2).mean())
    mix = np.clip(mix * min(.135 / level, .84 / np.abs(mix).max()), -1, 1)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2), f.setsampwidth(2), f.setframerate(SR)
        f.writeframes((mix * 32767).astype("<i2").tobytes())


# ---------- the paper ----------
def noise(h, w, scale, seed, octaves=5):
    r, o, a = np.random.default_rng(seed), np.zeros((h, w), np.float32), 1
    for i in range(octaves):
        c = max(2, scale / 2 ** i)
        o += a * cv2.resize(r.random((int(h / c) + 3, int(w / c) + 3), dtype=np.float32), (w, h),
                            interpolation=cv2.INTER_CUBIC)
        a *= .5
    return (o - o.mean()) / o.std()


def paper(seed):
    p = np.ones((H, W, 3), np.float32) * np.array([231, 224, 208], np.float32)
    p += (noise(H, W, 420, seed) * 4)[..., None] * np.array([1, 1.05, 1.3], np.float32)
    p += (noise(H, W, 7, seed + 1, 2) * 2.2)[..., None]
    fibres, r = np.zeros((H, W), np.uint8), np.random.default_rng(seed + 2)
    for _ in range(143):
        x, y, a, l = r.random() * W, r.random() * H, r.random() * 6.28, (8 + r.random() * 26) * 1.4
        cv2.polylines(fibres, [np.int32([(x + np.cos(a + k * .12) * l * k / 4, y + np.sin(a + k * .12) * l * k / 4)
                                         for k in range(5)])], False, int(60 + r.random() * 120), 1, cv2.LINE_AA)
    return p - (fibres / 255 * 13)[..., None].astype(np.float32)


class Ink:
    """A mark that soaks in: it starts where the brush lands and spreads."""

    def __init__(s, mask, at, seed, left, grid, col=(24, 22, 24), spread=.75):
        xx, yy = grid
        m = cv2.remap(mask, xx + noise(H, W, 34, seed) * 1.6, yy + noise(H, W, 34, seed + 9) * 1.6, cv2.INTER_LINEAR)
        m = cv2.GaussianBlur(m, (0, 0), 1.3)
        ys, xs = np.where(m > .02)
        s.box = a, b, c, d = max(ys.min() - 16, 0), min(ys.max() + 16, H), max(xs.min() - 16, 0), min(xs.max() + 16, W)
        s.m = smooth(m[a:b, c:d], .36, .64)
        s.halo = cv2.GaussianBlur(s.m, (0, 0), 8) * .17
        arrive = ((yy[a:b, c:d] - a) / (b - a) * .62 + (xx[a:b, c:d] - c) / (d - c) * .22
                  + noise(b - a, d - c, 40, seed + 3) * .085)
        s.arrive = (arrive - arrive.min()) / (arrive.max() - arrive.min()) * spread
        s.tone = np.clip(.94 + noise(b - a, d - c, 60, seed + 4) * .035, .8, 1)
        s.at, s.left, s.end, s.col, s.dry = at, left, at + spread + 1.7, np.array(col, np.float32), False

    def paint(s, img, t):
        a, b, c, d = s.box
        k = smooth(t - s.at - s.arrive, 0, .34)
        alpha = np.maximum(s.m * s.tone * k, s.halo * np.clip((t - s.at - .25) / 1.6, 0, 1))[..., None]
        img[a:b, c:d] = img[a:b, c:d] * (1 - alpha) + s.col * alpha


def place(parts):
    """Columns of characters, right to left. The last phrase goes on the torn-off piece if it fits."""
    longest = max(len(a) for a, _ in parts)
    total = sum(len(a) for a, _ in parts)
    rows = 6 if total <= 30 else 8
    cols = [(k, a[i:i + rows]) for k, (a, _) in enumerate(parts) for i in range(0, len(a), rows)]
    tail = sum(k == len(parts) - 1 for k, _ in cols)
    split = len(parts) > 1 and tail == 1 and len(cols) <= 6
    n = len(cols)
    edge = 338 if split else 96
    pitch = min(188, (1010 - edge - 60) / max(1, n - split))
    size = min(132, pitch * .72, 880 / min(rows, longest) * .88)
    x = [980 - size * .62 - pitch * i for i in range(n)]
    if split:
        x[-1] = 168
    else:  # centre the block on the page
        shift = (x[0] + x[-1]) / 2 - (edge + 60 + 1010) / 2
        x = [v - shift for v in x]
    return cols, x, size, size * 1.14, edge, split


def film(s, parts, notes, spans, gaps, length, label, sound, out, stills=None):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    grid = xx, yy
    cols, X, size, step, edge, split = place(parts)
    poem = "".join(a for a, _ in parts)
    brush = FONTS / "brush.ttf"
    known = ImageFont.truetype(str(brush), 60)
    blank = known.getmask("\uffff").getbbox()
    has = lambda c: known.getmask(c).getbbox() not in (None, blank)
    face = str(brush if all(map(has, poem)) else FONTS / "kai.ttf")
    tear = noise(H, 8, 300, 50, 6)[:, 0] * (17 if split else 9) + noise(H, 8, 22, 51, 3)[:, 0] * 2 \
        + (np.arange(H) - H / 2) * (.045 if split else .02) + edge
    rough = noise(H, W, 9, 81, 3) * 1.8

    def piece(img, dist):
        rim = ((1 - smooth(dist + rough * 2, 6, 17)) * smooth(dist + rough, -1.5, 1.5) * .75)[..., None]
        return (img * (1 - rim) + np.array([247, 243, 234]) * rim).astype(np.float32), \
            smooth(dist + rough, -1.5, 1.5).astype(np.float32)
    right, right_a = piece(paper(211), xx - tear[:, None])
    left, left_a = piece(paper(331) * np.array([.985, .98, .97], np.float32), tear[:, None] - xx)
    dark = (np.array([20, 18, 21]) + noise(H, W, 60, 90)[..., None] * 2).astype(np.float32)

    def glyph(ch, cx, cy, px):
        im = Image.new("L", (W, H))
        ImageDraw.Draw(im).text((cx, cy), ch, font=ImageFont.truetype(face if ch not in "？！" else str(brush), int(px)), fill=255, anchor="mm")
        return np.asarray(im, np.float32) / 255

    def dot(cx, cy, r, line=-1):
        m = np.zeros((H, W), np.float32)
        cv2.circle(m, (int(cx), int(cy)), int(r), 1, line, cv2.LINE_AA)
        return m
    top, marks, i, moon, used = 190 + size / 2, [], 0, None, {}
    for c, (k, chars) in enumerate(cols):
        torn = split and c == len(cols) - 1
        for r, ch in enumerate(chars):
            y = top + r * step
            marks.append(Ink(glyph(ch, X[c], y, size), notes[i]["at"] - .05, 400 + i * 13, torn, grid))
            if ch == "月":
                moon = (X[c], y, notes[i]["at"], torn)
            i += 1
        used[c] = len(chars)
        mark = parts[k][1]
        if mark and (c + 1 == len(cols) or cols[c + 1][0] != k):
            at, y = notes[i - 1]["at"] + .55, top + len(chars) * step
            if mark in "？?！!":
                marks.append(Ink(glyph("？" if mark in "？?" else "！", X[c], y - size * .1, size * .78), at,
                                 790 + c, torn, grid, spread=.4))
                used[c] += 1
            elif mark in "，,；：":
                tick = dot(X[c] + size * .3, y - size * .44, size * .07)
                cv2.line(tick, (int(X[c] + size * .34), int(y - size * .42)), (int(X[c] + size * .24), int(y - size * .24)),
                         1, max(2, int(size * .045)), cv2.LINE_AA)
                marks.append(Ink(tick, at, 790 + c, torn, grid, spread=.15))
            else:
                marks.append(Ink(dot(X[c] + size * .32, y - size * .42, size * .083, max(2, int(size * .03))), at,
                                 790 + c, torn, grid, spread=.15))
    # One drop of red, in the longest silence, where the page is emptiest.
    if gaps:
        a, b = max(gaps, key=lambda g: g[1] - g[0])
        c = min(range(len(cols) - split), key=lambda c: used[c])
        if top + (used[c] + 1) * step < 1090:
            marks.append(Ink(dot(X[c], top + (used[c] + .6) * step, max(9, size * .11)), a + (b - a) * .45, 820,
                             False, grid, (168, 30, 28), .18))
    glow = None if moon is None else cv2.GaussianBlur(
        (np.hypot(xx - moon[0], yy - moon[1]) < size * .97).astype(np.float32), (0, 0), 7)[..., None]

    font, small = (ImageFont.truetype(str(FONTS / "garamond.ttf"), n) for n in (45, 36))
    tx = edge + 92

    def words(lines, f):
        im = Image.new("L", (W, H))
        for n, l in enumerate(lines):
            ImageDraw.Draw(im).text((tx, 1175 + n * 54), l, font=f, fill=255)
        return np.asarray(im, np.float32)[1160:1330, :, None] / 255

    def wrap(text):
        lines = [""]
        for w in text.split():
            if lines[-1] and font.getlength(lines[-1] + " " + w) > 1010 - tx:
                lines.append("")
            lines[-1] = (lines[-1] + " " + w).strip()
        return lines[:3]
    english = [(words(wrap(l), font), a + .3, b + (.9 if n < len(parts) - 1 else 1.4))
               for n, (l, (a, b)) in enumerate(zip(s["lines"], spans))]
    last = english[-1][2] + .3
    english.append((words([label, "@canjufragment"], small), last, length + 9))
    widen = [w / max(1, len(gaps)) * (.5 + n) * 2 / max(1, len(gaps)) for n, w in enumerate([50] * len(gaps))]
    base = {False: right, True: left}

    def frame(t):
        ease = lambda a, b: float(smooth(t, a, b))
        for m in marks:
            if not m.dry and t >= m.end:
                m.paint(base[m.left], m.end + 9)
                m.dry = True
        now = dict(base)
        for side in (False, True):
            wet = [m for m in marks if m.left == side and not m.dry and t >= m.at]
            if wet:
                now[side] = now[side].copy()
                for m in wet:
                    m.paint(now[side], t)
        if moon and t > moon[2]:
            now[moon[3]] = now[moon[3]] * (1 + .075 * ease(moon[2], moon[2] + 3.4) * glow)
        gap = 8 * ease(length - 5, length - 1) + sum(w * ease(a, b) for w, (a, b) in zip(widen, gaps))
        A = np.float32([[1, 0, -gap], [0, 1, 0]])
        move = lambda im: cv2.warpAffine(im, A, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        la, ra = move(left_a)[..., None], right_a[..., None]
        o = dark * (1 - la) + move(now[True].astype(np.float32)) * la
        o = o * (1 - ra) + now[False] * ra
        for w, a, b in english:
            k = ease(a, a + .9) * (1 - ease(b - .6, b)) * .8
            if k > 0:
                o[1160:1330] = o[1160:1330] * (1 - w * k) + np.array([52, 47, 46], np.float32) * w * k
        return np.clip(o * ease(0, 1) * (1 - ease(length - 1.1, length - .1)), 0, 255).astype(np.uint8)
    if stills:
        return [frame(t) for t in stills]
    tmp = out.with_suffix(".part.mp4")
    p = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(sound), "-c:v", "libx264", "-crf", "17",
                          "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags",
                          "+faststart", "-shortest", str(tmp)], stdin=subprocess.PIPE)
    total = int(length * FPS)
    for n in range(total):
        p.stdin.write(frame(n / FPS).tobytes())
        if n % 90 == 0:
            print(f"\rDrawing {n * 100 // total}%", end="", flush=True)
    p.stdin.close()
    if p.wait():
        raise agent.SetupError("The film could not be written.")
    os.replace(tmp, out)
    print("\rDrawing 100%")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("number", type=int, help="which fragment")
    p.add_argument("--again", action="store_true", help="compose a new tune instead of using the saved one")
    a = p.parse_args()
    try:
        agent.load_env()
        if not (HERE / "live.db").exists():
            raise agent.SetupError("No live poems yet.")
        poem, english = fragment(agent.Memory(HERE / "live.db"), a.number)
        parts = phrases(poem)
        folder = HERE / "songs"
        folder.mkdir(exist_ok=True)
        label = f"fragment {a.number:03d}"
        out = folder / f"{label.replace(' ', '-')}.mp4"
        saved = out.with_suffix(".json")
        old = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else None
        if old and not a.again:
            s = old
        else:
            print("Composing...", flush=True)
            s = compose(agent.client(), poem, english, parts, old and old["notes"])
            s["composer"] = agent.cfg("CURATOR_MODEL", "gpt-6.3-astra")
            saved.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
        notes, spans, gaps, length = lay_out(s, parts)
        print(f"{poem}\n\n{len(notes)} notes in the {s['scale']} scale, {length:.0f} seconds, by {s['composer']}")
        sound = out.with_suffix(".wav")
        play(s, notes, gaps, length, sound)
        film(s, parts, notes, spans, gaps, length, label, sound, out)
        sound.unlink()
        print(f"\nSaved songs/{out.name}" + (f"\n\nIt said:\n{s['remark']}" if s["remark"] else ""))
    except agent.SetupError as e:
        sys.exit(f"\n{e}")
    except KeyboardInterrupt:
        sys.exit("\nStopped.")


if __name__ == "__main__":
    main()
