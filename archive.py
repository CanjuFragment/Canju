"""Turn what the account has posted, and everything the daughter wrote, into readable pages.

  python archive.py

fragments/week-01.md   what was posted
drafts/week-01.md      every draft she wrote that week, with what became of each one

Private notes, replies and the curator's plans are never included.
"""
import re, sqlite3, sys
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
FATES = {"kept": "chosen", "reject": "rejected", "passed over": "passed over",
         "filtered": "too short, too repetitive or already used"}


def key(text):
    return "".join(re.findall(r"\w+", text.lower()))


def week_of(at, start):
    return (datetime.fromtimestamp(at).date() - start).days // 7 + 1


def heading(week, start, title):
    first = start + timedelta(days=7 * (week - 1))
    return f"# {title}, week {week}\n\n{first:%d %B} to {first + timedelta(days=6):%d %B %Y}\n\n"


def fragments(posts, sizes, start):
    """posts: (time, kind, text, x_id, key), oldest first. sizes: poem key -> drafts that round."""
    weeks, poems = {}, 0
    for at, kind, text, x_id, k in posts:
        body = "\n".join(f"> {line}  " if line else ">" for line in text.splitlines())
        parts = weeks.setdefault(week_of(at, start), [])
        if kind == "note":
            parts.append("*note*\n\n" + body)
            continue
        poems += kind == "poem"
        name = f"fragment {poems:03d}" if kind == "poem" else kind
        chosen = f" · chosen from {sizes[k]} drafts" if kind == "poem" and k in sizes else ""
        parts.append(f"### {name}\n\n[{datetime.fromtimestamp(at):%d %B %Y, %H:%M}]"
                     f"(https://x.com/i/web/status/{x_id}){chosen}\n\n{body}")
    return {w: heading(w, start, "fragments") + "\n\n".join(p) + "\n" for w, p in weeks.items()}


def drafts(rows, numbers, start):
    """rows: (round, opening, text, fate, why), oldest first. numbers: poem key -> fragment number."""
    rounds = {}
    for at, opening, text, fate, why in rows:
        rounds.setdefault((at, opening), []).append((text, fate, why))
    weeks = {}
    for (at, opening), batch in rounds.items():
        out = [f"### {datetime.fromtimestamp(at):%d %B, %H:%M}\n\n{len(batch)} drafts"
               + (f", opening with {opening}" if opening else "")
               + ("" if any(f == "kept" for _, f, _ in batch) else ". None chosen.")]
        for fate, label in FATES.items():
            safe = lambda t: re.sub(r"([*_`#\[\]<>|\\~])", r"\\\1", t).replace("\n", " / ")
            lines = [safe(t) + (f"  \n  *{safe(w)}*" if w else "") for t, f, w in batch if f == fate]
            if not lines:
                continue
            if fate == "kept":
                n = numbers.get(key(next(t for t, f, _ in batch if f == "kept")))
                label += f", posted as fragment {n:03d}" if n else ", not posted"
            out.append(f"**{label}**\n\n" + "\n".join(f"- {l}" for l in lines))
        weeks.setdefault(week_of(at, start), []).append("\n\n".join(out))
    return {w: heading(w, start, "everything she wrote") + "\n\n".join(p) + "\n" for w, p in weeks.items()}


def main():
    if not (HERE / "live.db").exists():
        sys.exit("No live posts yet.")
    db = sqlite3.connect(HERE / "live.db")
    posts = db.execute("SELECT at, kind, text, x_id, key FROM posts WHERE status='posted' AND kind!='reply'"
                       " ORDER BY id").fetchall()
    if not posts:
        sys.exit("No live posts yet.")
    try:
        why = "why" if "why" in [r[1] for r in db.execute("PRAGMA table_info(drafts)")] else "NULL"
        rows = db.execute(f"SELECT round, opening, text, fate, {why} FROM drafts ORDER BY id").fetchall()
    except sqlite3.OperationalError:
        rows = []  # from before drafts were saved
    start = datetime.fromtimestamp(posts[0][0]).date()
    numbers = {p[4]: i for i, p in enumerate((p for p in posts if p[1] == "poem"), 1)}
    count = {}
    for at, *_ in rows:
        count[at] = count.get(at, 0) + 1
    sizes = {key(text): count[at] for at, _, text, fate, _ in rows if fate == "kept"}
    for folder, pages in (("fragments", fragments(posts, sizes, start)), ("drafts", drafts(rows, numbers, start))):
        for week, page in pages.items():
            path = HERE / folder / f"week-{week:02d}.md"
            path.parent.mkdir(exist_ok=True)
            path.write_text(page, encoding="utf-8")
            print(f"Wrote {folder}/{path.name}")
    cats = sum("貓" in text for _, _, text, *_ in rows)
    print(f"{len(rows)} drafts so far" + (f", {cats} with a cat in them" if cats else ", no cat yet"))


if __name__ == "__main__":
    main()
