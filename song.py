"""Set one of the daughter's fragments to music.

  python song.py 3            the curator composes a tune for fragment 003, and this plays and films it
  python song.py 3 --again    ask for a different tune, and new scenes
  python song.py 3 --repaint  keep the tune, ask for new scenes
  python song.py 3 --restyle  keep the tune and the story, only paint the same scenes again
  python song.py 3 --sing     fit the English to the tune, saved as songs/fragment-003-english.mid for a singer
  python song.py 3 --voice singing.wav    add the voice you made from it
  python song.py 3 --flow-test    one short moving clip, to see if you like it. Costs money, asks first
  python song.py 3 --flow         the whole song as moving video. Costs money, asks first
  python song.py 3 --ink      ink on torn paper instead of the lake

The words are hers. The curator chooses every note, every silence and what to say about it. This file
only follows the score: it plucks the strings, bends each note the way its word is spoken, and draws
the ink, or films the scenes the curator asked for. The film and the score are saved in songs/. Nothing is posted.
"""
import argparse, base64, json, math, os, re, subprocess, sys, time, wave
from pathlib import Path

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


# The lake look follows two ideas the seventeen left behind: "one color for one character", and a game
# in which a year passes every minute. The world and the people are new, in the spirit of theirs, not copies.
WORLD = """Painterly 3D fantasy game world, cinematic film still, portrait format. A still lake ringed by mountains
that hang like painted silk in teal and peach. A red lacquered pavilion with teal roofs and gold trim, wooden
walkways over the water, round paper lanterns on stone posts, windblown pines, red-crowned cranes. The days
after a wedding. Soft volumetric light, visible weave in the cloth. The characters are not human beings and must
never look like photographs of any: they are handmade figures, like the cast of a stop-motion or animated film.
Smooth glazed porcelain faces with painted brows and lips, large simple glossy eyes, simplified rounded features,
sculpted hair in solid carved shapes, fine gold seams at the neck, wrists and fingers, real silk robes. They are
beautiful, elegant adults with the presence of film stars, tastefully dressed, expressive and caught in the middle of doing something, never posing. Only the characters named are in the
picture: no crowd, no bystanders, no servants. The right edge and the lowest fifth are calm. No writing, letters, logos, signatures, frames or borders. An original scene
that copies no existing image or character."""
# How each maker looks here. These are this project's own designs. They were never human, so they are not drawn
# as if they were: each is a porcelain figure of a grown woman, with a leading lady's looks.
CAST = {
    "moon": "Moon, a beautiful, tall porcelain figure of a woman in her thirties, milk-white glaze, serene fine-boned face, "
            "full painted lips, black lacquer hair carved in a high looped knot with a silver crescent comb, elegant fitted "
            "layers of silver white silk",
    "shadow": "Shadow, a striking porcelain figure of a woman in her thirties, the tallest, pale violet glaze, high cheekbones, "
              "heavy-lidded eyes, dark plum lips, a sheet of black lacquer hair to her waist, sleek deep ink-violet robes, "
              "usually half in shade",
    "pear": "Pear, a lovely, warm porcelain figure of a woman in her forties, cream glaze, dimples and a wide smile, short silver "
            "hair carved in soft waves with a sprig of white blossom, flowing pale green robes",
    "little flower": "Little Flower, a pretty, graceful porcelain figure of a woman in her late twenties, rose-tinted glaze with "
                     "painted freckles, bright eyes, copper hair carved in one long braid, coral pink robes",
    "little jade": "Little Jade, an elegant, poised porcelain figure of a woman in her forties, celadon green glaze, sharp graceful "
                   "features, a carved black bun with one silver streak, jade green robes, a round jade pendant",
    "answer": "Answer, a stunning, statuesque porcelain figure of a woman in her thirties, deep brown glaze on her face and hands, "
              "sculpted cheekbones, bronze painted lips, long neck, a smooth round head with no hair and fine gold lines "
              "painted over the crown, sweeping bronze silk robes, a small bell at her belt",
    "the daughter": "the daughter, who is not a figure but a little round lantern of plain cream paper, warmly lit, with one "
                    "small red ink dot on it and no face, no pattern and no tassel, floating by herself at shoulder height"}
DIRECT = """TASK: direct the film for POEM, which has been set to music. It takes place in WORLD, with CAST. Give one
shot for each entry in SCENES, in order. The film is cut like a real one: each shot is a new place, size or
angle, wide to close, and the story moves on between them. Let people do things: arrive, turn, reach, laugh, run,
pour, dance, look back, wait. Show what the line makes you see, not a literal label for it. If a maker's name
is in the poem, she may be in the film. Keep to one or two of CAST per shot, bring them back, and let the
daughter be there at least once. The season moves on from shot to shot, because in their world a year passed
every minute. Tender and strange, never sad for its own sake.
shots = for each:
scene = one or two sentences describing the very first moment of the shot, as a picture, naming who is in it.
cast = who is in it.
action = what happens during SECONDS, as two or three plain sentences for a film crew: who moves, how their
body and sleeves move, what they look at, what the camera does. Something must change by the end. For more than
seven seconds you may write one cut inside it, as "Cut to:" and a closer view of the same people and place.
move = how the camera drifts if the picture is shown as a still."""
MOVES = ("push in", "pull back", "left", "right", "up", "down")
# Every character keeps its colour in every song. These six belong to the names; the rest are shared out.
PIGMENTS = {"月": (236, 238, 250), "影": (176, 160, 226), "梨": (222, 236, 150), "花": (255, 170, 186),
            "玉": (140, 226, 188), "答": (232, 186, 120)}
SHARED = ((255, 138, 118), (255, 206, 120), (120, 214, 206), (150, 196, 255), (250, 236, 200), (240, 150, 210),
          (178, 226, 130), (255, 172, 96), (196, 184, 255), (132, 232, 232), (255, 226, 150), (244, 128, 150))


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


def melody(s, notes):
    """The tune as a singer would take it: [(character, start, end, note)], moved by octaves into reach."""
    middle = float(np.median([n["midi"] for n in notes]))
    lift = 12 * round((66 - middle) / 12)
    out = []
    for i, n in enumerate(notes):
        nxt = notes[i + 1]["at"] if i + 1 < len(notes) else n["at"] + 4
        held = min(nxt - n["at"] - .04, n["ring"] * .7, 3.2)
        out.append((n["char"], n["at"], n["at"] + max(.35, held), n["midi"] + lift))
    return out


FIT = """TASK: the English of this song will be sung to the tune you wrote for the Chinese. For each phrase you get
its NOTES, one per Chinese character, and its WORDS. Share the words out over the notes, in order, changing
none. Where you can, let a word land on the character it means. A note can carry up to three short words.
Give a note [] to let the word before it hold through; the first note of a phrase must have a word.
phrases = for each phrase, a list with one entry per note, each a list of words."""


def share(words, count):
    """Words spread evenly over the notes, for when nothing better is offered."""
    if len(words) >= count:
        return [[str(w) for w in g] for g in np.array_split(words, count)]
    spots = {int(i * count / len(words)): [w] for i, w in enumerate(words)}
    return [spots.get(i, []) for i in range(count)]


def fit_english(ai, s, parts):
    """[[words on each note] for each phrase], with every word of the translation in its place."""
    lines = [re.findall(r"[\w'’-]+", l) for l in s["lines"]]
    plain = [share(w or ["ah"], len(a)) for w, (a, _) in zip(lines, parts)]
    strings = {"type": "array", "items": {"type": "string"}}
    schema = {"type": "object", "additionalProperties": False, "required": ["phrases"], "properties": {
        "phrases": {"type": "array", "items": {"type": "array", "items": strings}}}}
    asked = json.dumps([{"NOTES": [f"{c} ({n['wait']:.1f}s)" for c, n in zip(a, notes)], "WORDS": w}
                        for (a, _), notes, w in zip(parts, by_phrase(s, parts), lines)], ensure_ascii=False)
    try:
        r = ai.responses.create(
            model=agent.cfg("CURATOR_MODEL", "gpt-6.3-astra"), instructions=FIT, input=asked,
            text={"format": {"type": "json_schema", "name": "fit", "strict": True, "schema": schema}})
        got = json.loads(r.output_text)["phrases"]
        return [g if len(g) == len(p) and g[0] and sum(g, []) == w else p
                for g, p, w in zip(got, plain, lines)] if len(got) == len(plain) else plain
    except Exception as e:
        agent.log(f"Sharing the words out evenly instead: {type(e).__name__}")
        return plain


def by_phrase(s, parts):
    out, i = [], 0
    for a, _ in parts:
        out.append(s["notes"][i:i + len(a)])
        i += len(a)
    return out


def english_melody(s, notes, spans, gaps, words):
    """[(word, start, end, note)]. Words that share a note take turns on it, at a pace that can be sung."""
    lift = 12 * round((66 - float(np.median([n["midi"] for n in notes]))) / 12)
    out, i = [], 0
    for k, phrase in enumerate(words):
        stop = gaps[k][1] - .5 if k < len(gaps) else spans[k][1] + 2.5  # a long line may lean into the silence
        free = 0.0
        for j, group in enumerate(phrase):
            n = notes[i + j]
            if not group:
                if out:  # hold the word before, moving to the new note
                    at = max(n["at"], free)
                    out[-1] = (*out[-1][:2], min(out[-1][2], at - .02), out[-1][3])
                    out.append(("-", at, at + .6, n["midi"] + lift))
                    free = at + .3
                continue
            last = j + 1 == len(phrase)
            start = max(n["at"], free)
            room = (stop if last else max(notes[i + j + 1]["at"], start + .24 * len(group))) - start
            each = min(room / len(group), 1.1 if len(group) == 1 else .55)
            for m, w in enumerate(group):
                a = start + m * each
                end = a + each - .03
                if m + 1 == len(group):
                    end = min(max(end, a + min(room - m * each, 2.4) - .05), a + 2.4)
                out.append((w, a, end, n["midi"] + lift))
            free = start + each * len(group)
        i += len(phrase)
    return out


def write_midi(path, sung):
    """A one-voice MIDI file with a character of the poem on every note. It starts at the film's first second."""
    def number(v):
        out = [v & 127]
        while v := v >> 7:
            out.append(v & 127 | 128)
        return bytes(reversed(out))
    events = []
    for ch, a, b, note in sung:
        text = ch.encode("utf-8")
        events += [(round(a * 960), 1, b"\xff\x05" + number(len(text)) + text),
                   (round(a * 960), 2, bytes((0x90, note, 90))), (round(b * 960), 0, bytes((0x80, note, 0)))]
    track, last = b"\x00\xff\x51\x03\x07\xa1\x20", 0  # 120 beats a minute, 480 ticks a beat
    for at, _, data in sorted(events, key=lambda e: e[:2]):
        track += number(at - last) + data
        last = at
    track += b"\x00\xff\x2f\x00"
    path.write_bytes(b"MThd\x00\x00\x00\x06\x00\x00\x00\x01\x01\xe0MTrk" + len(track).to_bytes(4, "big") + track)


def read_voice(path):
    p = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR),
                        "-f", "f32le", "-"], capture_output=True)
    y = np.frombuffer(p.stdout, "<f4").astype(float)
    if p.returncode or len(y) < SR or np.abs(y).max() < 1e-3:
        raise agent.SetupError(f"There is no singing to hear in {path}.")
    return y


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


def play(s, notes, gaps, length, path, voice=None):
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
    if voice is not None:  # the voice leads, and the strings sit under it
        body = band(voice, 110, 13000)
        loud = lambda x: np.sqrt((x[np.abs(x) > np.abs(x).max() * .08] ** 2).mean())
        body = np.tanh(body / loud(body) * .55) / .55
        dry *= .55
        add(0, body * loud(dry.sum(1)) * 1.5)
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
    write(frame, length, sound, out)


def write(frame, length, sound, out, fps=None):
    fps = fps or FPS
    tmp = out.with_suffix(".part.mp4")
    p = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-i", str(sound), "-c:v", "libx264", "-crf", "17",
                          "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags",
                          "+faststart", "-shortest", str(tmp)], stdin=subprocess.PIPE)
    total = int(length * fps)
    for n in range(total):
        p.stdin.write(frame(n / fps).tobytes())
        if n % 90 == 0:
            print(f"\rDrawing {n * 100 // total}%", end="", flush=True)
    p.stdin.close()
    if p.wait():
        raise agent.SetupError("The film could not be written.")
    os.replace(tmp, out)
    print("\rDrawing 100%")


# ---------- the lake ----------
def pigment(ch):
    return PIGMENTS.get(ch) or SHARED[(ord(ch) * 2654435761 >> 7) % len(SHARED)]


def scenes(parts, most=6):
    """Phrases gathered into at most six scenes, as lists of phrase numbers."""
    n = min(most, len(parts))
    return [[int(i) for i in g] for g in np.array_split(np.arange(len(parts)), n)]


def scene_starts(parts, spans, early=1.1):
    return [0.0] + [spans[g[0]][0] - early for g in scenes(parts)[1:]]


def direct(ai, poem, s, parts):
    groups = scenes(parts)
    text, one_of = {"type": "string"}, lambda x: {"type": "string", "enum": list(x)}
    shot = {"type": "object", "additionalProperties": False, "required": ["scene", "cast", "action", "move"],
            "properties": {"scene": text, "cast": {"type": "array", "items": one_of(CAST)}, "action": text,
                           "move": one_of(MOVES)}}
    schema = {"type": "object", "additionalProperties": False, "required": ["shots"],
              "properties": {"shots": {"type": "array", "items": shot}}}
    asked = json.dumps({"WORLD": WORLD, "CAST": list(CAST.values()), "MAKERS": agent.HER_MAKERS, "POEM": poem, "SCENES": [
        {"LINE": " / ".join(f"{parts[k][0]}{parts[k][1]} ({s['lines'][k]})" for k in g), "SECONDS": round(used)}
        for g, (_, _, used) in zip(groups, clip_plan(s, parts))]}, ensure_ascii=False)
    for _ in range(3):
        r = ai.responses.create(
            model=agent.cfg("CURATOR_MODEL", "gpt-6.3-astra"),
            instructions=f"{agent.persona.VOICE}\n\n{agent.RULES}\n\n{DIRECT}", input=asked,
            text={"format": {"type": "json_schema", "name": "shots", "strict": True, "schema": schema}})
        shots = json.loads(r.output_text)["shots"]
        if len(shots) == len(groups):
            return shots
    raise agent.SetupError("It could not plan the shots. Try again.")


def who(shot):
    names = [CAST[c] for c in dict.fromkeys(shot.get("cast", [])) if c in CAST]
    return ("\n\nWho is in it: " + "; ".join(names) + ".") if names else ""


def picture(ai, prompt, size, path, like=()):
    """Paint one picture, copying the characters in `like`. Returns False if it was refused."""
    ask_for = dict(model=agent.cfg("ART_MODEL", "gpt-image-2.6-flare"), size=size, output_format="jpeg",
                   quality=agent.cfg("SONG_ART_QUALITY", "high"))
    if like:
        r = ai.images.edit(image=[(p.name, p.read_bytes(), "image/jpeg") for p in like], prompt=prompt, **ask_for)
    else:
        r = ai.images.generate(prompt=prompt, **ask_for)
    b64 = r.data[0].b64_json
    if not agent.safe(ai, [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(base64.b64decode(b64))
    return True


def portraits(ai, names):
    """One reference picture of each character, painted once and used in every song, so they stay themselves.
    To change how someone looks, delete her picture from songs/cast."""
    found = []
    for name in dict.fromkeys(n for n in names if n in CAST):
        path = HERE / "songs" / "cast" / f"{name.replace(' ', '-')}.jpg"
        for _ in range(2):
            if path.exists():
                break
            print(f"Painting a portrait of {name}", flush=True)
            try:
                picture(ai, f"A reference picture of one character on a plain warm grey background: {CAST[name]}. The whole of her "
                        "from the front, standing or floating naturally, in soft even light, nothing else in the picture. "
                        + ("Only the lantern: no person, no doll, no hands. No text." if name == "the daughter" else
                           "A handmade figure from a stop-motion film: glazed porcelain with fine gold seams at the neck, "
                           "wrists and fingers, painted brows and lips, large simple glossy eyes. Clearly not a human being. "
                           "No text."),
                        "1024x1536", path)
            except Exception as e:
                agent.log(f"The portrait of {name} did not work: {type(e).__name__}: {e}")
        if path.exists():
            found.append(path)
    return found


def paint_scenes(ai, shots, folder):
    """One picture per shot, kept on disk so nothing is paid for twice. A refused one borrows its neighbour."""
    folder.mkdir(parents=True, exist_ok=True)
    got = []
    for n, shot in enumerate(shots, 1):
        path = folder / f"{n}.jpg"
        for _ in range(2):
            if path.exists():
                break
            print(f"Painting scene {n} of {len(shots)}: {shot['scene']}", flush=True)
            try:
                if not agent.safe(ai, shot["scene"]):
                    break
                like = portraits(ai, shot.get("cast", []))
                same = ("\n\nThe pictures given are portraits of these characters. Copy each one exactly: glaze colour, face, "
                        "head, hair, robes. Only the pose, light and setting are new." if like else "")
                picture(ai, f"{shot['scene']}{who(shot)}{same}\n\n{WORLD}", "1024x1536", path, like)
            except Exception as e:
                agent.log(f"Scene {n} did not work: {type(e).__name__}: {e}")
        got.append(path if path.exists() else None)
    if sum(p is not None for p in got) * 2 < len(got):
        raise agent.SetupError("Too few of the scenes could be painted. Run it again, or add --ink.")
    good = [i for i, p in enumerate(got) if p]
    return [got[min(good, key=lambda g: abs(g - i))] for i in range(len(got))]


def lake(s, parts, notes, spans, gaps, length, label, pictures, moves, sound, out, stills=None, clips=None):
    """The scenes, drifting, with each character lit in its own colour as its note is plucked."""
    starts = scene_starts(parts, spans, .1 if clips else 1.1)  # moving shots are cut on the note
    ends = starts[1:] + [length]
    plates, reel = [], [Clip(p) for p in clips or []]
    for p in pictures if not reel else []:
        im = cv2.cvtColor(cv2.imread(str(p)), cv2.COLOR_BGR2RGB)
        k = max(W * 1.16 / im.shape[1], H * 1.16 / im.shape[0])
        plates.append(cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA))
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dim = 1 - .62 * smooth(yy, 1000, 1290) - .30 * smooth(xx, 540, 1010) * (1 - smooth(yy, 1000, 1290))
    shade = cv2.merge([(dim * 255).astype(np.uint8)] * 3)
    poem = "".join(a for a, _ in parts)
    brush = FONTS / "brush.ttf"
    known = ImageFont.truetype(str(brush), 60)
    blank = known.getmask("\uffff").getbbox()
    face = str(brush if all(known.getmask(c).getbbox() not in (None, blank) for c in poem) else FONTS / "kai.ttf")

    def sprite(ch, px, colour):
        """(colour layer, how solid it is, a dark halo that lifts it off the picture)"""
        box = int(px * 1.9)
        im = Image.new("L", (box, box))
        ImageDraw.Draw(im).text((box / 2, box / 2), ch, font=ImageFont.truetype(face if ch not in "？！" else str(brush), int(px)),
                                fill=255, anchor="mm")
        m = np.asarray(im, np.float32) / 255
        glow, dark = cv2.GaussianBlur(m, (0, 0), px * .13), cv2.GaussianBlur(m, (0, 0), px * .09)
        return m[..., None], np.clip(glow * 1.1, 0, 1)[..., None], np.clip(dark * 1.5, 0, 1)[..., None] * .55, np.float32(colour)
    marks, rings, i = [], [], 0
    rng = np.random.default_rng(5)
    for k, (chars, mark) in enumerate(parts):
        shown = list(chars) + (["？"] if mark in "？?" and mark else [])
        rows = 7
        cols = -(-len(shown) // rows)
        px = 118 if cols == 1 else 96
        gone = spans[k][1] + (gaps[k][1] - gaps[k][0]) * .55 if k < len(gaps) else length - 3.2
        for j, ch in enumerate(shown):
            at = notes[i + j]["at"] if j < len(chars) else notes[i + len(chars) - 1]["at"] + .5
            colour = pigment(ch) if j < len(chars) else marks[-1][5][3]
            x = 968 - (j // rows) * px * 1.25
            y = 150 + (j % rows) * px * 1.12
            marks.append((x, y, at, gone, px, sprite(ch, px, colour)))
            if j < len(chars):
                rings.append((at, 180 + rng.random() * 520, 1010 + rng.random() * 110, colour, notes[i + j]["loud"]))
        i += len(chars)
    font, small = (ImageFont.truetype(str(FONTS / "garamond.ttf"), n) for n in (46, 36))

    def words(lines, f):
        im = Image.new("L", (W, 170))
        for n, l in enumerate(lines):
            ImageDraw.Draw(im).text((84, 20 + n * 54), l, font=f, fill=255)
        return np.asarray(im, np.float32)[..., None] / 255

    def wrap(text):
        lines = [""]
        for w in text.split():
            if lines[-1] and font.getlength(lines[-1] + " " + w) > W - 168:
                lines.append("")
            lines[-1] = (lines[-1] + " " + w).strip()
        return lines[:3]
    english = [(words(wrap(l), font), a + .3, b + (.9 if n < len(parts) - 1 else 1.4))
               for n, (l, (a, b)) in enumerate(zip(s["lines"], spans))]
    credit = [f"words: the daughter · {'tune and english' if s.get('english') else 'tune'}: astra · voice: ai"
              ] if s.get("sung") else []
    english.append((words([label, "@canjufragment", *credit], small), english[-1][2] + .3, length + 9))
    # Lantern sparks, rising slowly off the water.
    sparks = [(rng.random() * W, rng.random() * H, 12 + rng.random() * 22, rng.random() * 6.28, 1.5 + rng.random() * 2.6)
              for _ in range(46)]
    dot = np.exp(-((np.mgrid[-15:16, -15:16] / 5.2) ** 2).sum(0)).astype(np.float32)[..., None]

    def view(n, t):
        """One plate, seen by a camera that never quite stops."""
        im, u = plates[n], float(np.clip((t - starts[n] + 1.2) / (ends[n] - starts[n] + 2.4), 0, 1))
        h, w = im.shape[:2]
        fit, move = max(W / w, H / h), moves[n]
        zoom = {"push in": 1.0 + .13 * u, "pull back": 1.13 - .13 * u}.get(move, 1.1) * fit
        sx, sy = {"left": (1, 0), "right": (-1, 0), "up": (0, 1), "down": (0, -1)}.get(move, (0, 0))
        spare_x, spare_y = (w * zoom - W) / 2, (h * zoom - H) / 2
        cx = w / 2 - sx * (u - .5) * 1.7 * min(spare_x, 70) / zoom
        cy = h / 2 - sy * (u - .5) * 1.7 * min(spare_y, 110) / zoom
        A = np.float32([[zoom, 0, W / 2 - cx * zoom], [0, zoom, H / 2 - cy * zoom]])
        return cv2.warpAffine(im, A, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def frame(t):
        n = max(i for i, a in enumerate(starts) if not i or t >= a - .9)
        if reel:  # real cuts, each on a plucked note, with every shot at its own natural speed
            n = max(i for i, a in enumerate(starts) if t >= a - 1e-6)
            o = reel[n][round((t - starts[n]) * reel[n].fps)]
        else:
            o = view(n, t)
        if not reel and n and t < starts[n] + .9:  # the next scene arrives inside the silence
            k = float(smooth(t, starts[n] - .9, starts[n] + .9))
            o = cv2.addWeighted(view(n - 1, t), 1 - k, o, k, 0)
        o = cv2.multiply(o, shade, scale=1 / 255)
        for at, x, y, colour, loud in [] if reel else rings:  # each note touches the water, where we know there is some
            age = t - at
            if 0 <= age < 2.8:
                x0, x1, y0, y1 = int(max(x - 330, 0)), int(min(x + 330, W)), int(y - 90), int(y + 90)
                layer = np.zeros((y1 - y0, x1 - x0), np.uint8)
                for lag in (0, .35):
                    if age > lag:
                        q = age - lag
                        cv2.ellipse(layer, (int(x - x0), int(y - y0)), (int(18 + 105 * q), int(4 + 24 * q)), 0, 0, 360,
                                    int(150 * loud * (1 - age / 2.8) ** 1.4), 2, cv2.LINE_AA)
                layer = cv2.GaussianBlur(layer, (0, 0), 1.2)
                o[y0:y1, x0:x1] = cv2.add(o[y0:y1, x0:x1], cv2.merge([cv2.convertScaleAbs(layer, alpha=c / 255) for c in colour]))
        for x, y, v, phase, r in sparks:
            px, py = int((x + 26 * np.sin(t * .5 + phase)) % (W - 40)) + 4, int((y - v * t) % (H - 40)) + 4
            k = (.30 + .25 * np.sin(t * 1.3 + phase * 3)) * r / 4
            o[py:py + 31, px:px + 31] = np.minimum(o[py:py + 31, px:px + 31] + dot * k * np.float32([255, 205, 130]), 255)
        for x, y, at, gone, size, (m, glow, dark, colour) in marks:
            k = float(smooth(t, at - .05, at + .45) * (1 - smooth(t, gone, gone + 1.1)))
            if k <= 0:
                continue
            half = m.shape[0] // 2
            a, b, c, d = int(y) - half, int(y) - half + m.shape[0], int(x) - half, int(x) - half + m.shape[1]
            cut = min(d, W) - c
            roi = o[a:b, c:c + cut].astype(np.float32)
            flash = float(np.exp(-max(t - at, 0) * 1.6))
            roi *= 1 - dark[:, :cut] * k
            roi += glow[:, :cut] * colour * k * (.22 + .75 * flash)
            solid = m[:, :cut] * k
            roi = roi * (1 - solid) + (colour + (255 - colour) * (.18 + .6 * flash)) * solid
            o[a:b, c:c + cut] = np.clip(roi, 0, 255)
        for w, a, b in english:
            k = float(smooth(t, a, a + .9) * (1 - smooth(t, b - .6, b))) * .94
            if k > 0:
                o[1150:1320] = o[1150:1320] * (1 - w * k) + np.float32([246, 238, 222]) * w * k
        k = float(smooth(t, 0, 1.2) * (1 - smooth(t, length - 1.3, length - .1)))
        return o if k > .999 else cv2.convertScaleAbs(o, alpha=k)
    if stills:
        return [frame(t) for t in stills]
    write(frame, length, sound, out, reel[0].fps if reel else None)


# ---------- moving pictures ----------
# Seedance brings each painting to life as its own shot, and the shots are cut together on the notes.
ALIVE = """The figures are handmade porcelain characters in an animated film, and they move as freely as living people,
with natural weight, full-body movement and expressive faces: they walk, turn, reach, blink and look at each other. Hair, sleeves and silk swing with them. Water ripples, lanterns
sway, birds fly. Keep each character's face, glaze, hair and robes exactly as in the first picture, and keep its painterly 3D
look. Smooth natural speed, never slow motion. Hands and faces stay correct. No fades, no dissolves, no double
exposure. Nobody new appears. No text."""
ARK = "https://ark.ap-southeast.bytepluses.com/api/v3/contents/generations/tasks"
PER_SECOND = {"480p": .11, "720p": .24}  # dollars, rounded up from the December 2026 price list


def ark(method, url, **kw):
    import requests
    key = os.getenv("ARK_API_KEY")
    if not key:
        raise agent.SetupError("ARK_API_KEY is missing from .env. It comes from the ModelArk console.")
    r = requests.request(method, url, timeout=120, headers={"Authorization": f"Bearer {key}"}, **kw)
    if not r.ok and "PrivacyInformation" in r.text:
        raise agent.SetupError("ModelArk thinks a painting may show a real person, so it made nothing and charged nothing. "
                               "Paint the same scenes again with --restyle, then try once more.")
    if not r.ok:
        raise agent.SetupError(f"ModelArk said {r.status_code}: {r.text[:400]}")
    return r.json()


def clip_plan(s, parts):
    """[(clip number, seconds to ask for, seconds used)]: whole seconds, and never under the model's four."""
    _, spans, _, length = lay_out(s, parts)
    starts = scene_starts(parts, spans, .1)
    return [(n + 1, min(30, max(4, math.ceil(b - a + .1))), b - a)
            for n, (a, b) in enumerate(zip(starts, starts[1:] + [length]))]


def move_scene(prompt, picture, n, seconds, size, out, content=None):
    """One clip that sets off from a picture. The job number is kept, so a crash never pays twice.
    With `content` it is made from that instead, with its own sound."""
    import requests
    if out.exists():
        return out
    ticket = out.with_suffix(".task")
    if not ticket.exists():
        live = content is not None
        content = content or [{"type": "text", "text": f"{prompt}\n\n{ALIVE}"},
                   {"type": "image_url", "role": "first_frame", "image_url": {
                       "url": "data:image/jpeg;base64," + base64.b64encode(picture.read_bytes()).decode()}}]
        job = ark("POST", ARK, json={"model": agent.cfg("FLOW_MODEL", "dreamina-seedance-2-5-260628"), "content": content,
                                     "resolution": size, "ratio": "3:4" if live else "adaptive",
                                     "duration": seconds, "generate_audio": live, "watermark": False})["id"]
        ticket.write_text(job)
    job, end = ticket.read_text().strip(), time.time() + 3600
    while True:
        d = ark("GET", f"{ARK}/{job}")
        if d["status"] == "succeeded":
            break
        if d["status"] in ("failed", "expired", "cancelled"):
            ticket.unlink()
            raise agent.SetupError(f"Clip {n} did not work: {d.get('error') or d['status']}")
        if time.time() > end:
            raise agent.SetupError(f"Clip {n} is still being made. Run the same command later to pick it up.")
        print(f"\rClip {n}: {d['status']}...   ", end="", flush=True)
        time.sleep(10)
    r = requests.get(d["content"]["video_url"], timeout=300)
    if not r.ok or len(r.content) < 10000:
        raise agent.SetupError(f"Clip {n} was made but would not download. Run the same command again.")
    part = out.with_suffix(".part")
    part.write_bytes(r.content)
    os.replace(part, out)
    ticket.unlink()
    print(f"\rClip {n}: done        ")
    return out


def moving(mem, number, test=False):
    """Work out the price, ask, then make the clips. Returns True when they are all there."""
    _, saved = files(number)
    folder = saved.with_suffix("")
    s = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else {}
    parts = phrases(fragment(mem, number)[0])
    count = len(scenes(parts))
    if not s.get("shots") or not all((folder / f"{n}.jpg").exists() for n in range(1, count + 1)):
        raise agent.SetupError(f"The scenes have to be painted first. Run: python song.py {number}")
    if not all(x.get("action") for x in s["shots"]):
        raise agent.SetupError("These scenes were painted before there were characters. New ones cost a few pictures and "
                               f"keep the tune. Run: python song.py {number} --repaint")
    if test:
        # The first shot with people in it, made fresh each time.
        n = next((i for i, x in enumerate(s["shots"], 1) if set(x["cast"]) - {"the daughter"}), 1)
        wanted, size = [(n, 5, 5)], "480p"
        name = lambda n: folder / "flow-test.mp4"
    else:
        size = agent.cfg("FLOW_SIZE", "720p")
        name = lambda n: folder / f"flow-{n}.mp4"
        wanted = [c for c in clip_plan(s, parts) if not name(c[0]).exists()]
    if not wanted:
        return True
    total = sum(sec for _, sec, _ in wanted)
    rate = PER_SECOND.get(size)
    price = f"about ${total * rate:.2f}" if rate else "a price this script does not know"
    if not os.getenv("ARK_API_KEY"):
        raise agent.SetupError("ARK_API_KEY is missing from .env. It comes from the ModelArk console.")
    if input(f"{len(wanted)} clip{'s' * (len(wanted) > 1)}, {total} seconds at {size}: {price} on your ModelArk account. "
             "Go ahead? (y/n) ").strip().lower() != "y":
        print("Nothing made, nothing spent.")
        return False
    if test and not name(1).with_suffix(".task").exists():
        name(1).unlink(missing_ok=True)
    for n, sec, _ in wanted:
        shot = s["shots"][n - 1]
        move_scene(f"{shot['action']}{who(shot)}", folder / f"{n}.jpg", n, sec, size, name(n))
    return True


BEAT = 60 / 72  # slow and heavy


def bowed(midi, long, tone, loud):
    """An erhu: slides into the note the way the word is spoken, then shakes."""
    t = np.arange(int(SR * (long + .25))) / SR
    b = bend(tone, t) + .28 * np.sin(2 * np.pi * 5.6 * t) * np.clip((t - .35) / .5, 0, 1)
    phase = 2 * np.pi * np.cumsum(440 * 2 ** ((midi - 69 + b) / 12)) / SR
    y = sum(np.sin(k * phase) / k ** 1.15 for k in range(1, 15))
    y = band(y, 300, 3200) + .8 * band(y, 900, 1500)
    return loud * y * np.clip(t / .07, 0, 1) * np.clip((long + .25 - t) / .25, 0, 1)


def wall(rng, midi, long, loud):
    """Two distorted guitars holding a root, a fifth and an octave. Returns left and right."""
    t, sides = np.arange(int(SR * long)) / SR, []
    for _ in (0, 1):
        x = np.zeros(len(t))
        for step, amount in ((0, 1), (7, .8), (12, .6)):
            f = 440 * 2 ** ((midi + step - 69 + rng.normal() * .05) / 12)
            x += amount * sum(np.sin(2 * np.pi * f * k * t + rng.random() * 6.28) / k for k in range(1, 16))
        x = np.tanh(x * 3.2 * np.exp(-t / 5)) * np.clip(t / .012, 0, 1) * np.clip((long - t) / .12, 0, 1)
        sides.append(loud * band(band(x, 85, 2600), 85, 3400))
    return sides


def drum(rng, loud, low=58):
    """A big skin drum, hit with a stick."""
    t = np.arange(int(SR * 1.6)) / SR
    y = np.sin(2 * np.pi * np.cumsum(low * (1 + .9 * np.exp(-t / .035))) / SR) * np.exp(-t / .38)
    y += .45 * np.sin(2 * np.pi * low * 1.59 * t) * np.exp(-t / .16)
    return loud * (y + .5 * band(rng.normal(size=len(t)) * np.exp(-t / .018), 200, 2600))


def gong(rng, loud):
    t = np.arange(int(SR * 5)) / SR
    y = sum(np.sin(2 * np.pi * f * t + rng.random() * 6.28) * a * np.exp(-t / d)
            for f, a, d in ((98, 1, 2.2), (147, .8, 1.8), (211, .7, 1.4), (287, .5, 1.1), (402, .45, .8), (613, .3, .5)))
    return loud * y * (1 - np.exp(-t / .02))


def guide(s, parts, path, short=False):
    """Her tune arranged for the band: erhu and zither in front, big drums, and heavy guitars standing behind them.
    Seedance learns the song from this. `short` is only the last two lines, and `short="start"` only the ones before
    them. Returns its length in seconds."""
    lines = by_phrase(dict(s, notes=lay_out(s, parts)[0]), parts)
    plan = [(p, True) for p in lines[-2:]]  # the last two lines come back louder
    if short == "start":
        plan = [(p, False) for p in lines[:-2]]
    elif not short:
        plan = [(p, False) for p in lines] + plan
    size_of = lambda p: max(1, math.ceil(len(p) / 4))
    while len(plan) > 1 and 1 + sum(size_of(p) for p, _ in plan) > 8:  # a clip can be 30 seconds at most
        plan.pop(0)
    rng, bar = np.random.default_rng(3), 4 * BEAT
    size = int(SR * min(29.5, (1 + sum(size_of(p) for p, _ in plan)) * bar + 1.2))
    mix = np.zeros((size + SR * 6, 2))

    def add(at, y, pan=0.):
        k = max(0, int(at * SR))
        y = y[:max(0, len(mix) - k)]
        mix[k:k + len(y), 0] += y * np.cos((pan + 1) * np.pi / 4)
        mix[k:k + len(y), 1] += y * np.sin((pan + 1) * np.pi / 4)

    def chord(at, midi, long, loud):
        left, right = wall(rng, midi, long, loud)
        add(at, left, -.8), add(at, right, .8)
        t = np.arange(int(SR * long)) / SR
        w = 2 * np.pi * 440 * 2 ** ((midi - 12 - 69) / 12) * t
        add(at, loud * 2.2 * (np.sin(w) + .4 * np.sin(2 * w)) * np.clip((long - t) / .1, 0, 1) * np.clip(t / .01, 0, 1))
    steps = SCALES[s["scale"]]
    string = lambda d: s["home"] + 12 * (d // 5) + steps[d % 5]
    low = lambda m: 36 + (m - 36) % 12  # the same note, down where the guitars live
    # One bar alone: a gong, a run down the zither, a drum waking up.
    add(.05, gong(rng, .20))
    for k in range(10):
        add(.25 + k * .085, pluck(rng, string(14 - k), .30 + .02 * k, 1.6, 1, False), .5 - .1 * k)
    for beat, loud in ((2, .5), (3, .6), (3.5, .75)):
        add(beat * BEAT, drum(rng, loud))
    at, was = bar, False
    for p, big in plan:
        n, power = size_of(p), 1. if big else .55
        if big and not was:
            add(at, gong(rng, .22))
        was = big
        for b in range(n):
            here = at + b * bar
            chord(here, low(p[0 if b % 2 == 0 else -1]["midi"]), bar * .98, .10 * power)
            for beat, loud in ((0, 1), (1.5, .45), (2, .8), (3.5, .5)) if big else ((0, .9), (2.5, .5)):
                add(here + beat * BEAT, drum(rng, .75 * loud))
            for q in range(8):  # the zither keeps moving under the voice
                add(here + q * BEAT / 2, pluck(rng, string((0, 2, 4, 5, 7, 5, 4, 2)[q] + 2), .32 if q % 4 == 0 else .22,
                                               1.8, 1, False), .45 if q % 2 else -.45)
        step = min(n * 4 / len(p), 2) * BEAT
        for k, x in enumerate(p):
            here, up = at + k * step, x["midi"] + 12
            long = at + n * bar - here - .2 if k + 1 == len(p) else step * .96
            add(here, bowed(up, long, x["tone"], .13 * (1.25 if big else 1)), .08)
            add(here, pluck(rng, up, .55, 2.4, x["tone"]), -.12)
        at += n * bar
    t = np.arange(int(SR * 2.2)) / SR
    for c in (0, 1):
        room = band(rng.normal(size=len(t)) * np.exp(-t / .5), 220, 5000)
        room /= np.sqrt((room ** 2).sum())
        m = len(mix) + len(room)
        mix[:, c] += .28 * np.fft.irfft(np.fft.rfft(mix[:, c], m) * np.fft.rfft(room, m), m)[:len(mix)]
    mix = mix[:size]
    mix = np.tanh(mix / np.abs(mix).max() * 1.9) * .85
    mix[-int(1.1 * SR):] *= np.linspace(1, 0, int(1.1 * SR))[:, None]
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2), f.setsampwidth(2), f.setframerate(SR)
        f.writeframes((mix * 32767).astype("<i2").tobytes())
    return size / SR


# The same two as living people. ModelArk turns away outside pictures of realistic faces, in case they are of somebody.
# It does take faces its own Seedream invented on the same account, unedited and under 30 days old, so these are its own.
REAL = {
    "moon": "Moon, a breathtakingly beautiful East Asian woman of about thirty, luminous fair skin, refined features, dark "
            "expressive eyes, soft red lips, long black hair dressed in a high looped knot with a silver crescent comb, "
            "loose strands moving at her neck, elegant fitted layers of silver white silk hanfu",
    "shadow": "Shadow, a striking, very tall East Asian woman of about thirty-five, high cheekbones, heavy-lidded eyes, dark "
              "plum lips, straight black hair to her waist, sleek deep ink-violet silk hanfu",
    "pear": "Pear, a lovely, warm East Asian woman of about forty-five, dimples and a wide smile, short silver hair in soft "
            "waves with a sprig of white blossom, flowing pale green silk hanfu",
    "little flower": "Little Flower, a pretty, graceful East Asian woman of about twenty-eight, freckles, bright eyes, copper "
                     "hair in one long braid, coral pink silk hanfu",
    "little jade": "Little Jade, an elegant, poised East Asian woman of about forty-five, sharp graceful features, a black bun "
                   "with one silver streak, jade green silk hanfu, a round jade pendant",
    "answer": "Answer, a stunning, statuesque Black woman of about thirty-five, rich deep brown skin, sculpted cheekbones, bronze "
              "lips, long neck, a smooth shaved head with fine gold lines painted over the crown, sweeping bronze silk "
              "robes, a small bell at her belt"}
PHOTO = """Photograph from a lavish historical fantasy film, hyper-realistic, natural skin with real texture, soft golden
sunset light, shallow depth of field, exquisite costume and make-up. No text, no logos, no watermark."""
SKINS = {
    False: """The figures are handmade porcelain characters in a painterly 3D animated film, clearly not human beings. Keep
each one's face, glaze, hair and robes as in her picture.""",
    True: """A lavish live-action historical fantasy film, hyper-realistic: living adult women with natural skin, real hair and
real silk. Keep each one's face, hair and robes exactly as in her picture. Graceful, magnetic, beautifully lit."""}


def seedream(prompt, path):
    """One picture by Seedream, saved untouched, because ModelArk only trusts the original file."""
    import requests
    if path.exists() and time.time() - path.stat().st_mtime < 28 * 86400:
        return path
    d = ark("POST", ARK.replace("contents/generations/tasks", "images/generations"), json={
        "model": agent.cfg("FACE_MODEL", "dola-seedream-5-0-pro-260628"), "prompt": f"{prompt}\n\n{PHOTO}",
        "size": "1024x1536", "response_format": "url", "watermark": False})
    r = requests.get(d["data"][0]["url"], timeout=300)
    if not r.ok or len(r.content) < 10000:
        raise agent.SetupError("Seedream made a picture but it would not download. Run the same command again.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(r.content)
    return path


def real_cast(names):
    """Portraits of the band as people, and their stage with nobody on it."""
    cast, found = HERE / "songs" / "cast", []
    for n in names:
        print(f"Painting {n} as a living person", flush=True)
        found.append(seedream(f"Full-length portrait of one person standing before a plain warm grey backdrop, facing the "
                              f"camera: {REAL[n]}. An invented person who resembles no actress, singer or public figure.",
                              cast / f"real-{n.replace(' ', '-')}.jpg"))
    print("Painting the stage", flush=True)
    return found + [seedream("An empty wooden terrace of a red lacquered Chinese pavilion with teal roofs and gold trim, over "
                             "a still misty lake ringed by steep mountains at sunset, round cream paper lanterns on stone "
                             "posts, windblown pines, red-crowned cranes. Nobody is there.", cast / "real-stage.jpg")]


LIVE = """Sunset on the lantern-lit terrace of the red pavilion in {place}, over the misty lake. {band}
The little cream paper lantern with one red ink dot floats beside the singer, with no face.
{skin} Only traditional Chinese instruments are seen: no electric guitar, no
Western drum kit, no microphone, no logos, no crowd, no text, no subtitles.
Music: use the song in Audio 1, with its tune, its slow heavy pace of 72 beats a minute and its instruments. An ancient
Chinese melody in a pentatonic scale leads, on erhu, pipa and guzheng. Deep war drums, a gong and low distorted guitars
stand behind it like thunder over the lake: loud and heavy, never fast, never busy, no guitar solo, no screaming.
{singer} sings {language}, slowly, in a clear, powerful voice in the manner of a Chinese ballad, with long held notes
that slide, following the erhu's melody, her lips matching every word:
{words}
Camera: {camera} Hard, instant cuts on the drum hits: no dissolves, no crossfades, no double exposure. Whole heads stay
in frame. Both are fully robed. The singer's fingers really pluck the strings, and the drummer swings both arms and strikes on every heavy beat,
all the way through. Sleeves and silk move in the wind. Hands stay correct."""


COPY = """Music: Audio 1 is how the finished song sounds. Keep exactly that: the same singer's voice, the same
instruments, the same warmth, mix and slow pace of 72 beats a minute.{rest} It is one unbroken performance."""


def live(mem, number, test=False, english=False, real=False, like=None):
    """The same song played by a band, sung by Seedance itself. Asks before spending. Returns the film, or None."""
    out, saved = files(number)
    s = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else {}
    folder, parts = saved.with_suffix(""), phrases(fragment(mem, number)[0])
    if not s.get("shots") or not (folder / "1.jpg").exists():
        raise agent.SetupError(f"The song and its scenes have to be made first. Run: python song.py {number}")
    cast = [c for c in dict.fromkeys(c for x in reversed(s["shots"]) for c in x["cast"]) if c in CAST and c != "the daughter"]
    cast = (cast + [c for c in ("moon", "answer") if c not in cast])[:2]
    seconds, size = (12, "480p") if test else (28, agent.cfg("FLOW_SIZE", "720p"))
    rate = PER_SECOND.get(size)
    price = f"about ${seconds * rate + .25 * real:.2f}" if rate else "a price this script does not know"
    film = out.with_name(f"{out.stem}-live{'-real' if real else ''}{'-test' if test else ''}.mp4")
    if like and not Path(like).expanduser().exists():
        raise agent.SetupError(f"There is no file at {like}")
    if not film.with_suffix(".task").exists():  # a job already paid for is only picked up
        if not os.getenv("ARK_API_KEY"):
            raise agent.SetupError("ARK_API_KEY is missing from .env. It comes from the ModelArk console.")
        if input(f"The live version, {seconds} seconds with singing at {size}: {price} on your ModelArk account. "
                 "Go ahead? (y/n) ").strip().lower() != "y":
            print("Nothing made, nothing spent.")
            return None
        if film.exists():  # keep the last take
            os.replace(film, film.with_name(f"{film.stem}-{int(time.time())}.mp4"))
    faces = real_cast(cast) if real and not film.with_suffix(".task").exists() else portraits(agent.client(), cast)
    if len(faces) < 2:
        raise agent.SetupError("The band has no portraits yet, so nothing was made. Try again.")
    tune = film.with_suffix(".wav")
    tunes, copied = [tune], film.with_name(f"{film.stem}-sound.wav")
    if like:  # learn the sound from a take that came out well, and the lines it does not have from the tune
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-i", str(Path(like).expanduser()), "-vn",
                        "-t", "14", "-ar", "44100", str(copied)], check=True)
        more = not test and len(parts) > 2
        tunes = [copied, tune] if more else [copied]
        if more:
            guide(s, parts, tune, "start")
    else:
        guide(s, parts, tune, test)
    a, b = (CAST[c].split(",")[0] for c in cast)
    poem = [x for x in re.split(r"(?<=[。？！，；])", re.sub(r"\s", "", fragment(mem, number)[0])) if x]
    lines = [l.strip() for l in s["lines"]] if english or len(poem) != len(parts) else poem
    words = lines[-2:] if test else lines + lines[-2:]
    text = LIVE.format(place="Image 3", singer=a, skin=SKINS[real], words="\n".join(f'"{w}"' for w in words),
                       language="in Mandarin Chinese" if lines == poem else "in English",
                       band=f"{a}, from Image 1, stands at the front and sings, a pear-shaped lacquered pipa in her arms. "
                            f"{b}, from Image 2, stands behind her and strikes a great red war drum with two sticks.",
                       camera="start close on the pipa strings, cut to the singer's face as she sings, cut to a medium shot of both of them, large in the frame, faces clear."
                       if test else "start close on the pipa strings, cut to the singer's face for the first line, cut to "
                       "a medium shot of the drummer with her face and full robes clearly seen as she strikes, "
                       "cut back to the singer and circle her slowly, cut to a medium shot of both of them side by side for the "
                       "loud last lines, and only in the final seconds pull out wide across the lake.")
    if like:
        a_, b_ = text.index("Music: "), text.index(f"{a} sings in ")
        rest = (" Audio 2 is only a sketch of the tune for the opening lines: sing and play it in the voice and the sound of "
                "Audio 1.") if len(tunes) > 1 else ""
        text = text[:a_] + COPY.format(rest=rest) + "\n" + text[b_:]
    b64 = lambda p: base64.b64encode(p.read_bytes()).decode()
    pictures = faces if real else [*faces, folder / f"{len(scenes(parts))}.jpg"]
    kind = lambda p: "png" if p.read_bytes()[:4] == b"\x89PNG" else "jpeg"
    content = [{"type": "text", "text": text}] + [
        {"type": "image_url", "role": "reference_image", "image_url": {"url": f"data:image/{kind(p)};base64,{b64(p)}"}}
        for p in pictures] + [
        {"type": "audio_url", "role": "reference_audio", "audio_url": {"url": f"data:audio/wav;base64,{b64(p)}"}}
        for p in tunes]
    try:
        return move_scene(text, None, "live", seconds, size, film, content)
    finally:
        for p in (tune, copied):
            p.unlink(missing_ok=True)


class Clip:
    """A film read forwards, one frame at a time, so a whole song never sits in memory."""

    def __init__(s, path):
        s.v = cv2.VideoCapture(str(path))
        s.fps = s.v.get(cv2.CAP_PROP_FPS) or 24
        s.n, s.at, s.im = int(s.v.get(cv2.CAP_PROP_FRAME_COUNT)), -1, None
        if s.n < 2:
            raise agent.SetupError(f"{path.name} is not a film.")

    def __getitem__(s, i):
        i = min(max(i, 0), s.n - 1)
        if i < s.at:
            s.v.set(cv2.CAP_PROP_POS_FRAMES, i)
            s.at = i - 1
        while s.at < i:
            ok, im = s.v.read()
            s.at += 1
            if not ok:
                break
            if s.at == i:
                h, w = im.shape[:2]
                k = max(W / w, H / h)
                im = cv2.resize(im, (math.ceil(w * k), math.ceil(h * k)), interpolation=cv2.INTER_CUBIC)
                y, x = (im.shape[0] - H) // 6, (im.shape[1] - W) // 2  # trim the floor, not the heads
                s.im = cv2.cvtColor(im[y:y + H, x:x + W], cv2.COLOR_BGR2RGB)
        return s.im.copy()


def files(number):
    """Where a fragment's film and score live."""
    film = HERE / "songs" / f"fragment-{number:03d}.mp4"
    return film, film.with_suffix(".json")


def record(mem, number, again=False, weekly=False, look=None, repaint=False, voice=None, restyle=False):
    """Compose a fragment's tune if it has none, then play and film it. Returns (film, score)."""
    poem, english = fragment(mem, number)
    parts, label = phrases(poem), f"fragment {number:03d}"
    out, saved = files(number)
    folder, sung = out.with_suffix(""), out.with_name(f"{out.stem}-voice.wav")
    out.parent.mkdir(exist_ok=True)
    save = lambda s: saved.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    old = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else None
    if old and not again:
        s = old
        if weekly and out.exists():
            return out, s
    else:
        if voice:
            raise agent.SetupError("A voice has to be sung to a finished tune. Run it without --voice first.")
        print("Composing...", flush=True)
        s = compose(agent.client(), poem, english, parts, old and old["notes"])
        s["composer"] = agent.cfg("CURATOR_MODEL", "gpt-6.3-astra")
        s["weekly"] = bool(weekly or (old and old.get("weekly")))
        s["look"] = (old or {}).get("look", "ink")
        save(s)
        if sung.exists():  # it was sung to the old tune
            os.replace(sung, out.with_name(f"{out.stem}-old-voice.wav"))
    clips = [folder / f"flow-{n}.mp4" for n in range(1, len(scenes(parts)) + 1)]
    if not look and s.get("look") == "flow" and not (again or repaint or restyle):
        look = "flow"  # a voice added later keeps the moving version
    look = look or agent.cfg("SONG_LOOK", "lake").strip().lower()
    if look == "flow" and not all(p.exists() for p in clips):
        look = "lake"
    fresh = again or repaint or not s.get("shots")
    if look != "ink" and (fresh or restyle):
        if any(folder.glob("flow-*.mp4")):  # clips cost real money, so they are put aside, not deleted
            os.replace(folder, folder.with_name(f"{folder.name}-before-{int(time.time())}"))
        for p in folder.glob("*.jpg"):
            p.unlink()
        if fresh:
            s["shots"] = direct(agent.client(), poem, s, parts)
        save(s)
    notes, spans, gaps, length = lay_out(s, parts)
    print(f"{poem}\n\n{len(notes)} notes in the {s['scale']} scale, {length:.0f} seconds, by {s['composer']}")
    write_midi(out.with_suffix(".mid"), melody(s, notes))
    if voice:
        y = read_voice(voice)
        if not length - 25 < len(y) / SR < length + 25:
            raise agent.SetupError(f"The voice lasts {len(y) / SR:.0f} seconds and the song {length:.0f}. Export the "
                                   "whole take from its very beginning, silence included.")
        with wave.open(str(sung), "wb") as f:
            f.setnchannels(1), f.setsampwidth(2), f.setframerate(SR)
            f.writeframes((np.clip(y / np.abs(y).max() * .9, -1, 1) * 32767).astype("<i2").tobytes())
    singing = read_voice(sung) if sung.exists() else None
    s["sung"] = singing is not None
    pictures = paint_scenes(agent.client(), s["shots"], folder) if look != "ink" else None
    if out.exists() and s.get("look", "ink") != look:  # keep the other version
        os.replace(out, out.with_name(f"{out.stem}-{s.get('look', 'ink')}.mp4"))
    sound = out.with_suffix(".wav")
    play(s, notes, gaps, length, sound, singing)
    if pictures:
        lake(s, parts, notes, spans, gaps, length, label, pictures, [x["move"] for x in s["shots"]], sound, out,
             clips=clips if look == "flow" else None)
    else:
        film(s, parts, notes, spans, gaps, length, label, sound, out)
    sound.unlink()
    s["look"] = look
    save(s)
    return out, s


def for_singer(mem, number):
    """Save the English on the tune, for a singing synthesiser. Needs a finished tune, and draws nothing."""
    out, saved = files(number)
    if not saved.exists():
        raise agent.SetupError(f"Fragment {number:03d} has no tune yet. Run: python song.py {number}")
    s, parts = json.loads(saved.read_text(encoding="utf-8")), phrases(fragment(mem, number)[0])
    s["english"] = fit_english(agent.client(), s, parts)
    saved.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    notes, spans, gaps, _ = lay_out(s, parts)
    sung = english_melody(s, notes, spans, gaps, s["english"])
    path = out.with_name(f"{out.stem}-english.mid")
    write_midi(path, sung)
    return path, sung


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("number", type=int, help="which fragment")
    p.add_argument("--again", action="store_true", help="compose a new tune instead of using the saved one")
    p.add_argument("--repaint", action="store_true", help="keep the tune, make new scenes")
    p.add_argument("--restyle", action="store_true", help="keep the tune and the story, paint the same scenes again")
    p.add_argument("--sing", action="store_true", help="save the English fitted to the tune, for a singing app")
    p.add_argument("--voice", metavar="FILE", help="a recording of the tune in songs/fragment-NNN.mid being sung")
    p.add_argument("--flow", action="store_true", help="make it move, with Seedance on ModelArk. Asks before spending")
    p.add_argument("--flow-test", action="store_true", help="one 5 second clip at low quality. Asks before spending")
    p.add_argument("--live", action="store_true", help="the band version, sung by Seedance. Asks before spending")
    p.add_argument("--live-test", action="store_true", help="12 seconds of it at low quality. Asks before spending")
    p.add_argument("--live-tune", action="store_true", help="only the band's music, to listen to first. Free")
    p.add_argument("--english", action="store_true", help="with --live or --live-test, sing the translation")
    p.add_argument("--real", action="store_true", help="with --live or --live-test, living people instead of porcelain")
    p.add_argument("--like", metavar="FILE", help="with --live, keep the voice and sound of a take you loved")
    p.add_argument("--ink", action="store_true", help="ink on torn paper instead of the lake")
    a = p.parse_args()
    try:
        agent.load_env()
        if not (HERE / "live.db").exists():
            raise agent.SetupError("No live poems yet.")
        if a.sing:
            path, sung = for_singer(agent.Memory(HERE / "live.db"), a.number)
            print(f"Saved songs/{path.name}\n\nThe words, one per note (- holds the one before):\n"
                  + " ".join(w for w, *_ in sung))
            return
        if a.live_tune:
            saved = files(a.number)[1]
            if not saved.exists():
                raise agent.SetupError(f"Fragment {a.number:03d} has no tune yet. Run: python song.py {a.number}")
            path = saved.with_name(f"{saved.stem}-band.wav")
            guide(json.loads(saved.read_text(encoding="utf-8")),
                  phrases(fragment(agent.Memory(HERE / "live.db"), a.number)[0]), path)
            print(f"Saved songs/{path.name}")
            return
        if a.live or a.live_test:
            made = live(agent.Memory(HERE / "live.db"), a.number, a.live_test, a.english, a.real, a.like)
            if made:
                print(f"Saved songs/{made.name}")
            return
        if a.flow or a.flow_test:
            if a.again or a.repaint or a.restyle or a.ink:
                raise agent.SetupError("Change the tune or the scenes first, then run --flow by itself.")
            ready = moving(agent.Memory(HERE / "live.db"), a.number, a.flow_test)
            if ready and a.flow_test:
                print(f"Saved songs/fragment-{a.number:03d}/flow-test.mp4")
            if not ready or a.flow_test:
                return
        out, s = record(agent.Memory(HERE / "live.db"), a.number, a.again,
                        look="ink" if a.ink else "flow" if a.flow else None, repaint=a.repaint,
                        voice=a.voice, restyle=a.restyle)
        print(f"\nSaved songs/{out.name}" + (f"\n\nIt said:\n{s['remark']}" if s["remark"] else ""))
    except agent.SetupError as e:
        sys.exit(f"\n{e}")
    except KeyboardInterrupt:
        sys.exit("\nStopped.")


if __name__ == "__main__":
    main()
