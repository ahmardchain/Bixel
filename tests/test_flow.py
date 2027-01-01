"""End-to-end run with every service in mock mode (no accounts needed).

    BIXEL_HOME=$(mktemp -d) python -m pytest -q tests  (or: python tests/test_flow.py)
"""
import os
import re
import tempfile

os.environ.setdefault("BIXEL_HOME", tempfile.mkdtemp())
for s in ("ANTHROPIC", "DEEPGRAM", "BOX", "BOX_UPLOAD", "PINECONE", "PINECONE_INDEX"):
    os.environ.pop(f"BIXEL_{s}_URL", None)
    os.environ.pop(f"BIXEL_{s}_KEY", None)
os.environ["BIXEL_PARENT_PIN"] = "4321"

from fastapi.testclient import TestClient  # noqa: E402

from bixel import cli, config, store, tutor  # noqa: E402
from bixel.web import app  # noqa: E402


def test_whole_day():
    cli.main(["init", "--name", "Amina", "--age", "8", "--likes", "cats,football"])
    c = TestClient(app)

    assert "No new lesson yet" in c.get("/").text
    assert c.get("/parent", follow_redirects=False).status_code == 303
    assert "/parent?" not in c.post("/parent/login", data={"pin": "0000"}, follow_redirects=False).headers["location"]
    r = c.post("/parent/login", data={"pin": "4321"}, follow_redirects=False)
    assert r.headers["location"] == "/parent"
    c.cookies.update(r.cookies)

    r = c.post("/parent/page", data={"typed": "Workbook p.42: the 7 times table"}, follow_redirects=False)
    assert "Lesson+ready" in r.headers["location"]

    page = c.get("/").text
    assert "The 7 times table" in page
    qids = [int(x) for x in re.findall(r'data-qid="(\d+)"', page)]
    assert len(qids) == 5

    # Amina gets the first one wrong, the rest right.
    les = store.next_lesson()
    results = []
    for i, q in enumerate(les["questions"]):
        given = "12" if i == 0 else ("the answer is " + q["answer"] if i == 1 else q["answer"])
        results.append(c.post("/api/answer", json={"qid": q["id"], "text": given}).json())
    assert results[0]["correct"] is False and all(r["correct"] for r in results[1:])
    assert results[-1]["lesson_done"] is True

    weak = store.weak_topics()
    assert weak and weak[0]["slug"] == "multiplication-7s"

    # Nightly: tomorrow's review revisits the slip.
    cli.main(["nightly"])
    les_all = store.lessons()
    review = [l for l in les_all if l["kind"] == "review"]
    assert review, "a review lesson should be planned"
    missed_q = les["questions"][0]["q"]             # e.g. "What is 7 × 9?"
    b = re.findall(r"× (\d+)", missed_q)[0]
    assert any(f"{b} × 7" in q["q"] for q in review[0]["questions"])

    # Tomorrow's page lesson also weaves the slip back in.
    c.post("/parent/page", data={"typed": "Science: plants need water and sunlight to grow tall."})
    newest = store.lessons(1)[0]
    assert "multiplication-7s" in newest["body"]["revisits"]

    # Friday report and the parent page.
    rep = tutor.weekly_report()
    assert "Amina's week" in rep and "Still practising" in rep
    p = c.get("/parent").text
    assert "7 times table" in p and "Friday report" in p

    # Voice answer in mock mode asks to retry, never stores audio.
    r = c.post("/api/answer-voice", data={"qid": qids[0]}, files={"audio": ("a.webm", b"xx", "audio/webm")}).json()
    assert r["retry"] is True
    assert not list(config.data_dir().glob("**/*.webm"))

    # Parent can erase everything.
    c.post("/parent/wipe", data={"confirm": "DELETE"})
    assert store.stats()["lessons"] == 0
    assert c.get("/health").json()["ok"]


if __name__ == "__main__":
    test_whole_day()
    print("all good")
