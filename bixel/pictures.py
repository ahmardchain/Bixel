"""Colour-by-number pictures. Every lesson has one, and each answer colours part of it in."""
from __future__ import annotations

COLOURS = {"o": "#f08a24", "d": "#c4601a", "p": "#f59bb0", "w": "#e3ebf3", "k": "#1b2a49",
           "g": "#2f9e6d", "b": "#2f6fde", "c": "#9ad3f5", "r": "#e4472e", "y": "#ffc52e"}

ART = {
    "cat": """
..oo........oo..
..opo......opo..
..oppooooooppo..
.oooodoooodoooo.
.oooodoooodoooo.
.oooooooooooooo.
.oowkooooookwoo.
.ookkooooookkoo.
.ooooooppoooooo.
doowwwwddwwwwood
.oowwddwwddwwoo.
..oowwwwwwwwoo..
...oooooooooo...
....bbbyybbb....""",
    "football": """
.....bwwwwb.....
...wwbwwwwbww...
..wwwwwwwwwwww..
.wwwwwwbbwwwwww.
.bwwwwbbbbwwwwb.
bbwwwbbbbbbwwwbb
bbwwwbbbbbbwwwbb
bwwwwwbbbbwwwwwb
.wwwwwwwwwwwwww.
.wwwwwwwwwwwwww.
..wwbbwwwwbbww..
..wbbbwwwwbbbw..
...wbbwwwwbbw...
ggggggggggggggg.
.ggggggggggggggg""",
    "rocket": """
.......rr.......
......rrrr......
.....rrrrrr.....
.....wwwwww.....
.....wbbbbw.....
.....wbccbw.....
.....wbbbbw.....
.....wwwwww.....
....rwwwwwwr....
...rrwwwwwwrr...
..rrrwwwwwwrrr..
..rr.kkkkkk.rr..
......yyyy......
......oyyo......
.......oo.......""",
    "fish": """
.......bbb......
.....bbbbbbb....
b...yyyyyyyyyy..
bb.yyyywyyyyyyy.
bbbyyyywyyyykwyy
bbbyyyywyyyykkyy
bbbyyyywyyyyyyyy
bb.yyyywyyyyryy.
b...yyyyyyyyyy..
......bbbb......
.......bb.......""",
    "flower": """
.....pp..pp.....
....pppppppp....
....pppyyppp....
...pppyyyyppp...
...pppyyyyppp...
....pppyyppp....
....pppppppp....
......pggp......
.......gg..gg...
..gg...gg.ggg...
..gggg.ggggg....
...ggggggg......
.......gg.......
....rrrrrrrr....
.....rrrrrr.....
.....rrrrrr.....""",
}

LIKES = {"cat": ("cat", "animal", "pet"), "football": ("football", "soccer", "ball", "sport"),
         "rocket": ("space", "rocket", "star", "planet", "science"),
         "fish": ("fish", "sea", "swim", "water"), "flower": ("flower", "garden", "plant", "draw", "art")}


def pick(lesson_id: int, interests: list[str]) -> str:
    """Pictures the child likes come first, then the rest in turn."""
    likes = " ".join(interests).lower()
    order = sorted(ART, key=lambda n: not any(w in likes for w in LIKES[n]))
    return order[(lesson_id - 1) % len(order)]


def picture(lesson: dict | None, interests: list[str]) -> dict:
    """Squares of the lesson's picture, shared out evenly between its questions."""
    name = pick(lesson["id"] if lesson else 1, interests)
    rows = ART[name].strip().split("\n")
    squares = [(x, y, COLOURS[ch]) for y, row in enumerate(rows) for x, ch in enumerate(row) if ch != "."]
    qs = lesson["questions"] if lesson else []
    n = max(1, len(qs))
    cells = []
    for i, (x, y, colour) in enumerate(squares):
        part = i * n // len(squares)
        last = qs[part]["last_answer"] if qs else None
        state = "" if not last else "on" if last["correct"] else "on again"
        cells.append({"x": x, "y": y, "colour": colour, "part": part, "state": state})
    return {"name": name, "rows": len(rows), "cells": cells}


def half_done() -> dict:
    """The picture on the demo's first page, part coloured in."""
    pic = picture(None, ["cats"])
    for c in pic["cells"][:int(len(pic["cells"]) * 0.62)]:
        c["state"] = "on"
    return pic
