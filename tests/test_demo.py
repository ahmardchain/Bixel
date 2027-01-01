"""The open demo: separate copies, no way round the limits, and the whole visit."""
import os, re, tempfile
os.environ.update(BIXEL_HOME=tempfile.mkdtemp(), BIXEL_DEMO="1", BIXEL_PARENT_PIN="4321")
for k in list(os.environ):
    if re.match(r"BIXEL_.*_(URL|KEY)$", k):
        del os.environ[k]

from fastapi.testclient import TestClient
from bixel import config, demo, gateway, store, tutor, web


def visitor(addr="1.1.1.1"):
    return TestClient(web.app, headers={"fly-client-ip": addr})


def test_guest_sees_only_the_welcome_page():
    config.Kid(name="Zainab-real").save()
    tutor.lesson_from_page(None, "x", typed_text="the 9 times table secret")
    c = visitor()
    assert "Try it as Amina" in c.get("/").text
    for path in ("/parent", "/lesson/1", "/parent/sheet/1", "/sample/plant.jpg"):
        r = c.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/", path
    assert c.get("/api/tts?text=hello").status_code == 403
    assert c.post("/api/answer", json={"qid": 1, "text": "9"}).status_code == 403
    assert c.post("/parent/wipe", data={"confirm": "DELETE"}, follow_redirects=False).headers["location"] == "/"
    assert store.stats()["lessons"] == 1
    c.cookies.set(demo.COOKIE, "../../../../etc/passwd")
    assert c.get("/parent", follow_redirects=False).status_code == 303
    assert c.get("/docs").status_code in (303, 404) or "Swagger" not in c.get("/docs").text


def test_whole_visit_and_separate_copies():
    a, b = visitor(), visitor("2.2.2.2")
    page = a.post("/demo").text
    assert "One cat, two cats" in page and "Try this, 1 of 4" in page and "Zainab" not in page
    b.post("/demo")
    for q, t in zip(re.findall(r'data-qid="(\d+)"', page), ["dogs", "boxes", "brushes", "41", "56"]):
        out = a.post("/api/answer", json={"qid": int(q), "text": t}).json()
    assert out["lesson_done"]
    p = a.get("/parent").text
    assert "Try this, 2 of 4" in p and "Zainab" not in p and "Log out" not in p
    assert "Lesson ready" in a.post("/parent/page", data={"typed": "Plants need water and light to grow."}).text
    assert "Try this, 3 of 4" in a.get("/parent").text
    assert "Review added" in a.post("/parent/plan").text
    assert "Report ready" in a.post("/parent/report").text
    assert "multiplication-7s" in a.get("/parent?ask=multiplication+mistake").text
    assert "## Questions" in a.get("/parent/sheet/3").text
    with config.using(b.cookies[demo.COOKIE]):
        assert store.stats()["answers"] == 10      # b is untouched
    a.post("/parent/wipe", data={"confirm": "DELETE"})
    assert store.stats()["lessons"] == 1           # the real child is untouched
    assert "Try it as Amina" not in a.get("/").text


def test_limits():
    copy_id = visitor("3.3.3.3").post("/demo", follow_redirects=False).cookies[demo.COOKIE]
    calls = []
    real = gateway.Service.request
    gateway.Service.request = lambda self, *a, **k: calls.append(self.name) or real(self, *a, **k)
    os.environ["BIXEL_GEMINI_KEY"] = os.environ["BIXEL_DEEPGRAM_KEY"] = "x"
    import httpx
    real_http = httpx.Client.request
    httpx.Client.request = lambda self, *a, **k: httpx.Response(
        200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}, request=httpx.Request("POST", "http://x"))
    try:
        with config.using(copy_id):
            token = config.ADDRESS.set("3.3.3.3")
            for _ in range(demo.LIMITS["lesson"][0]):
                gateway.ask_model("s", "t")
            try:
                gateway.ask_model("s", "t"); assert False, "limit missed"
            except demo.Over:
                pass
            assert calls.count("GEMINI") == demo.LIMITS["lesson"][0]
            assert tutor.speech("read me anything I like") is None and "DEEPGRAM" not in calls
            assert tutor.speech("What is 7 x 6?") and tutor.speech("What is 7 x 6?")
            assert calls.count("DEEPGRAM") == 1    # the second time comes from disk
            config.ADDRESS.reset(token)
        # a fresh copy doesn't get round the limit on everyone
        demo.LIMITS["lesson"] = (6, 999, 6, 400)
        with config.using("A" * 22):
            try:
                demo.spend("lesson"); assert False, "daily limit missed"
            except demo.Over:
                pass
    finally:
        gateway.Service.request = real
        httpx.Client.request = real_http
        del os.environ["BIXEL_GEMINI_KEY"], os.environ["BIXEL_DEEPGRAM_KEY"]


def test_long_recordings_count_for_their_length():
    import httpx
    c = visitor("7.7.7.7")
    copy_id = c.post("/demo", follow_redirects=False).cookies[demo.COOKIE]
    os.environ["BIXEL_DEEPGRAM_KEY"] = "x"
    real = gateway.Service.request
    gateway.Service.request = lambda self, *a, **k: httpx.Response(200, json={
        "metadata": {"duration": 300}, "results": {"channels": [{"alternatives": [{"transcript": "42"}]}]}})
    try:
        with config.using(copy_id):
            assert gateway.transcribe(b"x") == "42"      # five minutes uses the whole allowance
            try:
                gateway.transcribe(b"x"); assert False, "long audio got through"
            except demo.Over:
                pass
    finally:
        gateway.Service.request = real
        del os.environ["BIXEL_DEEPGRAM_KEY"]


def test_pin_guessing_stops_and_owner_still_gets_in():
    c = visitor("4.4.4.4")
    codes = [c.post("/parent/login", data={"pin": "0000"}, follow_redirects=False).status_code for _ in range(22)]
    assert codes[:20] == [303] * 20 and codes[20:] == [429, 429]
    o = visitor("5.5.5.5")
    assert "Zainab-real" in o.post("/parent/login", data={"pin": "4321"}).text
    assert o.post("/parent/page", headers={"content-length": str(13 * 1024 * 1024)}, content=b"x").status_code == 413


def test_old_copies_are_deleted():
    copy_id = visitor("6.6.6.6").post("/demo", follow_redirects=False).cookies[demo.COOKIE]
    f = demo.folder(copy_id) / "bixel.db"
    os.utime(f, (1, 1))
    demo.clear_old()
    assert demo.folder(copy_id) is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
    print("all good")
