"""The teaching brain: page -> lesson + quiz, grading, weak topics, tomorrow's plan,
and the Friday report."""
from __future__ import annotations

import hashlib
import json
import logging
import random
import re
import time
from datetime import date, datetime, timedelta

from . import config, demo, gateway, memory, store

log = logging.getLogger("bixel.tutor")

SYSTEM = """You are a warm, patient home tutor for one child. You teach from the
child's own school workbook page. You write at the child's reading level, one idea
at a time, with a friendly example from their interests. Never shame a mistake.
Topic slugs are short, lowercase, hyphenated and stable across days
(for example "multiplication-7s", "plural-nouns", "parts-of-a-plant")."""

LESSON_SPEC = """Return JSON with exactly these keys:
{
 "subject": "Maths | English | Science | ...",
 "page_text": "what the page says, transcribed briefly (max 600 chars)",
 "summary": "one sentence a parent would understand",
 "title": "lesson title for the child (max 8 words)",
 "explain": "the lesson, max 120 words, at the child's level",
 "example": "one worked example using the child's interests",
 "fun_fact": "one short related fun fact",
 "questions": [
   {"q": "...", "answer": "...", "accept": ["other correct forms"],
    "type": "short" or "choice", "choices": ["only for choice"],
    "topic": "slug", "topic_label": "Human label", "hint": "one gentle hint"}
 ]
}
Write exactly 5 questions. Answers must be short (a number, a word or a short phrase)
so they can be spoken aloud. """


def _kid_block(kid: config.Kid) -> str:
    return (f"Child: {kid.name}, age {kid.age}, {kid.grade}. Reading level: {kid.reading_level}. "
            f"Likes: {', '.join(kid.interests)}.")


def _weak_block() -> tuple[str, list[dict]]:
    weak = store.weak_topics()
    if not weak:
        return "The child has no weak topics yet.", []
    lines = []
    for t in weak:
        miss = store.mistakes(t["slug"], 3)
        ex = "; ".join(f'asked "{m["q"]}" said "{m["given"]}" (right: {m["answer"]})' for m in miss)
        pct = int(100 * (t["accuracy"] or 0))
        lines.append(f'- {t["slug"]} ({t["label"]}): {pct}% right. Recent slips: {ex or "none logged"}')
    return "Weak topics to revisit:\n" + "\n".join(lines), weak


# ------------------------------------------------------------- page -> lesson

def lesson_from_page(image: bytes | None, filename: str, image_type: str = "image/jpeg",
                     typed_text: str = "", source: str = "upload",
                     box_file_id: str | None = None) -> int:
    """Read one workbook page and write today's lesson and quiz for this child."""
    kid = config.Kid.load()
    weak_text, weak = _weak_block()
    past = memory.recall((typed_text or filename) + " " + " ".join(t["slug"] for t in weak), 4)
    past_text = "\n".join(f"- {p['text'][:160]}" for p in past) or "none"

    if gateway.model_mode() == "mock":
        plan = _mock_lesson(typed_text or filename, kid, weak)
    else:
        prompt = (f"{_kid_block(kid)}\n\n{weak_text}\n\nRelated things this child did before:\n"
                  f"{past_text}\n\nHere is today's workbook page"
                  + (f" (the parent typed: {typed_text!r})" if typed_text else "") + ".\n"
                  "Teach it. Make 3 questions about today's page and 2 that revisit the weakest "
                  "topic above (if there is none, make all 5 about the page).\n" + LESSON_SPEC)
        plan = gateway.ask_model_json(SYSTEM, prompt, image=image, image_type=image_type)

    page_id = store.add_page(source, filename, plan.get("subject", ""), plan.get("summary", ""),
                             plan.get("page_text", typed_text), box_file_id)
    if image:
        d = config.data_dir() / "pages"
        d.mkdir(exist_ok=True)
        (d / f"{page_id}-{re.sub(r'[^A-Za-z0-9._-]', '_', filename)}").write_bytes(image)

    body = {k: plan.get(k, "") for k in ("subject", "summary", "explain", "example", "fun_fact")}
    body["revisits"] = [t["slug"] for t in weak]
    lid = store.add_lesson("page", plan.get("title", "Today's lesson"), body,
                           plan.get("questions", [])[:5], page_id=page_id)
    memory.remember(f"lesson-{lid}", f"Lesson '{plan.get('title')}' ({body['subject']}): "
                    f"{body['summary']} {body['explain'][:300]}", "lesson",
                    (plan.get("questions") or [{}])[0].get("topic", ""))
    store.log_event("lesson", f"New lesson from {source}: {plan.get('title')}")
    return lid


# ------------------------------------------------------------------ grading

def _norm(s: str) -> str:
    s = s.lower().strip()
    words = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
             "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11",
             "twelve": "12"}
    s = re.sub(r"[^\w\s./-]", "", s)
    s = " ".join(words.get(w, w) for w in s.split())
    s = re.sub(r"^(the|a|an|it is|its|it's|i think|um|uh)\s+", "", s)
    return s.strip(" .")


def _as_number(s: str):
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def speech(text: str) -> bytes | None:
    """Read a lesson, a question or feedback aloud. Anything else is refused, so the
    page can't be used as a free voice service. Each line is only made once."""
    text = " ".join(text.split())
    shared = config.COPY.get() and text in {t[:1800] for t in demo.sample_texts()}
    if not shared and not _is_ours(text):
        return None
    folder = (config.HOME / "demo" if shared else config.data_dir()) / "voice"
    f = folder / (hashlib.sha256(text.encode()).hexdigest()[:32] + ".mp3")
    if f.exists():
        return f.read_bytes()
    audio = gateway.speak(text)
    if audio:
        folder.mkdir(parents=True, exist_ok=True)
        f.write_bytes(audio)
    return audio


def _is_ours(text: str) -> bool:
    with store.db() as c:
        said = [r[0] for r in c.execute("SELECT q FROM questions UNION SELECT feedback FROM answers")]
        said += [demo.lesson_speech(r["title"], json.loads(r["body"])) for r in c.execute("SELECT title, body FROM lessons")]
    return any(text == " ".join((s or "").split())[:1800].strip() for s in said if s)


def grade(qid: int, given: str, via: str = "text") -> dict:
    q = store.question(qid)
    if not q:
        raise KeyError(qid)
    kid = config.Kid.load()
    g = _norm(given)
    accepted = [_norm(a) for a in [q["answer"], *q["accept"]] if a]
    correct = g in accepted
    if not correct:
        gn = _as_number(g)
        if gn is not None and any(_as_number(a) == gn for a in accepted):
            correct = True
        elif any(a and (a in g.split() or g.endswith(" " + a)) for a in accepted):
            correct = True   # "I think it's 56" or "the answer is roots"
    feedback = ""
    if not correct and g and gateway.model_mode() != "mock":
        try:
            j = gateway.ask_model_json(
                SYSTEM,
                f"{_kid_block(kid)}\nQuestion: {q['q']}\nExpected answer: {q['answer']} "
                f"(also fine: {q['accept']})\nThe child said: {given!r} (via {via}).\n"
                'Be fair about spelling and speech-to-text slips, but not about wrong facts. '
                'Return {"correct": true/false, "feedback": "one kind sentence for the child"}.',
                max_tokens=300)
            correct = bool(j.get("correct"))
            feedback = j.get("feedback", "")
        except Exception as e:  # noqa: BLE001
            log.warning("model grading failed: %s", e)
    if not feedback:
        feedback = (random.choice(["Yes! Well done.", "Correct, great thinking!", "Spot on!"])
                    if correct else f"Nice try. The answer is {q['answer']}. "
                    + (f"Tip: {q['hint']}" if q.get("hint") else "We'll practise this again."))
    store.record_answer(qid, given, correct, via, feedback)
    if not correct:
        memory.remember(f"miss-{qid}-{int(time.time())}",
                        f"Mistake on {q['topic']}: asked '{q['q']}', answered '{given}', "
                        f"right answer '{q['answer']}'.", "mistake", q["topic"])
    done = store.mark_done_if_complete(q["lesson_id"])
    return {"correct": correct, "feedback": feedback, "answer": q["answer"], "lesson_done": done}


# ---------------------------------------------------------- tomorrow's plan

def plan_tomorrow(for_date: str | None = None) -> int | None:
    """Nightly: turn today's slips into a short review quiz for tomorrow."""
    for_date = for_date or (date.today() + timedelta(days=1)).isoformat()
    weak_text, weak = _weak_block()
    if not weak:
        store.log_event("plan", "No weak topics, no review needed")
        return None
    kid = config.Kid.load()
    if gateway.model_mode() == "mock":
        plan = _mock_review(weak)
    else:
        plan = gateway.ask_model_json(
            SYSTEM,
            f"{_kid_block(kid)}\n\n{weak_text}\n\nWrite a 3-minute warm-up review for tomorrow "
            "that reteaches the weakest topic a new way (different numbers/words than the slips) "
            "and checks it. Use the same topic slugs.\n" + LESSON_SPEC)
    body = {k: plan.get(k, "") for k in ("subject", "summary", "explain", "example", "fun_fact")}
    body["revisits"] = [t["slug"] for t in weak]
    lid = store.add_lesson("review", plan.get("title", "Warm-up review"), body,
                           plan.get("questions", [])[:5], for_date=for_date)
    store.log_event("plan", f"Review for {for_date}: {', '.join(t['label'] for t in weak)}")
    return lid


# ------------------------------------------------------------ friday report

def weekly_report(end: datetime | None = None) -> str:
    end = end or datetime.now()
    start = end - timedelta(days=7)
    kid = config.Kid.load()
    rows = store.answers_between(start.timestamp(), end.timestamp())
    by_topic: dict[str, list[int]] = {}
    for r in rows:
        by_topic.setdefault(r["topic"], []).append(r["correct"])
    total = len(rows)
    right = sum(r["correct"] for r in rows)
    strong = [t for t, v in by_topic.items() if len(v) >= 2 and sum(v) / len(v) >= 0.8]
    weak = [t["label"] for t in store.weak_topics(5)]
    with store.db() as c:
        n_lessons = c.execute("SELECT COUNT(*) FROM lessons WHERE created_at BETWEEN ? AND ?",
                              (start.timestamp(), end.timestamp())).fetchone()[0]
    week = end.strftime("%G-W%V")
    lines = [f"# {kid.name}'s week ({week})", "",
             f"- Lessons: {n_lessons}",
             f"- Questions answered: {total}, right: {right}" + (f" ({round(100*right/total)}%)" if total else ""),
             f"- Getting strong at: {', '.join(s.replace('-', ' ') for s in strong) or 'too early to say'}",
             f"- Still practising: {', '.join(weak) or 'nothing flagged'}", ""]
    if gateway.model_mode() != "mock" and total:
        try:
            note = gateway.ask_model(
                SYSTEM, f"{_kid_block(kid)}\nThis week: {json.dumps(by_topic)} (1=right, 0=wrong). "
                f"Weak: {weak}. Write 3 short sentences for the parent: what went well, what to "
                "practise, and one 5-minute activity to do together at home. Plain text.",
                max_tokens=300)
            lines += ["## Note for you", note.strip()]
        except Exception as e:  # noqa: BLE001
            log.warning("report note failed: %s", e)
    body = "\n".join(lines)
    store.save_report(week, body)
    store.log_event("report", f"Weekly report {week}")
    return body


# ------------------------------------------------------------- mock brains

def _mock_lesson(text: str, kid: config.Kid, weak: list[dict]) -> dict:
    """Deterministic stand-in so the flow runs with no model. Handles times
    tables well enough for a demo; anything else becomes a reading check."""
    t = text.lower()
    m = re.search(r"(\d+)\s*(?:x|times|×)", t) or re.search(r"(\d+)s? times table", t)
    qs: list[dict] = []
    if m or "times" in t or "multipl" in t:
        n = int(m.group(1)) if m else 7
        rng = random.Random(n + len(text))
        picks = rng.sample(range(3, 13), 5 - min(2, len(weak)))
        for b in picks:
            qs.append({"q": f"What is {n} × {b}?", "answer": str(n * b), "topic": f"multiplication-{n}s",
                       "topic_label": f"{n} times table", "hint": f"Count up in {n}s {b} times."})
        plan = {"subject": "Maths", "title": f"The {n} times table",
                "summary": f"Practising the {n} times table.",
                "explain": f"Times means 'groups of'. {n} × 3 means three groups of {n}. "
                           f"You can count up in {n}s to find the answer.",
                "example": f"If {kid.name} has 3 bags with {n} {kid.interests[0]} in each, "
                           f"that is {n} + {n} + {n} = {3*n}.",
                "fun_fact": "Multiplying in any order gives the same answer: 3 × 4 = 4 × 3.",
                "page_text": text}
    else:
        sentences = [s.strip() for s in re.split(r"[.!?\n]", text) if len(s.split()) >= 3][:3]
        for s in sentences or ["Plants need water and sunlight to grow"]:
            words = s.split()
            key = max(words, key=len)
            qs.append({"q": "Fill the gap: " + s.replace(key, "____", 1), "answer": key.strip(",;:"),
                       "topic": "reading-" + re.sub(r"\W+", "-", key.lower()).strip("-"),
                       "topic_label": f"Reading: {key}", "hint": "Look back at the page."})
        plan = {"subject": "English", "title": "Reading check", "summary": "Reading the page closely.",
                "explain": "Read each sentence slowly. The missing word is on the page.",
                "example": "", "fun_fact": "Reading aloud helps you remember.", "page_text": text}
    for t_ in weak[:1]:
        for mm in store.mistakes(t_["slug"], 2):
            qs.append({"q": mm["q"], "answer": mm["answer"], "topic": t_["slug"],
                       "topic_label": t_["label"], "hint": "We practised this before."})
    plan["questions"] = qs[:5]
    return plan


def _mock_review(weak: list[dict]) -> dict:
    t = weak[0]
    qs = []
    m = re.match(r"multiplication-(\d+)s", t["slug"])
    if m:
        n = int(m.group(1))
        missed = {int(re.findall(r"× (\d+)", x["q"])[0]) for x in store.mistakes(t["slug"], 5)
                  if re.findall(r"× (\d+)", x["q"])}
        for b in sorted(missed)[:2] + [b for b in (4, 6, 8) if b not in missed][:3 - min(2, len(missed))]:
            qs.append({"q": f"What is {b} × {n}?", "answer": str(n * b), "topic": t["slug"],
                       "topic_label": t["label"], "hint": f"Same as {n} × {b}."})
    else:
        for mm in store.mistakes(t["slug"], 3):
            qs.append({"q": mm["q"], "answer": mm["answer"], "topic": t["slug"], "topic_label": t["label"]})
    return {"subject": "Review", "title": f"Warm-up: {t['label']}",
            "summary": f"Revisiting {t['label']} after yesterday's slips.",
            "explain": f"Yesterday {t['label']} was tricky. Let's try it a new way, slowly.",
            "example": "", "fun_fact": "Your brain grows when you practise hard things.",
            "questions": qs}
