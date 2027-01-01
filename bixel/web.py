"""The child's page and the parent's page, served from the child's Sprite."""
from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import date
from pathlib import Path
from urllib.parse import quote

import httpx
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import boxsync, config, demo, gateway, memory, pictures, store, tutor

log = logging.getLogger("bixel.web")
HERE = Path(__file__).parent
app = FastAPI(title="Bixel", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
store.init()
templates.env.filters["day"] = lambda iso: f"{date.fromisoformat(iso):%a} {int(iso[-2:])} {date.fromisoformat(iso):%b}"
ASSETS = max(int(f.stat().st_mtime) for f in (HERE / "static").glob("*.*"))

COOKIE = "bixel_parent"
MAX_BODY = 12 * 1024 * 1024
OPEN_TO_GUESTS = ("/", "/demo", "/health", "/parent/login")
SAMPLES = {"plant": ("page-parts-of-a-plant.jpg", "Parts of a plant"),
           "sevens": ("page-7-times-table.jpg", "The 7 times table")}


def _token() -> str:
    return hmac.new(config.SECRET.encode(), b"parent:" + config.PARENT_PIN.encode(),
                    hashlib.sha256).hexdigest()


class Visitors:
    """In the open demo, gives each visitor their own copy before any page runs.
    Only someone who knows the PIN reaches the Sprite's own child."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        req = Request(scope)
        if req.method == "POST":
            size = req.headers.get("content-length", "")
            if not size.isdigit() or int(size) > MAX_BODY:
                return await PlainTextResponse("That file is too big.", 413)(scope, receive, send)
        config.ADDRESS.set(_address(req))
        config.COPY.set(None)
        if demo.on() and not is_parent(req):
            copy_id = req.cookies.get(demo.COOKIE)
            if demo.folder(copy_id):
                config.COPY.set(copy_id)
            elif req.url.path not in OPEN_TO_GUESTS and not req.url.path.startswith("/static/"):
                gone = (JSONResponse({"detail": "Start the demo first."}, 403) if req.url.path.startswith("/api/")
                        else RedirectResponse("/", status_code=303))
                return await gone(scope, receive, send)
        await self.app(scope, receive, send)


app.add_middleware(Visitors)


def _address(req: Request) -> str:
    """The visitor's address as Fly's proxy saw it. The proxy adds its entry last."""
    return (req.headers.get("fly-client-ip") or req.headers.get("x-forwarded-for", "").split(",")[-1].strip()
            or (req.client.host if req.client else ""))


def is_parent(req: Request) -> bool:
    return hmac.compare_digest(req.cookies.get(COOKIE, ""), _token())


def need_parent(req: Request) -> None:
    if not is_parent(req) and not config.COPY.get():
        raise HTTPException(status_code=303, headers={"Location": "/parent/login"})


def render(req: Request, name: str, **ctx) -> HTMLResponse:
    kid = config.Kid.load()
    ctx.update(kid=kid, services=gateway.status(), assets=ASSETS,
               picture=lambda les: pictures.picture(les, kid.interests),
               guide=demo.guide() if config.COPY.get() else None)
    return templates.TemplateResponse(req, name, ctx)


# ------------------------------------------------------------- open demo

@app.post("/demo")
def start_demo(req: Request, after: BackgroundTasks):
    if not demo.on():
        raise HTTPException(404)
    try:
        copy_id = demo.create()
    except demo.Over:
        return RedirectResponse("/?full=1", status_code=303)
    after.add_task(demo.remember_sample, copy_id)
    r = RedirectResponse("/", status_code=303, background=after)
    r.set_cookie(demo.COOKIE, copy_id, httponly=True, samesite="lax", max_age=demo.KEEP)
    r.delete_cookie(COOKIE)
    return r


@app.get("/sample/{name}.jpg")
def sample_image(name: str):
    if name not in SAMPLES:
        raise HTTPException(404)
    return FileResponse(HERE.parent / "demo" / SAMPLES[name][0], headers={"Cache-Control": "max-age=86400"})


# ------------------------------------------------------------------ child

@app.get("/", response_class=HTMLResponse)
def home(req: Request, full: int = 0):
    if demo.on() and not config.COPY.get() and not is_parent(req):
        return render(req, "welcome.html", pic=pictures.half_done(), full=demo.SAY["visit"] if full else "")
    return render(req, "kid.html", lesson=store.next_lesson(), stats=store.stats(),
                  finished=[l for l in store.lessons(60) if l["done"]])


@app.get("/lesson/{lid}", response_class=HTMLResponse)
def lesson_page(req: Request, lid: int):
    les = store.lesson(lid)
    if not les:
        raise HTTPException(404)
    return render(req, "kid.html", lesson=les, stats=store.stats(), finished=[])


@app.post("/api/answer")
async def answer(req: Request):
    data = await req.json()
    return await _grade(int(data["qid"]), str(data.get("text", ""))[:200], "text")


async def _grade(qid: int, text: str, via: str) -> dict:
    try:
        return await run_in_threadpool(tutor.grade, qid, text, via)
    except KeyError:
        raise HTTPException(404)


@app.post("/api/answer-voice")
async def answer_voice(qid: int = Form(...), audio: UploadFile = File(...)):
    # The recording is read into memory, sent for transcription and dropped.
    # It is never written to disk, so no child's voice is kept anywhere.
    blob = await audio.read()
    again = {"transcript": "", "correct": False, "retry": True}
    if len(blob) > 400_000:
        return {**again, "feedback": "That was a bit long. Try a shorter answer."}
    try:
        text = await run_in_threadpool(gateway.transcribe, blob, audio.content_type or "audio/webm")
    except demo.Over as e:
        return {**again, "feedback": str(e)}
    except httpx.HTTPError:
        text = ""
    del blob
    if not text:
        return {**again, "feedback": "I didn't catch that. Try again, or type it."}
    out = await _grade(qid, text[:200], "voice")
    out["transcript"] = text
    return out


@app.get("/api/tts")
def tts(text: str):
    try:
        audio = tutor.speech(text)
    except (demo.Over, httpx.HTTPError):
        audio = None  # the browser reads it instead
    if not audio:
        return Response(status_code=204)
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/health")
def health():
    return {"ok": True, "kid": config.Kid.load().name, "services": gateway.status(), **store.stats()}


# ----------------------------------------------------------------- parent

@app.get("/parent/login", response_class=HTMLResponse)
def login_page(req: Request, bad: int = 0):
    return render(req, "login.html", bad=bad)


@app.post("/parent/login")
def login(pin: str = Form(...)):
    if not hmac.compare_digest(pin.strip().encode(), config.PARENT_PIN.encode()):
        try:
            demo.count("pin")
        except demo.Over:
            raise HTTPException(429, "Too many wrong PINs. Try again tomorrow.")
        return RedirectResponse("/parent/login?bad=1", status_code=303)
    r = RedirectResponse("/parent", status_code=303)
    r.set_cookie(COOKIE, _token(), httponly=True, samesite="lax", max_age=60 * 60 * 24 * 30)
    return r


@app.get("/parent/logout")
def logout():
    r = RedirectResponse("/", status_code=303)
    r.delete_cookie(COOKIE)
    return r


@app.get("/parent", response_class=HTMLResponse)
def parent(req: Request, msg: str = "", ask: str = ""):
    need_parent(req)
    found = None
    if ask.strip():
        try:
            demo.spend("search")
            found = memory.recall(ask.strip()[:200], 4)
        except demo.Over as e:
            msg = str(e)
    return render(req, "parent.html", stats=store.stats(), topics=store.topics(),
                  weak=store.weak_topics(5), lessons=store.lessons(12),
                  report=store.latest_report(), events=store.recent_events(12), msg=msg,
                  box_ready=boxsync.ready(), ask=ask, found=found, samples=SAMPLES,
                  sprite_log=demo.sprite_log() if config.COPY.get() else [])


@app.post("/parent/page")
async def parent_page(req: Request, photo: UploadFile | None = File(None), typed: str = Form("")):
    need_parent(req)
    img = await photo.read() if photo and photo.filename else None
    if not img and not typed.strip():
        return RedirectResponse("/parent?msg=Add+a+photo+or+type+the+page", status_code=303)
    if img and not (photo.content_type or "image/").startswith("image/"):
        return _back("That file isn't a photo.")
    return await run_in_threadpool(_make_lesson, img, photo.filename if img else "typed-page",
                                   (photo.content_type or "image/jpeg") if img else "image/jpeg", typed.strip()[:600])


def _back(msg: str, anchor: str = "") -> RedirectResponse:
    return RedirectResponse(f"/parent?msg={quote(msg)}{anchor}", status_code=303)


def _tried(work, *args, **kw):
    """Run something that needs the model. Gives (result, None) or (None, what to tell the parent)."""
    try:
        return work(*args, **kw), None
    except demo.Over as e:
        return None, str(e)
    except (httpx.HTTPError, ValueError, KeyError, IndexError) as e:
        log.warning("%s failed: %s", work.__name__, e)
        return None, "The lesson writer didn't answer properly. Please try again in a minute."


def _make_lesson(img: bytes | None, name: str, kind: str, typed: str = "") -> RedirectResponse:
    lid, problem = _tried(tutor.lesson_from_page, img, name, kind, typed_text=typed)
    if problem:
        return _back(problem)
    boxsync.save_lesson_sheet(lid)
    return RedirectResponse(f"/parent?msg=Lesson+ready&new={lid}", status_code=303)


@app.post("/parent/sample")
def parent_sample(req: Request, page: str = Form(...)):
    need_parent(req)
    if page not in SAMPLES:
        raise HTTPException(404)
    return _make_lesson((HERE.parent / "demo" / SAMPLES[page][0]).read_bytes(), SAMPLES[page][0], "image/jpeg")


@app.get("/parent/sheet/{lid}", response_class=PlainTextResponse)
def parent_sheet(req: Request, lid: int):
    """The lesson sheet that is saved to the parent's Box."""
    need_parent(req)
    if not store.lesson(lid):
        raise HTTPException(404)
    return boxsync.lesson_sheet(lid)


@app.post("/parent/plan")
def parent_plan(req: Request):
    need_parent(req)
    lid, problem = _tried(tutor.plan_tomorrow, for_date=store.today())
    return _back(problem or ("Review added for today" if lid else "No weak topics yet"))


@app.post("/parent/report")
def parent_report(req: Request):
    need_parent(req)
    body = tutor.weekly_report()
    boxsync.save_report(body)
    return RedirectResponse("/parent?msg=Report+ready#report", status_code=303)


@app.post("/parent/poll-box")
def parent_poll(req: Request):
    need_parent(req)
    n, problem = _tried(boxsync.poll)
    return _back(problem or ("No new photos in Box" if not n else f"{n} new {'lesson' if n == 1 else 'lessons'} from Box"))


@app.post("/parent/profile")
def parent_profile(req: Request, name: str = Form(...), age: int = Form(...), grade: str = Form(""),
                   reading_level: str = Form(""), interests: str = Form("")):
    need_parent(req)
    kid = config.Kid.load()
    kid.name, kid.age, kid.grade = name.strip()[:40] or kid.name, age, grade.strip()[:40]
    kid.reading_level = reading_level.strip()[:80] or kid.reading_level
    kid.interests = [i.strip() for i in interests[:200].split(",") if i.strip()] or kid.interests
    kid.save()
    return RedirectResponse("/parent?msg=Saved", status_code=303)


@app.post("/parent/wipe")
def parent_wipe(req: Request, confirm: str = Form("")):
    need_parent(req)
    if confirm.strip().upper() != "DELETE":
        return RedirectResponse("/parent?msg=Type+DELETE+to+confirm", status_code=303)
    cleared = memory.forget_all()
    if not cleared:
        return RedirectResponse("/parent?msg=Could+not+clear+Pinecone,+so+nothing+else+was+deleted.+Try+again.",
                                status_code=303)
    store.wipe()
    store.log_event("wipe", "Parent deleted all learning data")
    return RedirectResponse("/parent?msg=Everything+deleted", status_code=303)


@app.get("/api/memory")
def api_memory(req: Request, q: str):
    need_parent(req)
    return JSONResponse(memory.recall(q, 8))
