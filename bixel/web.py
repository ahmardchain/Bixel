"""The child's page and the parent's page, served from the child's Sprite."""
from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import date
from pathlib import Path

from fastapi.middleware.gzip import GZipMiddleware
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import boxsync, config, gateway, memory, pictures, store, tutor

log = logging.getLogger("bixel.web")
HERE = Path(__file__).parent
app = FastAPI(title="Bixel")
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
store.init()
templates.env.filters["day"] = lambda iso: f"{date.fromisoformat(iso):%a} {int(iso[-2:])} {date.fromisoformat(iso):%b}"
ASSETS = max(int(f.stat().st_mtime) for f in (HERE / "static").glob("*.*"))

COOKIE = "bixel_parent"


def _token() -> str:
    return hmac.new(config.SECRET.encode(), b"parent:" + config.PARENT_PIN.encode(),
                    hashlib.sha256).hexdigest()


def is_parent(req: Request) -> bool:
    return hmac.compare_digest(req.cookies.get(COOKIE, ""), _token())


def need_parent(req: Request) -> None:
    if not is_parent(req):
        raise HTTPException(status_code=303, headers={"Location": "/parent/login"})


def render(req: Request, name: str, **ctx) -> HTMLResponse:
    kid = config.Kid.load()
    ctx.update(kid=kid, services=gateway.status(), assets=ASSETS,
               picture=lambda les: pictures.picture(les, kid.interests))
    return templates.TemplateResponse(req, name, ctx)


# ------------------------------------------------------------------ child

@app.get("/", response_class=HTMLResponse)
def home(req: Request):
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
    return tutor.grade(int(data["qid"]), str(data.get("text", "")), "text")


@app.post("/api/answer-voice")
async def answer_voice(qid: int = Form(...), audio: UploadFile = File(...)):
    # The recording is read into memory, sent for transcription and dropped.
    # It is never written to disk, so no child's voice is kept anywhere.
    blob = await audio.read()
    text = gateway.transcribe(blob, audio.content_type or "audio/webm")
    del blob
    if not text:
        return {"transcript": "", "correct": False, "retry": True,
                "feedback": "I didn't catch that. Try again, or type it."}
    out = tutor.grade(qid, text, "voice")
    out["transcript"] = text
    return out


@app.get("/api/tts")
def tts(text: str):
    audio = gateway.speak(text)
    if not audio:
        return Response(status_code=204)
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "max-age=86400"})


@app.get("/health")
def health():
    return {"ok": True, "kid": config.Kid.load().name, "services": gateway.status(), **store.stats()}


# ----------------------------------------------------------------- parent

@app.get("/parent/login", response_class=HTMLResponse)
def login_page(req: Request, bad: int = 0):
    return render(req, "login.html", bad=bad)


@app.post("/parent/login")
def login(pin: str = Form(...)):
    if not hmac.compare_digest(pin.strip(), config.PARENT_PIN):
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
def parent(req: Request, msg: str = ""):
    need_parent(req)
    return render(req, "parent.html", stats=store.stats(), topics=store.topics(),
                  weak=store.weak_topics(5), lessons=store.lessons(12),
                  report=store.latest_report(), events=store.recent_events(12), msg=msg,
                  box_ready=boxsync.ready())


@app.post("/parent/page")
async def parent_page(req: Request, photo: UploadFile | None = File(None), typed: str = Form("")):
    need_parent(req)
    img = await photo.read() if photo and photo.filename else None
    if not img and not typed.strip():
        return RedirectResponse("/parent?msg=Add+a+photo+or+type+the+page", status_code=303)
    lid = tutor.lesson_from_page(img, photo.filename if img else "typed-page",
                                 (photo.content_type or "image/jpeg") if img else "image/jpeg",
                                 typed_text=typed.strip())
    boxsync.save_lesson_sheet(lid)
    return RedirectResponse(f"/parent?msg=Lesson+ready&new={lid}", status_code=303)


@app.post("/parent/plan")
def parent_plan(req: Request):
    need_parent(req)
    lid = tutor.plan_tomorrow(for_date=store.today())
    msg = "Review+added+for+today" if lid else "No+weak+topics+yet"
    return RedirectResponse(f"/parent?msg={msg}", status_code=303)


@app.post("/parent/report")
def parent_report(req: Request):
    need_parent(req)
    body = tutor.weekly_report()
    boxsync.save_report(body)
    return RedirectResponse("/parent?msg=Report+ready#report", status_code=303)


@app.post("/parent/poll-box")
def parent_poll(req: Request):
    need_parent(req)
    n = boxsync.poll()
    return RedirectResponse(f"/parent?msg={n}+new+page(s)+from+Box", status_code=303)


@app.post("/parent/profile")
def parent_profile(req: Request, name: str = Form(...), age: int = Form(...), grade: str = Form(""),
                   reading_level: str = Form(""), interests: str = Form("")):
    need_parent(req)
    kid = config.Kid.load()
    kid.name, kid.age, kid.grade = name.strip(), age, grade.strip()
    kid.reading_level = reading_level.strip() or kid.reading_level
    kid.interests = [i.strip() for i in interests.split(",") if i.strip()] or kid.interests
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
