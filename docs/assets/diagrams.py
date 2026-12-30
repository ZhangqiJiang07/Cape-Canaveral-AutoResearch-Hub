"""Writes the drawings of the README's "How it works" next to this file.

    python3 docs/assets/diagrams.py

who-does-what.svg is the map: the mainline on the left, the rovers on the right, the lab between them, and how they
deal with each other, in plain words. mission-launch, mission-explore and mission-return.svg are the same map at one stage of a mission: what
takes part is numbered in order, with the files it reads and writes; the other things are faded, the other ways left out. To change the map, change `world`; the stages follow.
rover-wakes.svg is a timeline: when a rover sleeps and what wakes it.
Names are drawn as strokes (GLYPHS), so they look the same on every computer. Standard library only.
"""
from html import escape
from pathlib import Path

W = 1280
INK, GREY = "#111827", "#4b5563"
BLUE, TEAL, ORANGE = ("#1d4ed8", "#eff6ff"), ("#0f766e", "#effcf9"), ("#c2410c", "#fff7ed")      # line, ground
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono',monospace"
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"

# letter: (width, path), 10 units high
O = "M0 3A3 3 0 0 1 6 3V7A3 3 0 0 1 0 7Z"
P = "M0 10V0H3A3 3 0 0 1 3 6H0"
GLYPHS = {
    "A": (6, "M0 10L3 0L6 10M1 7H5"), "B": (6, "M0 5H3.5A2.5 2.5 0 0 1 3.5 10H0V0H3A2.5 2.5 0 0 1 3 5"),
    "C": (6, "M6 3A3 3 0 0 0 0 3V7A3 3 0 0 0 6 7"), "D": (6, "M0 0V10H2.5A3.5 3.5 0 0 0 6 6.5V3.5A3.5 3.5 0 0 0 2.5 0Z"),
    "E": (5, "M5 0H0V10H5M0 5H4.2"), "F": (5, "M5 0H0V10M0 5H4.2"), "G": (6, "M6 3A3 3 0 0 0 0 3V7A3 3 0 0 0 6 7V5.5H3.5"),
    "H": (6, "M0 0V10M6 0V10M0 5H6"), "I": (0, "M0 0V10"), "J": (5, "M5 0V7.5A2.5 2.5 0 0 1 0 7.5"),
    "K": (6, "M0 0V10M6 0L0 6M2.2 3.8L6 10"), "L": (5, "M0 0V10H5"), "M": (7, "M0 10V0L3.5 6L7 0V10"),
    "N": (6, "M0 10V0L6 10V0"), "O": (6, O), "P": (6, P), "Q": (6, O + "M3.6 7.4L6 10.4"), "R": (6, P + "M3 6L6 10"),
    "S": (6, "M5.7 2.3C5.4 .8 4.4 0 3 0C1.3 0 .3 1.1 .3 2.5C.3 5.4 5.8 4.5 5.8 7.4C5.8 9 4.6 10 3 10C1.4 10 .3 9.1 0 7.6"),
    "T": (6, "M0 0H6M3 0V10"), "U": (6, "M0 0V7A3 3 0 0 0 6 7V0"), "V": (6, "M0 0L3 10L6 0"),
    "W": (8, "M0 0L2 10L4 2L6 10L8 0"), "X": (6, "M0 0L6 10M6 0L0 10"), "Y": (6, "M0 0L3 5V10M6 0L3 5"),
    "1": (3, "M0 2L3 0V10"), "2": (6, "M0 2.6A3 2.7 0 0 1 6 2.8C6 5 1.5 7 0 10H6"),
    "3": (6, "M.2 2A2.9 2.5 0 1 1 3 4.8A3 2.6 0 1 1 0 7.8"),
    "Z": (6, "M0 0H6L0 10H6"), ".": (0, "M0 9.8V10"), ",": (1, "M1 9.4L0 11.6"), "+": (5, "M0 5H5M2.5 2.5V7.5"),
    "/": (5, "M0 10L5 0"), ":": (0, "M0 3.4V3.6M0 8.4V8.6"), " ": (2.6, ""),
}
GAP = 2.3


def width(s, size):
    return (sum(GLYPHS[c][0] + GAP for c in s) - GAP) * size / 10


def caps(x, y, s, size=15, anchor="middle", weight=1.7):
    """`s` in drawn capitals; y is the baseline, size the height of a letter."""
    x -= {"start": 0, "middle": .5, "end": 1}[anchor] * width(s, size)
    k, d = size / 10, []
    for c in s:
        w, path = GLYPHS[c]
        if path:
            d.append(f'<path transform="translate({x:.1f} {y - size:.1f}) scale({k:g})" stroke-width="{weight / k:.2f}" d="{path}"/>')
        x += (w + GAP) * k
    return "".join(d)


def words(x, y, s, size=15, color=GREY, anchor="middle", font=SANS, weight=400):
    return (f'<text x="{x}" y="{y}" font-family="{font}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" '
            f'fill="{color}" stroke="none">{escape(str(s), quote=False)}</text>')


def cmd(x, y, s, anchor="start"):
    return words(x, y, s, 15, INK, anchor, MONO, 600)


def lane(y, h, x, color, name, *about):
    """A party: its ground, its name on a filled plate, and what it is."""
    line, ground = color
    w = width(name, 17) + 30
    return (f'<rect x="{x}" y="{y}" width="{W - 30 - x}" height="{h}" rx="12" fill="{ground}" stroke="{line}" stroke-width="2"/>'
            f'<rect x="{x + 18}" y="{y + 20}" width="{w:.0f}" height="36" rx="6" fill="{line}" stroke="none"/>'
            f'<g stroke="#fff">{caps(x + 33, y + 46.5, name, 17, "start", 2.8)}</g>'
            + "".join(words(x + 20, y + 80 + 20 * i, s, 14, anchor="start") for i, s in enumerate(about)))


def part(x, y, w, h, color, name, *about):
    """A thing with a name of its own: the name large and heavy, what it does small below it."""
    top = y + h / 2 - 10 * len(about)
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="#fff" stroke="{color[0]}" stroke-width="2.4"/>'
            + caps(x + w / 2, top + 9, name, 16, weight=2.7)
            + "".join(words(x + w / 2, top + 32 + 19 * i, s, 14) for i, s in enumerate(about)))


def arrow(*pts, dash=False):
    d = "M" + "L".join(f"{x} {y}" for x, y in pts)
    return f'<path d="{d}" stroke-width="2.2" marker-end="url(#tip)"' + (' stroke-dasharray="7 5"' if dash else "") + "/>"


def line(*pts, color=INK, w=2.2, dash=False):
    d = "M" + "L".join(f"{x} {y}" for x, y in pts)
    return f'<path d="{d}" stroke="{color}" stroke-width="{w}"' + (' stroke-dasharray="7 5"' if dash else "") + "/>"


def notes(x, y, *ls, size=14, anchor="start", color=GREY):
    return "".join(words(x, y + 20 * i, s, size, color, anchor) for i, s in enumerate(ls))


def save(name, h, title, label, *out):
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" role="img" aria-label="{label}">',
           '<defs><marker id="tip" viewBox="0 0 12 12" refX="10.5" refY="6" markerWidth="6.5" markerHeight="6.5" orient="auto">'
           f'<path d="M1 1L11 6L1 11Z" fill="{INK}"/></marker>'
           '<marker id="big" viewBox="0 0 12 12" refX="9" refY="6" markerWidth="4.6" markerHeight="4.6" orient="auto">'
           f'<path d="M1 1L11 6L1 11Z" fill="{INK}"/></marker>'
           '<marker id="loop" viewBox="0 0 12 12" refX="8" refY="6" markerWidth="4" markerHeight="4" orient="auto">'
           f'<path d="M1 1L11 6L1 11Z" fill="{ORANGE[0]}"/></marker></defs>',
           f'<rect width="{W}" height="{h}" rx="10" fill="#fff"/>',
           f'<g fill="none" stroke="{INK}" stroke-linecap="round" stroke-linejoin="round">',
           caps(30, 48, title, 20, "start", 2.6), *out, '</g>', '</svg>']
    f = Path(__file__).resolve().parent / name
    f.write_text("\n".join(svg) + "\n")
    print(f"wrote {f.name}")


# ---------------------------------------------------------------- the map
TOP, BOTTOM = 84, 664
A0, A1 = 46, 284                                               # the mainline's boxes: left and right edge
B0, B1 = 460, 820                                              # the lab's parts
C0, C1 = 996, 1218                                             # the rover's box
R1, R2, R3, R4 = 150, 262, 374, 486                            # the rows; the first three are ROW high
ROW, KBH = 78, 124
MB, BB = (472, 112), (696, 112)                                # inside the knowledge base: main, the branches (x, width)
LX, RX = 370, 910                                              # where the labels of the arrows stand


def region(x, w, color, name):
    line, ground = color
    return (f'<rect x="{x}" y="{TOP}" width="{w}" height="{BOTTOM - TOP}" rx="12" fill="{ground}" stroke="{line}" stroke-width="2"/>'
            f'<rect x="{x + 18}" y="{TOP + 16}" width="{width(name, 17) + 30:.0f}" height="36" rx="6" fill="{line}" stroke="none"/>'
            f'<g stroke="#fff">{caps(x + 33, TOP + 42.5, name, 17, "start", 2.8)}</g>')


def shelf(x, w, color, name, about):
    return (f'<rect x="{x}" y="{R4 + 40}" width="{w}" height="72" rx="5" fill="{color[1]}" stroke="{color[0]}" stroke-width="1.8"/>'
            + caps(x + w / 2, R4 + 74, name, 13, weight=2.2) + words(x + w / 2, R4 + 97, about, 14))


def wire(pts, label="", at=None, is_cmd=False, dash=False):
    t = "" if not label else (cmd if is_cmd else lambda x, y, s, a: words(x, y, s, 15, INK, a))(at[0], at[1], label, "middle")
    return arrow(*pts, dash=dash) + t


def across(side, y, label, inward, is_cmd=False, dash=False):
    """An arrow between a party (side: left or right) and the lab, with its label above it."""
    a, b, x = (A1 + 2, B0 - 2, LX) if side == "left" else (C0 - 2, B1 + 2, RX)
    return wire(((a, y), (b, y)) if inward else ((b, y), (a, y)), label, (x, y - 9), is_cmd, dash)


# what is on the map: things first, then the ways between them, each with the point its number stands on in a stage
world = {
    "mainline": region(30, 270, BLUE, "MAINLINE"),
    "lab": region(440, 400, TEAL, "LAB") + cmd(536, TOP + 40, "cape"),
    "rovers": region(980, 270, ORANGE, "ROVERS"),
    "you": part(A0, R1, A1 - A0, ROW, BLUE, "YOU", "ask the questions, decide"),
    "assistant": part(A0, R2, A1 - A0, 384, BLUE, "YOUR ASSISTANT", "Claude Code, Codex, ...", "", "does research with you"),
    "agent": "".join(f'<rect x="{C0 + d}" y="{R1 + d}" width="{C1 - C0}" height="480" rx="6" fill="#fff" stroke="{ORANGE[0]}" stroke-width="1.6"/>' for d in (14, 7))
             + part(C0, R1, C1 - C0, 480, ORANGE, "AN AGENT", "does research alone,", "on one mission", "", "several can fly at once"),
    "control": part(B0, R1, B1 - B0, ROW, TEAL, "ROVER CONTROL", "sends them out, brings them home"),
    "pool": part(B0, R2, B1 - B0, ROW, TEAL, "JOB POOL", "one queue, for you and the rovers"),
    "clusters": part(B0, R3, B1 - B0, ROW, TEAL, "CLUSTERS", "your GPUs, here or remote"),
    "kb": f'<rect x="{B0}" y="{R4}" width="{B1 - B0}" height="{KBH}" rx="6" fill="#fff" stroke="{TEAL[0]}" stroke-width="2.4"/>'
          + caps((B0 + B1) / 2, R4 + 28, "KNOWLEDGE BASE", 16, weight=2.7),
    "main": shelf(*MB, BLUE, "MAIN", "accepted"),
    "branches": shelf(*BB, ORANGE, "BRANCHES", "claims"),
}
ways = {
    "ask": (wire(((160, R1 + ROW + 2), (160, R2 - 3))), (139, R1 + ROW + 17)),
    "answer": (wire(((200, R2 - 2), (200, R1 + ROW + 3))), (200, R2)),
    "launch": (across("left", R1 + 26, "cape launch", True, True), (A1, R1 + 26)),
    "notify": (across("left", R1 + 62, "notify", False, dash=True), (B0, R1 + 62)),
    "start": (across("right", R1 + 26, "start, wake", False, dash=True), (B1, R1 + 26)),        # a stage names one of them
    "land": (across("right", R1 + 62, "cape land", True, True), (C0, R1 + 62)),
    "submit": (across("right", R2 + 42, "cape submit", True, True), (C0, R2 + 42)),
    "run": (wire((((B0 + B1) / 2, R2 + ROW + 2), ((B0 + B1) / 2, R3 - 3))), ((B0 + B1) / 2 - 24, R2 + ROW + 17)),
    "collect": (across("right", R3 + 42, "cape collect", False, True), (B1, R3 + 42)),
    "my read": (across("left", R4 + 88, "read", False), (B0, R4 + 88)),
    "write": (across("right", R4 + 50, "write", True), (C0, R4 + 50)),
    "read": (across("right", R4 + 88, "read", False), (B1, R4 + 88)),
    "catch": (wire(((BB[0] - 1, R4 + 90), (MB[0] + MB[1] + 2, R4 + 90)), "cape catch", ((B0 + B1) / 2, R4 + 80), True), (BB[0], R4 + 90)),
    "inspect": (wire(((752, R4 + KBH - 11), (752, R4 + KBH + 24), (A1 + 2, R4 + KBH + 24)), "cape inspect", (LX, R4 + KBH + 15), True), (752, R4 + KBH - 12)),
}
REGIONS = ("mainline", "lab", "rovers")


def turn(*pts, w=4):
    """A piece of the rover's loop."""
    return line(*pts, color=ORANGE[0], w=w).replace("/>", ' marker-end="url(#loop)"/>')


CX = (C0 + C1) / 2
MID1, MID4, BEND = R1 + ROW / 2, R4 + 76, C0 + 52              # the big loop's two rows; where the small loop turns in the rover


def big(*pts, label="", at=None):
    """The overview's big loop: heavy, one way, named after what travels along it."""
    return (line(*pts, w=3.6).replace("/>", ' marker-end="url(#big)"/>')
            + (words(*at, label, 17, INK, weight=700) if label else ""))


def small(*pts, label="", at=None):
    """The overview's small loop: the rover's own, in its colour."""
    return turn(*pts, w=3.2) + (words(*at, label, 15, ORANGE[0], weight=700) if label else "")


# The overview tells one story, not every way there is: a big loop through the whole map, and the rover's small one in it.
# That the mainline's own experiments go the same way is said in the README.
overview_agent = (
    "".join(f'<rect x="{C0 + d}" y="{R1 + d}" width="{C1 - C0}" height="480" rx="6" fill="#fff" stroke="{ORANGE[0]}" stroke-width="{1.6 if d else 2.4}"/>' for d in (14, 7, 0))
    + caps(CX, R1 + 36, "AN AGENT", 16, weight=2.7) + words(CX, R1 + 60, "does research alone,", 14) + words(CX, R1 + 79, "on one mission", 14)
    + notes(CX, R4 + 72, "several can fly", "at once", anchor="middle"))
overview = [
    big((A1 + 2, MID1), (B0 - 4, MID1), label="a mission", at=(LX, MID1 - 12)),
    big((B1 + 2, MID1), (C0 - 4, MID1), label="a mission", at=(RX, MID1 - 12)),
    big((C0 - 2, MID4), (sum(BB) + 4, MID4), label="a report", at=(RX, MID4 - 12)),
    big((BB[0] - 1, MID4), (sum(MB) + 4, MID4), label="your review", at=((B0 + B1) / 2, MID4 - 12)),
    big((MB[0] - 1, MID4), (A1 + 4, MID4), label="knowledge", at=(LX, MID4 - 12)),
    big((100, R2 - 2), (100, R1 + ROW + 4)), words(120, R1 + ROW + 22, "the next question", 15, INK, "start", weight=700),
    small((BEND, R2 + 92), (BEND, R2 + 42), (B1 + 6, R2 + 42), label="experiments", at=(RX, R2 + 32)),
    small(((B0 + B1) / 2, R2 + ROW + 2), ((B0 + B1) / 2, R3 - 5)),
    small((B1 + 2, R3 + 42), (BEND, R3 + 42), (BEND, R2 + 92), label="results", at=(RX, R3 + 32)),
    notes(BEND + 20, (R2 + R3) / 2 + 27, "try,", "learn,", "repeat", size=16, color=ORANGE[0]).replace('font-weight="400"', 'font-weight="700"'),
]

# the rover opened up, for the stage in which it works: its steps stand beside the part of the lab they use
P0, P1, BACK = C0 + 14, C0 + 160, C0 + 184                     # the steps' edges, and the way back up


def inside(y, h, name, about="", dash=False):
    c, mid = (P0 + P1) / 2, y + h / 2
    return (f'<rect x="{P0}" y="{y}" width="{P1 - P0}" height="{h}" rx="{min(h / 2, 22)}" fill="{"#fff" if dash else ORANGE[1]}" stroke="{ORANGE[0]}" '
            f'stroke-width="1.8"' + (' stroke-dasharray="5 4"' if dash else "") + "/>"
            + words(c, mid + (5 if not about else -2), name, 15, GREY if dash else INK, weight=400 if dash else 700)
            + (words(c, mid + 16, about, 12.6, TEAL[0], font=MONO, weight=600) if about.endswith(".md")
               else words(c, mid + 16, about, 13) if about else ""))


PC = (P0 + P1) / 2
working = (
    "".join(f'<rect x="{C0 + d}" y="{R1 + d}" width="{C1 - C0}" height="480" rx="6" fill="#fff" stroke="{ORANGE[0]}" stroke-width="{1.6 if d else 2.4}"/>' for d in (14, 7, 0))
    + caps(CX, R1 + 36, "AN AGENT", 16, weight=2.7) + words(CX, R1 + 60, "goes round this loop", 14) + words(CX, R1 + 79, "until its mission is done", 14)
    + inside(R2 + 18, 48, "Plan + code", "plan.md") + inside(R2 + 86, 28, "asleep", dash=True)
    + inside(R3 + 22, 48, "Analyse", "what came out") + inside(R4 + 34, 70, "Conclude", "conclusion.md")
    + turn((PC, R2 + 67), (PC, R2 + 83)) + turn((PC, R2 + 115), (PC, R3 + 19)) + turn((PC, R3 + 71), (PC, R4 + 31))
    + turn((P1 + 1, R4 + 69), (BACK, R4 + 69), (BACK, R2 + 42), (P1 + 4, R2 + 42))
    + f'<g transform="translate({BACK + 22} {(R2 + R4 + 111) / 2}) rotate(-90)">{words(0, 0, "next experiment", 15, ORANGE[0], weight=700)}</g>')
WX = C0 - 27                                                   # where the wake goes down, behind the submit
ways["wake"] = (wire(((B1 + 2, R1 + 42), (WX, R1 + 42), (WX, R2 + 100), (P0 - 2, R2 + 100)), "wake", (RX, R1 + 33), dash=True)
                + line((WX - 9, R2 + 42), (WX + 9, R2 + 42), color="#fff", w=9), (B1, R1 + 42))


def draw(on, call="start, wake", agent=None):
    """The map at one stage: the things not in `on` are faded, so that the map stays the same; the ways not in it are
    left out."""
    return ([v if k in on else f'<g opacity="{.4 if k in REGIONS else .2}">{v}</g>' for k, v in {**world, "agent": agent or world["agent"]}.items()]
            + [ways[k][0].replace("start, wake", call) for k in sorted(on & ways.keys(), key=lambda k: k != "wake")])


def files(x, y, *names):
    """Files that travel along an arrow: a small page and the name, one below the other."""
    out = []
    for i, n in enumerate(names):
        yy, w = y + 19 * i, len(n) * 7.6 + 17
        out.append(f'<path transform="translate({x - w / 2:.1f} {yy - 11})" d="M0 0H7L11 4V13H0Z M7 0V4H11" fill="#fff" stroke="{TEAL[0]}" stroke-width="1.4"/>'
                   + words(x - w / 2 + 17, yy, n, 12.6, TEAL[0], "start", MONO, 600))
    return "".join(out)


def number(x, y, n):
    return f'<circle cx="{x}" cy="{y}" r="13" fill="{INK}" stroke="#fff" stroke-width="2"/>' + words(x, y + 5, n, 15, "#fff", weight=700)


def stage(name, title, label, things, steps, also=(), call="start, wake", agent=None, loop="", docs=()):
    """`steps`: (way, what happens, two or three lines about it), in order. `agent`: the rover drawn in another way. `loop`:
    the steps repeat, and what is said about that. A line of a step that starts with "file:" is a path. `docs`: files on the
    map, (x, y, names)."""
    on = {*things.split(), *(w for w, *_ in steps), *also}
    out, w = draw(on, call, agent), (W - 60) / len(steps)
    for i, (way, head, *about) in enumerate(steps, 1):
        x = 30 + (i - 1) * w
        out += [number(*ways[way][1], i), number(x + 14, 700, i), words(x + 36, 706, head, 16, INK, "start", weight=700),
                *[words(x + 36, 728 + 20 * k, t[5:], 12.6, TEAL[0], "start", MONO, 600) if t.startswith("file:")
                  else words(x + 36, 728 + 20 * k, t, 14, anchor="start") for k, t in enumerate(about)]]
    out += [files(*d) for d in docs]
    if loop:
        a, b, y = 44, 30 + (len(steps) - 1) * w + 14, 828
        out += [turn((b, 720), (b, y), (a, y), (a, 720)),
                f'<rect x="{W / 2 - 235}" y="{y - 14}" width="470" height="28" fill="#fff" stroke="none"/>', words(W / 2, y + 5, loop, 16, ORANGE[0], weight=700)]
    save(name, 856 if loop else 816, title, label, *out)


save("who-does-what.svg", 690, "YOU ON THE LEFT, ROVERS ON THE RIGHT, ONE LAB BETWEEN.",
     "A map with two loops. The big one: a mission goes from you through rover control to a rover; its report comes back to the "
     "knowledge base as a claim; your review moves it to main; that knowledge leads to your next question. The small one, inside "
     "it: the rover sends experiments to the Job Pool, they run on the clusters, the results come back; try, learn, repeat.",
     *{**world, "agent": overview_agent}.values(), *overview)

stage("mission-launch.svg", "1. LAUNCH: YOU AGREE ON A MISSION, THE PROTOCOL.",
      "The map at launch. You say what you want to know; your assistant reads INDEX.md and LESSONS.md and writes protocol.md with "
      "you; you launch it; rover control checks it and starts the rover with protocol.md and PROCEDURE.md.",
      "mainline lab rovers you assistant agent control kb main",
      [("ask", "Say what you want to know", "The question, how the answer is", "judged, the files the rover may", "change, the compute it may spend."),
       ("my read", "Look at what is known", "Your assistant reads the index of", "experiments and the lessons, then", "drafts the protocol with you.", "file:exps/INDEX.md, LESSONS.md"),
       ("launch", "Launch the protocol", "The mission is this one file, on", "main. cape reads only that copy,", "so a rover cannot change its own.", "file:rovers/<slug>/protocol.md"),
       ("start", "Check, then start", "The environment must work, the", "budget be set. Then a branch, a", "worktree, and the loop to follow.", "file:rovers/<slug>/PROCEDURE.md")],
      also=("answer",), call="start",
      docs=[(LX, R4 + 107, "INDEX.md", "LESSONS.md"), (LX, R1 + 45, "protocol.md"), (RX, R1 + 45, "protocol.md", "PROCEDURE.md")])
stage("mission-explore.svg", "2. EXPLORE: ROUND AND ROUND, UNTIL THE MISSION IS DONE.",
      "The map in flight. The rover goes round a loop: it writes plan.md and the code and submits, sleeps while the job waits and "
      "runs, is woken, collects the run's records and analyses them, writes conclusion.md on its own branch, and plans the next "
      "experiment.",
      "lab rovers agent control pool clusters kb branches",
      [("submit", "Submit", "Plan first, code pushed,", "never over the budget.", "Then it goes to sleep.", "file:exps/…/<exp_id>/plan.md"),
       ("run", "Wait and run", "In the next free slot, in", "a read-only copy of the", "commit. Output goes to", "file:runs/<run_id>/"),
       ("wake", "Wake", "By a message: which jobs", "ended and how, and where", "each log is. Facts only,", "no advice."),
       ("collect", "Collect", "Metrics, log, commit and", "cost, into the experiment's", "folder, to analyse there.", "file:trials/<trial>/<run_id>/"),
       ("write", "Conclude", "The verdict, each number", "with its source. The log of", "what it did and why is in", "file:journal.md")],
      also=("read",), agent=working, loop="next experiment, until the mission is done: then stage 3",
      docs=[(RX, R3 + 61, "log.txt", "run_state.json"), (RX, R4 + 107, "LESSONS.md")])
stage("mission-return.svg", "3. RETURN: A REPORT COMES BACK, YOU DECIDE.",
      "The map at the return. The rover lands with report.md, once cape has checked that nothing is left loose; you are notified; "
      "your assistant checks the report and the journal against the run records; you decide; a catch merges the branch into main.",
      "mainline lab rovers you assistant agent control kb main branches",
      [("land", "Land", "Refused until report and", "journal are written, all is", "pushed, all runs collected.", "file:rovers/<slug>/report.md"),
       ("notify", "Hear about it", "One message. Nothing", "is merged until you", "come and look."),
       ("inspect", "Check the claims", "Each number against its", "run's records, each change", "against the agreed scope.", "file:report.md, journal.md"),
       ("ask", "Decide", "Endorse or reject each", "conclusion, and what it", "chose for you. The lessons", "you accept are written to", "file:exps/LESSONS.md"),
       ("catch", "Keep", "The branch merges into main", "and the index is rebuilt. Or", "salvage the records only, or", "extend: back to stage 2.", "file:exps/INDEX.md")],
      also=("answer",),
      docs=[(RX, R1 + 81, "report.md"), (LX, R4 + KBH + 43, "report.md")])

# ---------------------------------------------------------------- when a rover wakes
T0, ty = 170, 128                                              # where time starts, the first row


def bar(row, a, b, name, end, color):
    y = ty + 40 * row
    return (words(T0 - 16, y + 15, name, 14, INK, "end")
            + f'<rect x="{a}" y="{y}" width="{b - a}" height="20" rx="4" fill="{color}" stroke="none"/>' + words(b + 9, y + 15, end, 14, INK, "start", weight=600))


ry = ty + 40 * 3 + 30
save("rover-wakes.svg", 345, "WHEN A ROVER SLEEPS, AND WHAT WAKES IT.",
     "A timeline with three jobs of one experiment. When job A is done, nothing happens, because the others still run. When job B "
     "fails, the rover is woken at once. When job C, the last one, is done, the rover is woken to collect and conclude.",
     words(30, 84, "One experiment, three jobs. A rover never waits awake, so waiting costs no tokens.", 15, anchor="start"),
     bar(0, T0 + 60, 520, "job A", "done: the others still run, so no wake", "#5eead4"),
     bar(1, T0 + 60, 660, "job B", "failed", "#fca5a5"),
     bar(2, T0 + 60, 950, "job C", "done: the last one", "#5eead4"),
     words(T0 - 16, ry + 16, "the rover", 14, INK, "end", weight=700),
     line((T0, ry + 11), (1210, ry + 11), color=ORANGE[0], w=2, dash=True),
     *[f'<rect x="{a}" y="{ry}" width="{b - a}" height="22" rx="11" fill="{ORANGE[0]}" stroke="none"/>' for a, b in ((T0, T0 + 60), (660, 740), (950, 1080))],
     arrow((660, ty + 62), (660, ry - 3), dash=True), arrow((950, ty + 102), (950, ry - 3), dash=True),
     words(673, ry - 10, "woken at once", 14, INK, "start", weight=600), words(963, ry - 10, "woken: all have ended", 14, INK, "start", weight=600),
     *[words(x, ry + 41, t, 14) for x, t in ((T0 + 30, "submits"), (460, "sleeps"), (700, "finds out why"), (845, "sleeps"), (1015, "collects, concludes"))])
