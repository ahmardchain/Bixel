#!/usr/bin/env python3
"""Run from your own computer with flyctl (v0.5.34+) signed in.

One template Sprite holds Bixel. Each child gets their own Sprite, forked
from the template's checkpoint, with their own data, memory, schedule and
snapshots. Nothing one child does can touch another child's Sprite.

  python deploy/family.py --org my-org template
  python deploy/family.py --org my-org add amina 8 --grade "Primary 3" --likes cats,football
  python deploy/family.py --org my-org add musa 11 --grade "JSS 1" --likes space,drawing
  python deploy/family.py --org my-org list
  python deploy/family.py --org my-org undo amina        # rewind to this week's start
  python deploy/family.py --org my-org exec amina nightly

Add --dry-run to print the commands without running them.
"""
from __future__ import annotations

import argparse
import base64
import re
import secrets
import shlex
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
DRY = False
ORG = ""
TEMPLATE = "bixel-template"
TZ = "Africa/Lagos"


def fly(*args: str, check: bool = True) -> str:
    args = list(args)
    cut = args.index("--") if "--" in args else len(args)
    cmd = ["fly", "sprites", *args[:cut], "-o", ORG, *args[cut:]]
    print("$", " ".join(shlex.quote(c) for c in cmd))
    if DRY:
        return ""
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.stdout.strip():
        print(r.stdout.strip())
    if r.returncode and check:
        print(r.stderr.strip(), file=sys.stderr)
        sys.exit(r.returncode)
    return r.stdout + r.stderr


def sprite_exec(sprite: str, shell: str) -> str:
    return fly("exec", "-s", sprite, "--", "bash", "-lc", shell)


def put_file(sprite: str, path: str, text: str) -> None:
    b64 = base64.b64encode(text.encode()).decode()
    sprite_exec(sprite, f"echo {b64} | base64 -d > {path} && chmod 600 {path}")


def sprite_name(kid: str) -> str:
    return "bixel-" + re.sub(r"[^a-z0-9-]", "", kid.lower())


def cmd_template(a) -> None:
    fly("create", TEMPLATE, check=False)
    repo = a.repo
    boot = (f"curl -fsSL {repo.replace('github.com', 'raw.githubusercontent.com')}/main/deploy/sprite-bootstrap.sh"
            f" | BIXEL_REPO={repo} bash")
    sprite_exec(TEMPLATE, boot)
    out = fly("checkpoint", "create", "-s", TEMPLATE, "--comment", "bixel template")
    print("\nTemplate ready. Use the checkpoint id printed above with: add --checkpoint <id>")
    m = re.findall(r"\b(v\d+)\b", out)
    if m:
        print("checkpoint id:", m[-1])


def cmd_add(a) -> None:
    name = sprite_name(a.kid)
    fly("fork", TEMPLATE, "--checkpoint", a.checkpoint, "--name", name)
    shared = (HERE / "family.env").read_text() if (HERE / "family.env").exists() else ""
    pin = a.pin or f"{secrets.randbelow(10**4):04d}"
    env = shared + "\n" + "\n".join([
        f"BIXEL_KID_ID={name}",
        f"BIXEL_PARENT_PIN={pin}",
        f"BIXEL_SECRET={secrets.token_hex(16)}",
        f"BIXEL_BOX_INBOX={a.box_inbox or ''}",
        f"BIXEL_BOX_OUT={a.box_out or ''}",
    ]) + "\n"
    put_file(name, "/home/sprite/bixel.env", env)
    likes = shlex.quote(a.likes or "")
    grade = shlex.quote(a.grade or "")
    sprite_exec(name, f"/home/sprite/bixel/deploy/run.sh init --name {shlex.quote(a.kid.title())}"
                      f" --age {a.age} --grade {grade} --likes {likes}")
    # The fork came up before its settings were written, so it still has the default PIN.
    sprite_exec(name, "sprite-env services restart web")
    fly("labels", "add", "bixel", name, check=False)
    run = "/home/sprite/bixel/deploy/run.sh"
    fly("automations", "create", name, "check-box", "--cron", "*/15 7-21 * * *", "--timezone", TZ,
        "--exec", "--after", "sleep_if_woken", "--timeout", "10m", "--", run, "poll-box")
    # "none" keeps the Sprite awake briefly so the nightly checkpoint can be saved after the job exits.
    fly("automations", "create", name, "nightly", "--cron", "0 20 * * *", "--timezone", TZ,
        "--exec", "--after", "none", "--timeout", "10m", "--", run, "nightly")
    fly("automations", "create", name, "friday-report", "--cron", "0 18 * * FRI", "--timezone", TZ,
        "--exec", "--after", "sleep_if_woken", "--timeout", "10m", "--", run, "report")
    if a.public:
        fly("config", "update", name, "--url-auth", "public")
    fly("url", name, check=False)
    print(f"\n{a.kid.title()}'s tutor is on {name}. Parent PIN: {pin}")


def cmd_list(a) -> None:
    fly("list")


def cmd_undo(a) -> None:
    name = sprite_name(a.kid)
    out = fly("checkpoint", "list", "-s", name)
    ck = a.checkpoint
    if not ck:
        lines = [l for l in out.splitlines() if "week-start" in l]
        if not lines:
            sys.exit("No week-start checkpoint found yet; pass --checkpoint <id> from the list above.")
        ck = lines[0].split()[0]  # newest first, so this is the latest week start
    fly("restore", "--yes", "-s", name, ck)
    print(f"{name} rewound to {ck}. This week's lessons and answers are gone; earlier weeks are kept.")


def cmd_exec(a) -> None:
    sprite_exec(sprite_name(a.kid), "/home/sprite/bixel/deploy/run.sh " + " ".join(map(shlex.quote, a.args)))


def main() -> None:
    global DRY, ORG
    p = argparse.ArgumentParser()
    p.add_argument("--org", required=True)
    p.add_argument("--dry-run", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("template")
    t.add_argument("--repo", default="https://github.com/ahmardchain/bixel")
    ad = sub.add_parser("add")
    ad.add_argument("kid")
    ad.add_argument("age", type=int)
    ad.add_argument("--checkpoint", required=True)
    ad.add_argument("--grade", default="")
    ad.add_argument("--likes", default="")
    ad.add_argument("--pin", default="")
    ad.add_argument("--box-inbox", default="")
    ad.add_argument("--box-out", default="")
    ad.add_argument("--public", action="store_true", help="open the Sprite URL to the web (the parent page keeps its PIN)")
    sub.add_parser("list")
    u = sub.add_parser("undo")
    u.add_argument("kid")
    u.add_argument("--checkpoint", default="")
    e = sub.add_parser("exec")
    e.add_argument("kid")
    e.add_argument("args", nargs="+")
    a = p.parse_args()
    DRY, ORG = a.dry_run, a.org
    {"template": cmd_template, "add": cmd_add, "list": cmd_list, "undo": cmd_undo, "exec": cmd_exec}[a.cmd](a)


if __name__ == "__main__":
    main()
