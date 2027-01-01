"""One child's learning record, in SQLite on the child's own Sprite."""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from datetime import date, datetime

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (
  id INTEGER PRIMARY KEY, created_at REAL, source TEXT, box_file_id TEXT,
  filename TEXT, subject TEXT, summary TEXT, page_text TEXT);
CREATE TABLE IF NOT EXISTS lessons (
  id INTEGER PRIMARY KEY, page_id INTEGER, kind TEXT, created_at REAL,
  for_date TEXT, title TEXT, body TEXT, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY, lesson_id INTEGER, idx INTEGER, topic TEXT,
  q TEXT, answer TEXT, accept TEXT, qtype TEXT, choices TEXT, hint TEXT);
CREATE TABLE IF NOT EXISTS answers (
  id INTEGER PRIMARY KEY, question_id INTEGER, created_at REAL, given TEXT,
  correct INTEGER, via TEXT, feedback TEXT);
CREATE TABLE IF NOT EXISTS topics (
  slug TEXT PRIMARY KEY, label TEXT, subject TEXT, attempts INTEGER DEFAULT 0,
  correct INTEGER DEFAULT 0, streak INTEGER DEFAULT 0, last_seen REAL, last_miss REAL);
CREATE TABLE IF NOT EXISTS reports (
  id INTEGER PRIMARY KEY, week TEXT, created_at REAL, body TEXT);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY, at REAL, kind TEXT, detail TEXT);
"""


def db_path():
    return config.data_dir() / "bixel.db"


@contextmanager
def db():
    con = sqlite3.connect(db_path())
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init() -> None:
    with db() as c:
        c.executescript(SCHEMA)


def log_event(kind: str, detail: str = "") -> None:
    with db() as c:
        c.execute("INSERT INTO events(at, kind, detail) VALUES (?,?,?)", (time.time(), kind, detail))


def today() -> str:
    return date.today().isoformat()


# ---------------------------------------------------------------- pages

def add_page(source: str, filename: str, subject: str, summary: str, page_text: str,
             box_file_id: str | None = None) -> int:
    with db() as c:
        cur = c.execute(
            "INSERT INTO pages(created_at, source, box_file_id, filename, subject, summary, page_text)"
            " VALUES (?,?,?,?,?,?,?)",
            (time.time(), source, box_file_id, filename, subject, summary, page_text))
        return cur.lastrowid


def seen_box_file(file_id: str) -> bool:
    with db() as c:
        return c.execute("SELECT 1 FROM pages WHERE box_file_id=?", (file_id,)).fetchone() is not None


# -------------------------------------------------------------- lessons

def add_lesson(kind: str, title: str, body: dict, questions: list[dict],
               page_id: int | None = None, for_date: str | None = None) -> int:
    with db() as c:
        cur = c.execute(
            "INSERT INTO lessons(page_id, kind, created_at, for_date, title, body) VALUES (?,?,?,?,?,?)",
            (page_id, kind, time.time(), for_date or today(), title, json.dumps(body)))
        lid = cur.lastrowid
        for i, q in enumerate(questions):
            c.execute(
                "INSERT INTO questions(lesson_id, idx, topic, q, answer, accept, qtype, choices, hint)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (lid, i, q.get("topic", "general"), q["q"], str(q.get("answer", "")),
                 json.dumps(q.get("accept", [])), q.get("type", "short"),
                 json.dumps(q.get("choices", [])), q.get("hint", "")))
            ensure_topic(c, q.get("topic", "general"), q.get("topic_label"), body.get("subject"))
        return lid


def lesson(lid: int) -> dict | None:
    with db() as c:
        row = c.execute("SELECT * FROM lessons WHERE id=?", (lid,)).fetchone()
        if not row:
            return None
        qs = c.execute("SELECT * FROM questions WHERE lesson_id=? ORDER BY idx", (lid,)).fetchall()
        out = dict(row)
        out["body"] = json.loads(row["body"])
        out["questions"] = []
        for q in qs:
            d = dict(q)
            d["accept"] = json.loads(q["accept"] or "[]")
            d["choices"] = json.loads(q["choices"] or "[]")
            last = c.execute("SELECT * FROM answers WHERE question_id=? ORDER BY id DESC LIMIT 1",
                             (q["id"],)).fetchone()
            d["last_answer"] = dict(last) if last else None
            out["questions"].append(d)
        return out


def lessons(limit: int = 30) -> list[dict]:
    with db() as c:
        rows = c.execute("SELECT id FROM lessons ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [lesson(r["id"]) for r in rows]


def next_lesson() -> dict | None:
    """The oldest lesson with questions still unanswered, review lessons first."""
    with db() as c:
        rows = c.execute(
            "SELECT l.id FROM lessons l WHERE l.done=0 AND l.for_date<=? "
            "ORDER BY CASE l.kind WHEN 'review' THEN 0 ELSE 1 END, l.id", (today(),)).fetchall()
    for r in rows:
        les = lesson(r["id"])
        if les and any(q["last_answer"] is None for q in les["questions"]):
            return les
    return None


def mark_done_if_complete(lid: int) -> bool:
    les = lesson(lid)
    if les and all(q["last_answer"] is not None for q in les["questions"]):
        with db() as c:
            c.execute("UPDATE lessons SET done=1 WHERE id=?", (lid,))
        return True
    return False


def question(qid: int) -> dict | None:
    with db() as c:
        q = c.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
    if not q:
        return None
    d = dict(q)
    d["accept"] = json.loads(q["accept"] or "[]")
    d["choices"] = json.loads(q["choices"] or "[]")
    return d


# --------------------------------------------------------------- topics

def ensure_topic(c, slug: str, label: str | None = None, subject: str | None = None) -> None:
    c.execute("INSERT OR IGNORE INTO topics(slug, label, subject) VALUES (?,?,?)",
              (slug, label or slug.replace("-", " "), subject or ""))


def record_answer(qid: int, given: str, correct: bool, via: str, feedback: str) -> None:
    q = question(qid)
    now = time.time()
    with db() as c:
        c.execute("INSERT INTO answers(question_id, created_at, given, correct, via, feedback)"
                  " VALUES (?,?,?,?,?,?)", (qid, now, given, int(correct), via, feedback))
        ensure_topic(c, q["topic"])
        if correct:
            c.execute("UPDATE topics SET attempts=attempts+1, correct=correct+1, streak=streak+1,"
                      " last_seen=? WHERE slug=?", (now, q["topic"]))
        else:
            c.execute("UPDATE topics SET attempts=attempts+1, streak=0, last_seen=?, last_miss=?"
                      " WHERE slug=?", (now, now, q["topic"]))


def topics() -> list[dict]:
    with db() as c:
        rows = c.execute("SELECT * FROM topics ORDER BY last_seen DESC").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["accuracy"] = (r["correct"] / r["attempts"]) if r["attempts"] else None
        out.append(d)
    return out


def weak_topics(limit: int = 3) -> list[dict]:
    """Topics the child is still shaky on: under 85% right, or missed in the
    last two days without five right answers in a row since."""
    weak = []
    now = time.time()
    for t in topics():
        if not t["attempts"]:
            continue
        recent_miss = t["last_miss"] and now - t["last_miss"] < 2 * 86400
        if t["accuracy"] < 0.85 or (recent_miss and t["streak"] < 5):
            weak.append(t)
    weak.sort(key=lambda t: (t["accuracy"], -(t["last_miss"] or 0)))
    return weak[:limit]


def mistakes(topic: str, limit: int = 5) -> list[dict]:
    with db() as c:
        rows = c.execute(
            "SELECT q.q, q.answer, a.given FROM answers a JOIN questions q ON q.id=a.question_id "
            "WHERE q.topic=? AND a.correct=0 ORDER BY a.id DESC LIMIT ?", (topic, limit)).fetchall()
    return [dict(r) for r in rows]


# -------------------------------------------------------------- reports

def answers_between(start: float, end: float) -> list[dict]:
    with db() as c:
        rows = c.execute(
            "SELECT a.*, q.topic, q.q, q.answer FROM answers a JOIN questions q ON q.id=a.question_id "
            "WHERE a.created_at BETWEEN ? AND ? ORDER BY a.id", (start, end)).fetchall()
    return [dict(r) for r in rows]


def save_report(week: str, body: str) -> None:
    with db() as c:
        c.execute("INSERT INTO reports(week, created_at, body) VALUES (?,?,?)", (week, time.time(), body))


def latest_report() -> dict | None:
    with db() as c:
        r = c.execute("SELECT * FROM reports ORDER BY id DESC LIMIT 1").fetchone()
    return dict(r) if r else None


def recent_events(limit: int = 20) -> list[dict]:
    with db() as c:
        rows = c.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [{**dict(r), "when": datetime.fromtimestamp(r["at"]).strftime("%a %H:%M")} for r in rows]


def stats() -> dict:
    with db() as c:
        n_pages = c.execute("SELECT COUNT(*) FROM pages").fetchone()[0]
        n_lessons = c.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
        n_ans = c.execute("SELECT COUNT(*), COALESCE(SUM(correct),0) FROM answers").fetchone()
    return {"pages": n_pages, "lessons": n_lessons, "answers": n_ans[0], "correct": n_ans[1]}


def wipe() -> None:
    """Delete everything about this child (parent's right to delete)."""
    p = db_path()
    if p.exists():
        p.unlink()
    for f in (config.data_dir() / "pages").glob("*") if (config.data_dir() / "pages").exists() else []:
        f.unlink()
    init()
