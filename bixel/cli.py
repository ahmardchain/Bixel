"""Command line, used by the Sprite's automations and by hand.

  python -m bixel init --name Amina --age 8 --grade "Primary 3" --likes animals,football
  python -m bixel serve            # the web app (registered as the Sprite's http service)
  python -m bixel poll-box         # automation: every 15 minutes
  python -m bixel nightly          # automation: every evening (plan + checkpoint)
  python -m bixel report           # automation: Friday evening
"""
from __future__ import annotations

import argparse
import logging
import shutil
import subprocess
from datetime import date

from . import boxsync, config, store, tutor


def checkpoint(comment: str) -> str:
    """Snapshot this Sprite's disk from inside, so a parent can rewind it."""
    if not shutil.which("sprite-env"):
        store.log_event("checkpoint", f"(not on a Sprite) would save: {comment}")
        return "skipped"
    r = subprocess.run(["sprite-env", "checkpoints", "create", "--comment", comment],
                       capture_output=True, text=True, timeout=120)
    store.log_event("checkpoint", f"{comment}: {r.stdout.strip() or r.stderr.strip()}"[:300])
    return r.stdout.strip()


def nightly() -> None:
    lid = tutor.plan_tomorrow()
    print("review lesson:", lid)
    today = date.today()
    tag = f"week-start {today:%G-W%V}" if today.weekday() == 6 else f"nightly {today}"
    print("checkpoint:", checkpoint(f"bixel {tag}"))


def main(argv=None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    p = argparse.ArgumentParser(prog="bixel")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init")
    i.add_argument("--name", required=True)
    i.add_argument("--age", type=int, required=True)
    i.add_argument("--grade", default="")
    i.add_argument("--reading-level", default="")
    i.add_argument("--likes", default="")
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8080)
    s.add_argument("--host", default="0.0.0.0")
    sub.add_parser("poll-box")
    sub.add_parser("nightly")
    sub.add_parser("report")
    c = sub.add_parser("checkpoint")
    c.add_argument("comment")
    a = p.parse_args(argv)

    store.init()
    if a.cmd == "init":
        kid = config.Kid(name=a.name, age=a.age, grade=a.grade or config.Kid.grade)
        if a.reading_level:
            kid.reading_level = a.reading_level
        if a.likes:
            kid.interests = [x.strip() for x in a.likes.split(",") if x.strip()]
        kid.save()
        store.log_event("init", f"Tutor set up for {kid.name}, {kid.age}")
        print("ready for", kid.name)
    elif a.cmd == "serve":
        import uvicorn
        uvicorn.run("bixel.web:app", host=a.host, port=a.port, log_level="info")
    elif a.cmd == "poll-box":
        print(boxsync.poll(), "new page(s)")
    elif a.cmd == "nightly":
        nightly()
    elif a.cmd == "report":
        body = tutor.weekly_report()
        boxsync.save_report(body)
        print(body)
    elif a.cmd == "checkpoint":
        print(checkpoint(a.comment))


if __name__ == "__main__":
    main()
