"""The open demo. Each visitor gets their own copy of Amina's tutor, already a week in,
and every call that costs money passes a limit first.

Switched on with BIXEL_DEMO=1. A copy is a folder with its own database and its own
Pinecone namespace, so visitors never see each other's answers or the Sprite's real child.
"""
from __future__ import annotations

import hashlib
import logging
import re
import secrets
import shutil
import sqlite3
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

from . import config, memory, store

log = logging.getLogger("bixel.demo")
COOKIE = "bixel_demo"
KEEP = 48 * 3600     # a copy is deleted this long after it was last used
MAX_COPIES = 80      # Pinecone's free plan allows 100 namespaces

# One visitor, one address per day, everyone per day, everyone ever.
LIMITS = {
    "visit": (None, 30, 200, 2000),          # new copies
    "lesson": (6, 24, 60, 400),              # a lesson or review written by the model
    "note": (25, 80, 400, 3000),             # feedback on a wrong answer, the report's note
    "voice": (8000, 24000, 40000, 200000),   # characters read aloud
    "listen": (20, 60, 200, 1500),           # spoken answers, one for every 10 seconds of sound
    "search": (30, 90, 600, 5000),           # memory searches
    "pin": (None, 20, None, None),           # wrong PINs
}
SAY = {
    "visit": "The demo has had all the visitors it can take today. Please try again tomorrow.",
    "lesson": "The demo has written all the lessons it can for now. Everything already here still works.",
    "listen": "The demo has heard all the spoken answers it can for now. Please type or tap instead.",
}


class Over(RuntimeError):
    """A demo limit has been reached."""
    def __init__(self, kind: str):
        self.kind = kind
        super().__init__(SAY.get(kind, "The demo limit for this has been reached."))


def on() -> bool:
    return config.env("BIXEL_DEMO") == "1"


# ------------------------------------------------------------------- limits

@contextmanager
def _usage():
    root = config.HOME / "demo"
    root.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(root / "usage.db", timeout=10, isolation_level=None)
    try:
        con.execute("CREATE TABLE IF NOT EXISTS used (day TEXT, who TEXT, kind TEXT, n INTEGER,"
                    " PRIMARY KEY (day, who, kind))")
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def _who() -> tuple[str | None, str]:
    day = f"{datetime.now(timezone.utc):%Y-%m-%d}"
    # The address is stored only as a hash that changes every day.
    addr = hashlib.sha256(f"{config.SECRET}:{day}:{config.ADDRESS.get()}".encode()).hexdigest()[:16]
    return config.COPY.get(), addr


def count(kind: str, n: int = 1, check: bool = True) -> None:
    """Add n to what has been used, or raise Over and add nothing.
    check=False is for a cost only known afterwards, which always counts."""
    mine, addr = _who()
    day = f"{datetime.now(timezone.utc):%Y-%m-%d}"
    per_copy, per_addr, per_day, ever = LIMITS[kind]
    with _usage() as c:
        def used(sql, *a):
            return c.execute("SELECT COALESCE(SUM(n),0) FROM used WHERE kind=? AND " + sql, (kind, *a)).fetchone()[0]
        over = ((mine and per_copy is not None and used("who=?", f"copy:{mine}") + n > per_copy)
                or (per_addr is not None and used("who=? AND day=?", f"addr:{addr}", day) + n > per_addr)
                or (per_day is not None and used("who='all' AND day=?", day) + n > per_day)
                or (ever is not None and used("who='all'") + n > ever))
        if over and check:
            raise Over(kind)
        for who in filter(None, (mine and f"copy:{mine}", f"addr:{addr}", "all")):
            c.execute("INSERT INTO used VALUES (?,?,?,?) ON CONFLICT DO UPDATE SET n=n+excluded.n",
                      (day, who, kind, n))


def spend(kind: str, n: int = 1, check: bool = True) -> None:
    """Called before every paid request. Only visitors' copies are limited."""
    if config.COPY.get():
        count(kind, n, check)


# ------------------------------------------------------------------- copies

def folder(copy_id: str | None):
    if not copy_id or not re.fullmatch(r"[A-Za-z0-9_-]{22}", copy_id):
        return None
    p = config.HOME / "demo" / "copies" / copy_id
    return p if (p / "bixel.db").exists() else None


def create() -> str:
    count("visit")
    copy_id = secrets.token_urlsafe(16)
    (config.HOME / "demo" / "copies" / copy_id).mkdir(parents=True)
    with config.using(copy_id):
        _fill()
    return copy_id


def remember_sample(copy_id: str) -> None:
    """Runs after the page is sent: put the sample week's slips into Pinecone, clear old copies."""
    with config.using(copy_id):
        for m in store.mistakes("multiplication-7s", 5):
            memory.remember(f"sample-{hashlib.md5(m['q'].encode()).hexdigest()[:8]}",
                            f"Mistake on multiplication-7s: asked '{m['q']}', answered '{m['given']}', "
                            f"right answer '{m['answer']}'.", "mistake", "multiplication-7s")
        memory.remember("sample-time", "Lesson 'What time is it?' (Maths): Reading o'clock and half past. "
                        "Amina got every question right.", "lesson", "telling-the-time")
    clear_old()


def clear_old() -> None:
    root = config.HOME / "demo" / "copies"
    found = sorted((p for p in root.iterdir() if (p / "bixel.db").exists()),
                   key=lambda p: (p / "bixel.db").stat().st_mtime, reverse=True)
    for i, p in enumerate(found):
        if i >= MAX_COPIES or time.time() - (p / "bixel.db").stat().st_mtime > KEEP:
            with config.using(p.name):
                memory.forget_all()
            shutil.rmtree(p, ignore_errors=True)


def sprite_log(limit: int = 6) -> list[dict]:
    """What this Sprite's own automations did, for the demo's proof list."""
    with config.using(None):
        return [e for e in store.recent_events(200) if e["kind"] in ("checkpoint", "box", "report")][:limit]


# ------------------------------------------------------------- the sample week

SEVENS = {"topic": "multiplication-7s", "topic_label": "7 times table"}
CLOCK = {"topic": "telling-the-time", "topic_label": "Telling the time"}
PLURAL = {"topic": "plural-nouns", "topic_label": "Plural nouns"}

WEEK = [
    (3, "The 7 times table",
     {"subject": "Maths", "summary": "Practising the 7 times table.",
      "explain": "7 times 3 means 3 groups of 7. Count up in sevens to find it: 7, 14, 21.",
      "example": "3 cats with 7 kittens each is 7, 14, 21 kittens.",
      "fun_fact": "A ladybird often has 7 spots."},
     [("What is 7 x 2?", "14", "14", SEVENS), ("What is 7 x 6?", "42", "36", SEVENS),
      ("What is 7 x 5?", "35", "35", SEVENS), ("What is 7 x 8?", "56", "54", SEVENS),
      ("What is 7 x 10?", "70", "70", SEVENS)]),
    (2, "What time is it?",
     {"subject": "Maths", "summary": "Reading o'clock and half past.",
      "explain": "The short hand shows the hour. When the long hand points to 6, it is half past.",
      "example": "Football starts when the short hand is past 4 and the long hand is on 6: half past 4.",
      "fun_fact": "The long hand goes round 24 times a day."},
     [("The long hand is on 12 and the short hand is on 3. What hour is it?", "3", "3", CLOCK),
      ("How many minutes are in one hour?", "60", "60", CLOCK),
      ("How many minutes are in half an hour?", "30", "30", CLOCK),
      ("Which number does the long hand point to at half past?", "6", "6", CLOCK),
      ("It is 2 o'clock. What hour will it be in 3 hours?", "5", "5", CLOCK)]),
    (0, "One cat, two cats",
     {"subject": "English", "summary": "Making words that mean more than one.",
      "explain": "When there is more than one, most words just take an s: one cat, two cats. "
                 "Words that end in x, ch or sh take es: one fox, two foxes.",
      "example": "One football boot, two football boots. One lunch box, two lunch boxes.",
      "fun_fact": "One sheep, two sheep. Some words never change."},
     [("One dog, two ____", "dogs", None, {**PLURAL, "type": "choice", "choices": ["dogs", "doges", "dog"]}),
      ("One box, three ____", "boxes", None, {**PLURAL, "type": "choice", "choices": ["boxs", "boxes", "box"]}),
      ("Write the word for more than one brush.", "brushes", None, PLURAL),
      ("What is 7 x 6?", "42", None, {**SEVENS, "hint": "Count up in sevens, 6 times."}),
      ("What is 8 x 7?", "56", None, {**SEVENS, "hint": "It is the same as 7 x 8."})]),
]


def _fill() -> None:
    store.init()
    config.Kid(name="Amina", age=8, grade="Primary 3", interests=["cats", "football"]).save()
    now = time.time()
    for ago, title, body, questions in WEEK:
        day = date.today() - timedelta(days=ago)
        at = now - ago * 86400
        body = {**body, "revisits": ["multiplication-7s"] if ago == 0 else []}
        lid = store.add_lesson("page", title, body, [{"q": q, "answer": a, **extra} for q, a, _, extra in questions],
                               for_date=day.isoformat())
        for q, (_, answer, given, _) in zip(store.lesson(lid)["questions"], questions):
            if given is not None:
                store.record_answer(q["id"], given, given == answer, "text", "")
        store.mark_done_if_complete(lid)
        with store.db() as c:
            c.execute("UPDATE lessons SET created_at=? WHERE id=?", (at, lid))
            c.execute("UPDATE answers SET created_at=? WHERE question_id IN (SELECT id FROM questions WHERE lesson_id=?)",
                      (at, lid))
    week = f"{date.today() - timedelta(days=1):%G-W%V}"
    store.save_report(week, f"# Amina's week so far ({week})\n\n- Lessons: 2\n- Questions answered: 10, right: 8 (80%)\n"
                      "- Getting strong at: telling the time\n- Still practising: 7 times table\n")
    store.log_event("demo", "Sample week loaded. Amina is invented.")


def sample_texts() -> set[str]:
    return {t for _, title, body, qs in WEEK for t in
            [lesson_speech(title, body), *(q for q, *_ in qs)]}


def lesson_speech(title: str, body: dict) -> str:
    return " ".join(f"{title}. {body.get('explain', '')} {body.get('example', '')}".split())


# -------------------------------------------------------------- what to try next

def guide() -> dict:
    """The next thing to try, shown in the strip on every demo page."""
    with store.db() as c:
        made = c.execute("SELECT id, done FROM lessons WHERE page_id IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
        answers = c.execute("SELECT COUNT(*) FROM answers").fetchone()[0]
    if not made and answers <= 10:
        return {"n": 1, "text": "Be Amina: answer her questions and get one wrong on purpose.", "href": "/", "go": "Her lesson"}
    if not made:
        return {"n": 2, "text": "Be the parent: turn a workbook page into tomorrow's lesson.", "href": "/parent", "go": "Parent's page"}
    if not made["done"]:
        return {"n": 3, "text": "Play the new lesson. It goes back over what she got wrong.",
                "href": f"/lesson/{made['id']}", "go": "New lesson"}
    return {"n": 4, "text": "Search her memory, make a review and write the Friday report.", "href": "/parent", "go": "Parent's page"}
