"""Turn what the account has posted into one readable page per week, in fragments/.

  python archive.py

It only includes posts that are already public. Private notes, replies and drafts stay out.
"""
import sqlite3, sys
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent


def pages(rows):
    """rows: (time, kind, text, x_id), oldest first. Returns {week number: page}."""
    start = datetime.fromtimestamp(rows[0][0]).date()
    weeks, poems = {}, 0
    for at, kind, text, x_id in rows:
        when = datetime.fromtimestamp(at)
        week = (when.date() - start).days // 7 + 1
        body = "\n".join(f"> {line}  " if line else ">" for line in text.splitlines())
        if kind == "note":
            weeks.setdefault(week, []).append("*note*\n\n" + body)
            continue
        poems += kind == "poem"
        name = f"fragment {poems:03d}" if kind == "poem" else kind
        weeks.setdefault(week, []).append(
            f"### {name}\n\n[{when:%d %B %Y, %H:%M}](https://x.com/i/web/status/{x_id})\n\n{body}")
    out = {}
    for week, parts in weeks.items():
        first = start + timedelta(days=7 * (week - 1))
        out[week] = (f"# week {week}\n\n{first:%d %B} to {first + timedelta(days=6):%d %B %Y}\n\n"
                     + "\n\n".join(parts) + "\n")
    return out


def main():
    db = HERE / "live.db"
    if not db.exists():
        sys.exit("No live posts yet.")
    rows = sqlite3.connect(db).execute(
        "SELECT at, kind, text, x_id FROM posts WHERE status='posted' AND kind!='reply' ORDER BY id").fetchall()
    if not rows:
        sys.exit("No live posts yet.")
    folder = HERE / "fragments"
    folder.mkdir(exist_ok=True)
    for week, page in pages(rows).items():
        path = folder / f"week-{week:02d}.md"
        path.write_text(page, encoding="utf-8")
        print(f"Wrote fragments/{path.name}")


if __name__ == "__main__":
    main()
