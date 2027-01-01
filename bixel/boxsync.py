"""Box: the parent drops workbook photos into the child's Box inbox folder,
and Bixel puts each lesson sheet and Friday report back into Box.

Folder ids come from BIXEL_BOX_INBOX and BIXEL_BOX_OUT. All calls go
through the Box connector, so the Box token never sits on the Sprite.
"""
from __future__ import annotations

import logging
import mimetypes

from . import config, gateway, store, tutor

log = logging.getLogger("bixel.box")
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic")


def inbox() -> str | None:
    """The demo reads a separate folder that only ever holds invented pages."""
    return config.env("BIXEL_DEMO_BOX_INBOX" if config.COPY.get() else "BIXEL_BOX_INBOX")


def outbox() -> str | None:
    """Visitors to the demo never write into the parent's Box."""
    return None if config.COPY.get() else config.env("BIXEL_BOX_OUT")


def ready() -> bool:
    return gateway.BOX.mode != "mock" and bool(inbox())


def poll(limit: int = 5) -> int:
    """Turn every new photo in the inbox into a lesson. Returns how many."""
    if not ready():
        return 0
    made = 0
    for item in gateway.box_list(inbox()):
        if item.get("type") != "file" or not item["name"].lower().endswith(IMAGE_EXT):
            continue
        if store.seen_box_file(item["id"]):
            continue
        img = gateway.box_download(item["id"])
        mime = mimetypes.guess_type(item["name"])[0] or "image/jpeg"
        lid = tutor.lesson_from_page(img, item["name"], mime, source="box", box_file_id=item["id"])
        save_lesson_sheet(lid)
        made += 1
        if made >= limit:
            break
    if made:
        store.log_event("box", f"{made} new page(s) from Box")
    return made


def lesson_sheet(lid: int) -> str:
    les = store.lesson(lid)
    b = les["body"]
    lines = [f"# {les['title']}", "", b.get("explain", ""), ""]
    if b.get("example"):
        lines += [f"**Example:** {b['example']}", ""]
    lines.append("## Questions")
    lines += [f"{i+1}. {q['q']}" for i, q in enumerate(les["questions"])]
    lines += ["", "## Answers (for the grown-up)"]
    lines += [f"{i+1}. {q['answer']}" for i, q in enumerate(les["questions"])]
    if b.get("fun_fact"):
        lines += ["", f"_Fun fact: {b['fun_fact']}_"]
    return "\n".join(lines)


def save_lesson_sheet(lid: int) -> None:
    out = outbox()
    if not out:
        return
    kid = config.Kid.load().name
    gateway.box_upload(out, f"{kid}-lesson-{lid}-{store.today()}.md", lesson_sheet(lid).encode())


def save_report(body: str) -> None:
    out = outbox()
    if out:
        kid = config.Kid.load().name
        gateway.box_upload(out, f"{kid}-week-{store.today()}.md", body.encode())
