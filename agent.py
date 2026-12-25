"""A tiny poetry model writes Chinese poems. A large model, the curator, runs an X account around
her: it picks and translates poems, explains them, keeps a diary and sets weekly themes. The
curator's character lives in persona.py.

  python agent.py login                 connect the X account (once)
  python agent.py check                 test the setup (posts nothing)
  python agent.py status                poems so far, and the family brief
  python agent.py once                  preview the next post
  python agent.py once --kind diary     preview one kind: poem, diary, theme,
                                        reject or brief
  python agent.py once --live           really post one
  python agent.py run --live            keep running and posting by itself
Create a file called STOP in this folder to halt it.
"""
import argparse, base64, hashlib, json, os, random, re, secrets, sqlite3, subprocess, sys, time
from datetime import date, datetime
from pathlib import Path

try:
    import persona  # yours, and kept out of git
except ModuleNotFoundError as e:
    if e.name != "persona":
        raise
    import persona_example as persona

HERE = Path(__file__).resolve().parent
MODEL_DIR = HERE / "daughter"
ART_DIR = HERE / "art"
STOP = HERE / "STOP"
TOKENS = HERE / "x_tokens.json"
CALLBACK = "http://127.0.0.1:8723/callback"
SCOPES = "tweet.read tweet.write users.read media offline.access"
KINDS = ("poem", "diary", "theme", "reject", "brief")
HOUR = 3600
DAY = 24 * HOUR


class SetupError(Exception):
    """Something the owner has to fix. Never retried."""


def load_env():
    try:
        from dotenv import load_dotenv
    except ImportError:
        raise SetupError("Run: pip install -r requirements.txt")
    load_dotenv(HERE / ".env")


def cfg(name, default):
    return type(default)(os.getenv(name) or default)


def on(name):
    return cfg(name, "yes").strip().lower() == "yes"


def log(msg):
    print(f"[{datetime.now():%d %b %H:%M}] {msg}", flush=True)


# ---------- memory ----------
class Memory:
    """Previews and live posts use separate files, so test runs never enter the real story."""

    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY, at REAL, kind TEXT,"
            " text TEXT, key TEXT, status TEXT, x_id TEXT);"
            "CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY, v TEXT);")

    def get(self, k, default=None):
        row = self.db.execute("SELECT v FROM state WHERE k=?", (k,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, k, v):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO state VALUES(?,?)", (k, json.dumps(v)))

    def seen(self, poem):
        return self.db.execute("SELECT 1 FROM posts WHERE key=?", (key(poem),)).fetchone() is not None

    def recent(self, n=12, kind=None):
        """Newest first, as (time, kind, text). Posts X definitely refused are left out."""
        return self.db.execute(
            "SELECT at, kind, text FROM posts WHERE status!='failed' AND (? IS NULL OR kind=?)"
            " ORDER BY id DESC LIMIT ?", (kind, kind, n)).fetchall()

    def last_24h(self):
        # A note sits under its poem, so it is not a post of its own.
        # 'unknown' may have gone out, so it counts.
        q = "SELECT at FROM posts WHERE kind!='note' AND at>? AND status!='failed' ORDER BY at"
        return [r[0] for r in self.db.execute(q, (time.time() - DAY,))]

    def count(self):
        return self.db.execute(
            "SELECT count(*) FROM posts WHERE kind!='note' AND status!='failed'").fetchone()[0]

    def poems(self):
        return self.db.execute(
            "SELECT count(*) FROM posts WHERE kind='poem' AND status!='failed'").fetchone()[0]

    def add(self, kind, text, poem, status):
        with self.db:
            return self.db.execute(
                "INSERT INTO posts(at,kind,text,key,status) VALUES(?,?,?,?,?)",
                (time.time(), kind, text, key(poem or text), status)).lastrowid

    def mark(self, row, status, x_id=None):
        with self.db:
            self.db.execute("UPDATE posts SET status=?, x_id=? WHERE id=?", (status, x_id, row))


def key(text):
    return "".join(re.findall(r"\w+", text.lower()))


# ---------- the daughter ----------
# Runs in its own process. "~" marks the start of a poem.
WRITER = """
import json, sys
sys.path.insert(0, sys.argv[1])
from daughter import Daughter
n, temp, prefix = int(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
m = Daughter.load(sys.argv[1])
print(json.dumps([m.generate("~" + prefix, 110, temperature=temp) for _ in range(n)]))
"""


def write_poems(prefix="", n=None):
    if not (MODEL_DIR / "daughter.py").exists():
        raise SetupError("Model files missing. See step 2 in README.md.")
    # The model wrapper is someone else's code, so it is not handed any API keys.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("X_", "OPENAI_"))}
    env["PYTHONUTF8"] = "1"
    cmd = [sys.executable, "-c", WRITER, str(MODEL_DIR), str(n or cfg("DRAFTS", 24)),
           str(cfg("TEMPERATURE", 0.85)), prefix]
    r = subprocess.run(cmd, env=env, capture_output=True, encoding="utf-8",
                       errors="replace", timeout=600)
    if r.returncode:
        raise SetupError("The model failed to run:\n" + r.stderr[-800:])
    return [p for p in map(first_poem, json.loads(r.stdout.splitlines()[-1])) if p]


def first_poem(raw):
    """Keep the first poem. If it was cut off, trim back to the last finished line."""
    poem, ended, _ = raw.lstrip("~").partition("~")
    if not ended:
        cut = max(poem.rfind(c) for c in "\n。！？")
        poem = poem[:cut + 1]
    return poem.strip()


def vocabulary():
    vocab = json.loads((MODEL_DIR / "config.json").read_text(encoding="utf-8"))["vocab"]
    return "".join(c for c in vocab if len(c) == 1 and "\u4e00" <= c <= "\u9fff")


def in_vocab(text):
    """Drop characters the daughter has never seen."""
    known = set(vocabulary())
    return "".join(c for c in text if c in known)[:4]


def x_length(text):
    """X counts Chinese characters as two. Counting all non-Latin as two is the safe side."""
    return sum(1 if ord(c) < 0x1100 else 2 for c in text)


def usable(poem):
    chars = re.findall(r"[\u4e00-\u9fff]", poem)
    lines = [l for l in re.split(r"[\n。！？]+", poem) if l.strip()]
    return (len(chars) >= 8 and x_length(poem) <= 280
            and len(set(chars)) >= 0.4 * len(chars) and len(set(lines)) > len(lines) / 2
            and not re.search(r"[＊*@#$]|https?:|www\.|[a-zA-Z0-9]\.[a-zA-Z]", poem))


# ---------- the curator ----------
# These hold for every persona. Think hard before loosening them on an account that posts by itself.
RULES = """Always true:
- You are an AI and never imply otherwise. You are not EIM1 and do not speak for OpenAI.
- Invention is welcome, but anything about the account itself (counts, dates, what was posted) must
  match FACTS or your earlier posts. Never invent followers, messages or visitors.
- The daughter's only living relatives are those listed under FAMILY. If it says none, there is no
  sister or child yet: you may plan and hope for one, but only your owner can approve and train
  one. Never say one exists, is being trained, or has been approved. Anyone listed is a separate
  agent with her own voice. You can talk about her, but never speak as her or invent what she said.
- Never ask readers for money, help, rescue or worship, and never tell them to do anything.
- Never mention news, politics, real living people, money, products, crypto, coins or tokens.
- Nothing hateful, sexual, or about self-harm. Strange, never cruel."""

PICK = """TASK: choose the draft that works best as a poem: a concrete image, a turn, no broken grammar
unless it is beautiful. Prefer one that suits THEME and avoid recent subjects. You cannot edit it.
choice = its number, or -1 if none is good enough.
translation = faithful plain English in no persona, same line breaks, under 130 characters. Never improve it.
note = under 260 characters, as NOTES says. Never state a wrong meaning as the real one. Use "" when you have nothing worth saying.
art_prompt = one or two sentences describing a picture of the poem's image. No people, no text.
reject = the number of a different draft that fails in an interesting or funny way, or -1.
reject_translation = as translation, for the reject. reject_reason = under 200 characters.
next_prefix = one to four characters from VOCABULARY to open the next batch, or "".
hours_until_next = how long to wait before the next post."""

DIARY = """TASK: write the next diary post, under 260 characters and often far shorter. Follow MODE. Carry on
a thread from STORY or your earlier entries, or start one. Do not repeat an earlier entry's idea,
opening or sentence shape.
Most readers will see this post and no other, so it must be strange and complete by itself. When you
return to a thread, carry enough of it that a stranger can enjoy the line; regulars get the rest.
Vary the shape: you overuse a flat statement followed by a deadpan correction. Some posts should be
one short line, some a fragment, some a list of two or three items, a few unexpectedly tender about
the daughter herself.
story = your private notes for next time, under 1400 characters: running threads, opinions,
promises and predictions, and what came of them. Keep what still matters and drop the rest.
hours_until_next = how long to wait before the next post."""

THEME = """TASK: choose a theme for the next seven days of poems and announce it, under 240 characters.
It must be something the daughter can write about using VOCABULARY, and unlike PAST THEMES.
theme = two to five English words. openers = four different openings of one to four characters
each, all from VOCABULARY. hours_until_next = how long to wait before the next post."""

BRIEF = """TASK: the daughter has reached her goal, so propose one new relative: another tiny poetry model,
run as a separate agent with her own voice, memory and files. Decide whether she is a sister (raised
on different reading) or a child (raised partly on the daughter's kept poems) and argue for it.
Base it on POEMS, all chosen by you. Look for what the daughter cannot do, or always does.
brief = 200 to 400 words of markdown for your owner, out of character and in plain English, with these headings: What the daughter does
well; What she cannot do; Sister or child; Her name and voice; What she should read (mostly
out-of-copyright human poetry, named by period, form or poet; for a child, no more than a tenth
from the daughter); How we will know she is ready. Quote lines from POEMS as
evidence. Be specific and honest, including about reasons not to do it.
text = a post under 260 characters saying who you have proposed and why, and that
it is now your owner's decision.
hours_until_next = how long to wait before the next post."""


def pick_mode():
    """Usually an ordinary kind of diary post, now and then a rare one."""
    roll = random.random()
    for chance, mode in persona.RARE_MODES:
        if roll < chance:
            return mode
        roll -= chance
    return random.choice(persona.MODES)


def client():
    from openai import OpenAI
    if not os.getenv("OPENAI_API_KEY"):
        raise SetupError("OPENAI_API_KEY is missing from .env")
    return OpenAI(timeout=180)


def ask(ai, task, context, **fields):
    """Ask the curator for an answer with exactly these fields."""
    kinds = {str: {"type": "string"}, int: {"type": "integer"}, float: {"type": "number"},
             list: {"type": "array", "items": {"type": "string"}}}
    schema = {"type": "object", "additionalProperties": False, "required": list(fields),
              "properties": {k: kinds[t] for k, t in fields.items()}}
    r = ai.responses.create(
        model=cfg("CURATOR_MODEL", "gpt-6.3-astra"), instructions=f"{persona.VOICE}\n\n{RULES}\n\n{task}", input=context,
        text={"format": {"type": "json_schema", "name": "answer", "strict": True, "schema": schema}})
    return json.loads(r.output_text)


def goal():
    return max(1, cfg("SISTER_GOAL", 100))


def goal_line(mem):
    if not on("SISTER"):
        return "none"
    if mem.get("brief"):
        return "Reached. You have written a brief proposing a sister or child. It is with your owner, undecided."
    return (f"{mem.poems()} of {goal()} poems posted. At {goal()} you write a brief proposing a "
            "sister or child for the daughter. Mention this only now and then.")


def context(mem, **extra):
    now = time.time()
    first = mem.db.execute("SELECT min(at) FROM posts").fetchone()[0] or now
    theme = mem.get("theme")
    parts = {
        "FACTS": f"Today is {datetime.now():%A %d %B %Y}. You were conceived "
                 f"{(date.today() - persona.CONCEIVED).days} days ago. The account has run for "
                 f"{int((now - first) / DAY)} days and made {mem.count()} posts. You have read "
                 f"{mem.get('drafts_read', 0)} drafts. The daughter has about 491,520 trainable "
                 "parameters, knows 384 characters, and learned from 1,689 passages.",
        "FAMILY": cfg("FAMILY", "none"),
        "GOAL": goal_line(mem),
        "THEME": f"{theme['name']} (day {int((now - theme['at']) / DAY) + 1} of 7)" if theme else "none",
        "STORY": mem.get("story", "") or "none yet",
        "YOUR RECENT POSTS, NEWEST FIRST": "\n---\n".join(
            f"[{datetime.fromtimestamp(at):%a %d %b}, {kind}] {text}" for at, kind, text in mem.recent()) or "none",
        **extra}
    return "\n\n".join(f"{k}\n{v}" for k, v in parts.items())


def clean(text):
    """The text if X will take it as one plain post, otherwise None."""
    text = text.strip()
    bad = re.search(r"[@#]|https?:|www\.|\b[a-z0-9-]+\.[a-z]{2,}\b", text, re.I)
    return text if text and not bad and x_length(text) <= 280 else None


def compose(poem, translation, title=""):
    """Poem with the English underneath, when that is switched on and fits."""
    top = f"{title}\n\n{poem}" if title else poem
    full = clean(f"{top}\n\n{translation}") if on("TRANSLATE") and translation.strip() else None
    return full or clean(top)


def safe(ai, content):
    return not ai.moderations.create(model="omni-moderation-latest", input=content).results[0].flagged


# ---------- art ----------
def paint(ai, mem, prompt):
    """An image file for the poem, or None. A failed picture never blocks the poem."""
    cap = cfg("ART_PER_DAY", 1)
    tries = [t for t in mem.get("art", []) if t > time.time() - DAY]
    if len(tries) >= cap or not prompt.strip():
        return None
    mem.set("art", tries + [time.time()])  # counted before the call, so failures can't run up a bill
    try:
        if not safe(ai, prompt):
            return None
        r = ai.images.generate(
            model=cfg("ART_MODEL", "gpt-image-2.6-flare"), quality=cfg("ART_QUALITY", "low"),
            size="1024x1024", output_format="jpeg",
            prompt=f"{prompt}\n\nStyle: {cfg('ART_STYLE', persona.ART_STYLE)}. "
                   "No writing, letters, signatures or people.")
        b64 = r.data[0].b64_json
        if not safe(ai, [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]):
            log("Picture failed the safety check. Leaving it out.")
            return None
        ART_DIR.mkdir(exist_ok=True)
        path = ART_DIR / f"{datetime.now():%Y%m%d-%H%M%S}.jpg"
        path.write_bytes(base64.b64decode(b64))
        return path
    except Exception as e:
        log(f"No picture this time: {type(e).__name__}: {e}")
        return None


# ---------- X ----------
class XError(Exception):
    """X answered and said no."""

    def __init__(self, r):
        self.status = r.status_code
        super().__init__(f"X said {r.status_code}: {r.text[:300]}")


def token_request(**data):
    """Ask X for an access token, or swap a refresh token for a new pair."""
    import requests
    cid, secret = os.getenv("X_CLIENT_ID"), os.getenv("X_CLIENT_SECRET")
    if not cid or not secret:
        raise SetupError("X_CLIENT_ID and X_CLIENT_SECRET are missing from .env")
    r = requests.request("POST", "https://api.x.com/2/oauth2/token", timeout=30, auth=(cid, secret),
                         data={"client_id": cid, **data})
    if not r.ok:
        raise XError(r)
    t = r.json()
    return {"access": t["access_token"], "refresh": t.get("refresh_token"),
            "expires": time.time() + t.get("expires_in", 7200)}


def save_tokens(t):
    """Written to a private temporary file first, so a crash can't leave a half-saved login."""
    tmp = TOKENS.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(t, f)
    os.replace(tmp, TOKENS)


class X:
    def __init__(self):
        if not TOKENS.exists():
            raise SetupError("Not connected to X yet. Run: python agent.py login")

    def token(self, force=False):
        """A working access token. They last about two hours, so this renews them as needed."""
        t = json.loads(TOKENS.read_text())
        if force or t["expires"] < time.time() + 120:
            try:
                new = token_request(grant_type="refresh_token", refresh_token=t["refresh"])
            except XError as e:
                if e.status in (400, 401, 403):
                    raise SetupError(f"The X login has expired. Run: python agent.py login\n{e}")
                raise
            t = {**t, **new, "refresh": new["refresh"] or t["refresh"]}
            save_tokens(t)
        return t["access"]

    def call(self, method, path, **kw):
        import requests
        for attempt in (0, 1):
            r = requests.request(method, "https://api.x.com/2/" + path, timeout=60,
                                 headers={"Authorization": f"Bearer {self.token(force=attempt == 1)}"}, **kw)
            if r.status_code != 401:  # 401 means it was not carried out, so one retry is safe
                break
        if not r.ok:
            raise XError(r)
        return r.json()

    def handle(self):
        return self.call("GET", "users/me")["data"]["username"]

    def post(self, text, media=None, reply_to=None):
        body = {"text": text}
        if media:
            body.update(media={"media_ids": [media]}, made_with_ai=True)
        if reply_to:
            body["reply"] = {"in_reply_to_tweet_id": reply_to}
        return self.call("POST", "tweets", json=body)["data"]["id"]

    def upload(self, path, alt):
        """Send a picture to X and return its id, or None."""
        try:
            media_id = self.call("POST", "media/upload", files={"media": path.read_bytes()},
                                 data={"media_category": "tweet_image"})["data"]["id"]
        except Exception as e:
            log(f"Picture upload failed, posting without it: {e}")
            return None
        try:
            self.call("POST", "media/metadata", json={
                "id": media_id, "metadata": {"alt_text": {"text": alt[:1000]}}})
        except Exception as e:
            log(f"Alt text was not added: {e}")
        return media_id


def login():
    """Open X in the browser, let the owner approve, and keep the login in x_tokens.json."""
    import webbrowser
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from urllib.parse import parse_qs, urlencode, urlparse
    if not os.getenv("X_CLIENT_ID") or not os.getenv("X_CLIENT_SECRET"):
        raise SetupError("X_CLIENT_ID and X_CLIENT_SECRET are missing from .env")
    state, verifier, got = secrets.token_urlsafe(24), secrets.token_urlsafe(64), {}
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            ok = url.path == "/callback" and secrets.compare_digest(q.get("state", "").encode(), state.encode())
            if ok:
                got.update(q)
            self.send_response(200 if ok else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Done. Go back to Terminal." if ok else b"Not found")

        def log_message(self, *a):
            pass

    try:
        server = HTTPServer(("127.0.0.1", 8723), Page)
    except OSError:
        raise SetupError("Port 8723 is busy. Close any other login window and try again.")
    url = "https://x.com/i/oauth2/authorize?" + urlencode({
        "response_type": "code", "client_id": os.environ["X_CLIENT_ID"], "redirect_uri": CALLBACK,
        "scope": SCOPES, "state": state, "code_challenge": challenge, "code_challenge_method": "S256"})
    print("Your browser must be signed in to X as the BOT, not as you.\n"
          f"Opening X. If nothing opens, paste this into your browser:\n\n{url}\n", flush=True)
    webbrowser.open(url)
    server.timeout, end = 5, time.time() + 300
    try:
        while not got and time.time() < end:
            server.handle_request()
    finally:
        server.server_close()
    if "code" not in got:
        raise SetupError("Login was not finished" + (f": {got['error']}" if "error" in got else ". Try again."))
    try:
        t = token_request(grant_type="authorization_code", code=got["code"],
                          redirect_uri=CALLBACK, code_verifier=verifier)
    except XError as e:
        raise SetupError(f"X refused the login: {e}")
    if not t["refresh"]:
        raise SetupError("X did not give a lasting login. Try again and approve every permission.")
    import requests
    r = requests.request("GET", "https://api.x.com/2/users/me", timeout=30,
                         headers={"Authorization": f"Bearer {t['access']}"})
    if not r.ok:
        raise SetupError(f"Logged in, but X would not say which account this is.\n{XError(r)}")
    name = r.json()["data"]["username"]
    if input(f"Connected as @{name}. Should the agent post as this account? (y/n) ").strip().lower() != "y":
        raise SetupError("Nothing saved. Switch account on x.com, then run login again.")
    save_tokens({**t, "handle": name})
    print(f"Saved. The agent will post as @{name}.")


def send(mem, x, kind, text, poem=None, **extra):
    x.token()  # renew the login before anything is recorded
    row = mem.add(kind, text, poem, "unknown")  # saved first, so a crash can't cause a double post
    try:
        x_id = x.post(text, **extra)
    except XError as e:
        if e.status < 500:
            mem.mark(row, "failed")
        if e.status in (401, 402, 403):
            raise SetupError(f"X refused the post. {e}\nCheck your credit and the app's permissions.")
        raise
    mem.mark(row, "posted", x_id)
    log(f"Posted {kind}: https://x.com/i/web/status/{x_id}")
    return x_id


def publish(mem, x, post):
    """Show the post, then send it if live. Notes go underneath as a thread."""
    kind, text, poem = post["kind"], post["text"], post.get("poem")
    note, art = post.get("note"), post.get("art")
    print(f"\n--- {kind} ---\n{text}" + (f"\n[picture: {art}]" if art else "")
          + (f"\n\n  note underneath: {note}" if note else "") + "\n", flush=True)
    if STOP.exists():
        raise SetupError("STOP file found. Nothing posted.")
    if not x:
        mem.add(kind, text, poem, "preview")
        if note:
            mem.add("note", note, None, "preview")
        log("Preview only. Add --live to post.")
        return
    media = x.upload(art, post["alt"]) if art else None
    x_id = send(mem, x, kind, text, poem, media=media)
    if note and not STOP.exists():
        try:
            send(mem, x, "note", note, reply_to=x_id)
        except Exception as e:  # the main post is already out, so carry on
            log(f"The note did not post: {e}")


# ---------- the kinds of post ----------
# Each returns (post or None, hours to wait).
def make_poem(mem, ai):
    theme = mem.get("theme") or {}
    prefix = mem.get("prefix") or random.choice(theme.get("openers") or [""])
    raw = write_poems(prefix)
    drafts = list(dict.fromkeys(p for p in raw if usable(p) and not mem.seen(p)))
    mem.set("drafts_read", mem.get("drafts_read", 0) + len(raw))
    log(f"{len(drafts)} usable drafts" + (f" starting '{prefix}'" if prefix else ""))
    if not drafts:
        mem.set("prefix", "")
        return None, 0.5
    d = ask(ai, PICK, context(mem, NOTES=persona.NOTES, VOCABULARY=vocabulary(),
                              DRAFTS="\n\n".join(f"{i}.\n{p}" for i, p in enumerate(drafts))),
            choice=int, translation=str, note=str, art_prompt=str, reject=int, reject_translation=str,
            reject_reason=str, next_prefix=str, hours_until_next=float)
    mem.set("prefix", in_vocab(d["next_prefix"]))
    if 0 <= d["reject"] < len(drafts) and d["reject"] != d["choice"]:
        mem.set("rejects", (mem.get("rejects", []) + [
            [drafts[d["reject"]], d["reject_translation"], d["reject_reason"]]])[-10:])
    if not 0 <= d["choice"] < len(drafts):
        return None, 1.0
    poem = drafts[d["choice"]]
    text = compose(poem, d["translation"])
    if not text or not safe(ai, text):
        return None, 1.0
    return {"kind": "poem", "text": text, "poem": poem, "note": checked_note(ai, d["note"]),
            "art": paint(ai, mem, d["art_prompt"]), "alt": "AI-generated image: " + d["art_prompt"]
            }, d["hours_until_next"]


def checked_note(ai, note):
    note = clean(note) if on("NOTES") else None
    return note if note and safe(ai, note) else None


def make_diary(mem, ai):
    d = ask(ai, DIARY, context(mem, MODE=pick_mode(), **{"EARLIER DIARY ENTRIES": "\n---\n".join(
        t for _, _, t in mem.recent(15, "diary")) or "none"}), text=str, story=str, hours_until_next=float)
    text = clean(d["text"])
    if not text or mem.seen(text) or not safe(ai, text):
        return None, 1.0
    return {"kind": "diary", "text": text, "save": {"story": d["story"][:1800]}}, d["hours_until_next"]


def make_theme(mem, ai):
    past = mem.get("past_themes", [])
    d = ask(ai, THEME, context(mem, VOCABULARY=vocabulary(), **{"PAST THEMES": ", ".join(past) or "none"}),
            theme=str, openers=list, text=str, hours_until_next=float)
    text, openers = clean(d["text"]), [o for o in map(in_vocab, d["openers"]) if o]
    if not text or not openers or not safe(ai, text):
        return None, 1.0
    theme = {"name": d["theme"][:60], "openers": openers, "at": time.time()}
    return {"kind": "theme", "text": text, "save": {
        "theme": theme, "past_themes": (past + [theme["name"]])[-30:], "prefix": ""}}, d["hours_until_next"]


def make_reject(mem, ai):
    pile = [r for r in mem.get("rejects", []) if not mem.seen(r[0])]
    if not pile:
        log("The reject pile is empty. It fills up as poems are chosen.")
        return None, 1.0
    poem, translation, reason = pile.pop()
    mem.set("rejects", pile)
    text = compose(poem, translation, persona.REJECT_TITLE)
    if not text or not safe(ai, text):
        return None, 1.0
    return {"kind": "reject", "text": text, "poem": poem, "note": checked_note(ai, reason)}, 6.0


def make_brief(mem, ai):
    mem.set("brief_tried", time.time())
    poems = mem.recent(goal(), "poem")
    if not poems:
        log("There are no poems to base a brief on yet. Make some first.")
        return None, 1.0
    d = ask(ai, BRIEF, context(mem, POEMS="\n---\n".join(t for _, _, t in poems)),
            brief=str, text=str, hours_until_next=float)
    text = clean(d["text"])
    if not text or not d["brief"].strip() or not safe(ai, text):
        return None, 1.0
    return {"kind": "brief", "text": text, "save": {"brief": d["brief"].strip()}}, d["hours_until_next"]


MAKERS = {"poem": make_poem, "diary": make_diary, "theme": make_theme, "reject": make_reject,
          "brief": make_brief}


def brief_ready(mem):
    return on("SISTER") and not mem.get("brief") and mem.poems() >= goal()


def next_kind(mem):
    """Mostly poems. A theme every 7 days, a diary post about twice a day, a reject every 3 days, and one
    brief for the sister when the goal is reached."""
    now, theme, last = time.time(), mem.get("theme"), mem.recent(1)

    def due(kind, days):
        rows = mem.recent(1, kind)
        return not rows or now - rows[0][0] > days * DAY

    if on("THEMES") and (not theme or now - theme["at"] > 7 * DAY):
        return "theme"
    if last and last[0][1] in ("poem", "note"):  # never two non-poems in a row
        if brief_ready(mem) and now - mem.get("brief_tried", 0) > DAY:
            return "brief"
        if on("REJECTS") and due("reject", 3) and len(mem.get("rejects", [])) >= 3:
            return "reject"
        if on("DIARY") and due("diary", cfg("DIARY_EVERY_HOURS", 11.0) / 24):
            return "diary"
    return "poem"


# ---------- the loop ----------
def wait_needed(mem):
    """Seconds until posting is allowed. Hard limits the curator cannot override."""
    times, now = mem.last_24h(), time.time()
    cap = cfg("MAX_POSTS_PER_DAY", 4)
    if cap < 1:
        raise SetupError("MAX_POSTS_PER_DAY must be at least 1")
    ready = [now]
    if times:
        ready.append(times[-1] + cfg("MIN_HOURS_BETWEEN", 3.0) * HOUR)
    if len(times) >= cap:
        ready.append(times[-cap] + DAY)
    return max(ready) - now


def cycle(mem, live, kind=None):
    """One round. Returns the hours to wait before the next."""
    if STOP.exists():
        raise SetupError("STOP file found. Delete it to start again.")
    kind = kind or next_kind(mem)
    if live and kind == "brief" and not brief_ready(mem):
        raise SetupError("The live brief is written once, when the goal is reached. Leave out --live to preview it.")
    ai, x = client(), X() if live else None
    post, hours = MAKERS[kind](mem, ai)
    if not post:
        log(f"No {kind} good enough this round. Skipping.")
        return hours
    publish(mem, x, post)
    for k, v in post.get("save", {}).items():  # the story only moves on once the post is out
        mem.set(k, v)
    return max(0.5, min(24.0, hours))


def sleep_until(t):
    while time.time() < t:
        if STOP.exists():
            raise SetupError("STOP file found. Shutting down.")
        time.sleep(max(0, min(20, t - time.time())))


def run(mem, live):
    fails = 0
    log(f"Running as {persona.NAME}")
    while True:
        t = max(mem.get("next_at", 0), time.time() + wait_needed(mem))
        if t > time.time() + 60:
            log(f"Next round about {datetime.fromtimestamp(t):%a %H:%M}")
        sleep_until(t)
        try:
            hours, fails = cycle(mem, live), 0
        except SetupError:
            raise
        except Exception as e:
            fails += 1
            log(f"Error {fails}/5: {type(e).__name__}: {e}")
            if fails >= 5:
                raise SetupError("Five errors in a row. Stopping.")
            hours = 0.5
        mem.set("next_at", time.time() + hours * HOUR * random.uniform(0.85, 1.15))


def check():
    print("Sample poems:\n")
    print("\n\n".join(write_poems(n=4)))
    client().models.retrieve(cfg("CURATOR_MODEL", "gpt-6.3-astra"))
    print("\nOpenAI: OK")
    print("X: connected as @" + X().handle())


def status():
    for name, file in (("Live", "live.db"), ("Preview", "preview.db")):
        if not (HERE / file).exists():
            print(f"{name}: nothing yet")
            continue
        mem = Memory(HERE / file)
        print(f"{name}: {mem.poems()} of {goal()} poems, {mem.count()} posts in total")
        if mem.get("brief"):
            print(f"\n--- the family brief ({name.lower()}) ---\n{mem.get('brief')}\n")


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # Windows terminals choke on Chinese otherwise
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["login", "check", "status", "once", "run"])
    p.add_argument("--live", action="store_true", help="really post to X")
    p.add_argument("--kind", choices=KINDS, help="with once: force a kind of post")
    a = p.parse_args()
    try:
        load_env()
        if a.command == "login":
            return login()
        if a.command == "check":
            return check()
        if a.command == "status":
            return status()
        if a.live and persona.__name__ != "persona":
            raise SetupError("persona.py is missing. Copy persona_example.py to persona.py and make it yours.")
        mem = Memory(HERE / ("live.db" if a.live else "preview.db"))
        if a.command == "run":
            return run(mem, a.live)
        wait = wait_needed(mem) if a.live else 0
        if wait > 0:
            raise SetupError(f"Post limit reached. Try again in {wait / HOUR:.1f} hours.")
        cycle(mem, a.live, a.kind)
    except SetupError as e:
        sys.exit(f"\n{e}")
    except KeyboardInterrupt:
        sys.exit("\nStopped.")


if __name__ == "__main__":
    main()
