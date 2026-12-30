"""Writes how-it-works.svg next to this file: the animation under the README's introduction.

    python3 docs/assets/how-it-works.py

The story, on one clock of T seconds (every element is animated with SMIL, dur=T, repeated, so the scenes stay in
step): at mission control (the mainline) you, the PI, and your assistant hit a question; the protocol and the codebase
are packed into one payload, loaded onto the rocket, fuelled with budget and launched; the rocket carries a rover to
the Agent Workplace, where rovers work in parallel; their jobs queue in the Job Pool, which dispatches each to the next
free GPU slot on two clusters, and the facts come back to wake them; the rover comes home in a capsule; cape catch
merges its code into main and its findings into the knowledge base.

The Job Pool's queue is simulated below (first in, first out, four GPU slots), so the animation shows real queueing.
Edit the timeline, then run this again. Standard library only.
"""
import random
from pathlib import Path

T = 35.0
W, H = 1200, 700

SKY_TOP, SKY_BOTTOM = "#070b1d", "#16203f"
TXT, SUB, DIM = "#e2e8f0", "#94a3b8", "#64748b"
BLUE, ORANGE, TEAL, GREEN, YELLOW, VIOLET = "#60a5fa", "#fb923c", "#2dd4bf", "#4ade80", "#facc15", "#a78bfa"
CARD, CARD_LINE = "#0f172a", "#334155"
ROVER_COLOR = {"a": "#38bdf8", "b": "#4ade80", "c": "#fb923c"}
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def kt(*pairs):
    """SMIL values/keyTimes from (second, value) pairs, padded to cover 0..T."""
    pts = sorted(pairs, key=lambda p: p[0])
    clean = []
    for s, v in pts:                                  # keyTimes must not go backwards
        s = min(max(s, 0.0), T)
        if clean and s < clean[-1][0]:
            s = clean[-1][0]
        clean.append((s, v))
    if clean[0][0] > 0:
        clean = [(0.0, clean[0][1])] + clean
    if clean[-1][0] < T:
        clean = clean + [(T, clean[-1][1])]
    return (f'values="{";".join(str(v) for _, v in clean)}" keyTimes="{";".join(f"{s / T:.4f}" for s, _ in clean)}" '
            f'dur="{T}s" repeatCount="indefinite"')


def fade(start, end, f=0.3, low=0, high=1):
    """Opacity: `low` outside [start, end], `high` inside."""
    if start <= 0:
        return f'<animate attributeName="opacity" {kt((0, high), (end, high), (end + f, low))}/>'
    return f'<animate attributeName="opacity" {kt((start - f, low), (start, high), (end, high), (end + f, low))}/>'


def move(*pairs):
    return f'<animateTransform attributeName="transform" type="translate" {kt(*[(s, f"{x:.1f},{y:.1f}") for s, (x, y) in pairs])}/>'


def text(x, y, s, size=14, color=TXT, weight=400, anchor="start", font=SANS, extra=""):
    return (f'<text x="{x}" y="{y}" font-family="{font}" font-size="{size}" fill="{color}" font-weight="{weight}" '
            f'text-anchor="{anchor}" {extra}>{esc(s)}</text>')


def chip(label, color, w=None, size=12, ink="#0b1020"):
    w = w or 12 + len(label) * 7.4
    return (f'<rect x="{-w / 2}" y="-11" width="{w}" height="22" rx="6" fill="{color}"/>'
            + text(0, 4, label, size, ink, 700, "middle", MONO))


# ---------------------------------------------------------------- the timeline (seconds)
ASK = (0.6, 3.2)                 # the PI's question
BOX = 3.0                        # the open package appears
ITEMS = (3.3, 4.8)               # protocol, then the codebase, fly into it
CLOSE = (4.8, 5.2)               # the flaps close; tape and label
LOAD = (5.5, 6.6)                # the package goes up into the rocket
FUEL = (6.6, 7.4)                # budget fills the tank
COUNT = (7.4, 8.0)               # 3, 2, 1
LIFT, ARRIVE = 8.0, 10.6
ROVER_C = 10.8

# rovers on the Agent Workplace
ROVERS = {"a": (700, 219, "rover/a", "data mix?"), "b": (865, 197, "rover/b", "lr schedule?"),
          "c": (1040, 185, "rover/c", "warmup?")}

# ---------------------------------------------------------------- the Job Pool, simulated
POOL_Y = 354
QHEAD, QSTEP = 902, 40           # queue position i is at x = QHEAD + i * QSTEP (0 = next to dispatch)
SCHED_X = 846                    # the scheduler, at the queue's head
RACK_TOP = 470
CLUSTERS = {"A": 760, "B": 1010}
SLOTS = [("A", 0), ("A", 1), ("B", 0), ("B", 1)]
SLOT_XY = {(c, i): (CLUSTERS[c] - 40 + i * 80, RACK_TOP + 64) for c, i in SLOTS}
# submissions: (rover, time); runs take RUN seconds; more jobs than slots, so a queue forms
# a rover submits a batch of runs at once (one cape submit, several jobs)
BATCHES = [("a", 0.4, 3), ("b", 1.0, 2), ("b", 6.4, 3), ("a", 8.0, 2), ("c", 11.8, 3), ("a", 12.4, 2),
           ("c", 15.6, 2), ("b", 16.2, 2), ("a", 19.8, 3), ("b", 22.6, 2), ("a", 26.0, 2), ("b", 29.4, 2)]
SUBMITS = [(r, s + 0.18 * k) for r, s, n in BATCHES for k in range(n)]
RUN = 4.2
TRAVEL = 0.7                     # rover -> queue
GAP = 0.35                       # the scheduler dispatches at most one job per GAP seconds


def simulate():
    jobs = []
    count = {}
    for r, s in SUBMITS:
        count[r] = count.get(r, 0) + 1
        jobs.append({"rover": r, "s": s, "q": s + TRAVEL, "name": f"{r}·{count[r]}", "pos": []})
    free = {k: 0.0 for k in SLOTS}
    queue, last_dispatch, t = [], -9.0, 0.0
    while t < T:
        for j in jobs:
            if "queued" not in j and j["q"] <= t:
                j["queued"] = True
                queue.append(j)
                j["pos"].append((t, len(queue) - 1))
        if queue and t - last_dispatch >= GAP:
            open_slots = [k for k in SLOTS if free[k] <= t]
            if open_slots:
                j = queue.pop(0)
                k = open_slots[0]
                j["d"], j["slot"], j["e"] = t, k, t + RUN
                free[k] = t + RUN + 0.3
                last_dispatch = t
                for i, other in enumerate(queue):
                    other["pos"].append((t, i))
        t = round(t + 0.05, 2)
    return jobs


JOBS = simulate()
FACTS = 0.9
c_end = max(j["e"] + FACTS for j in JOBS if j["rover"] == "c")
HOME = (c_end + 0.4, c_end + 3.4)          # rover C's capsule flies home after its last facts
INSPECT = (HOME[1] + 0.2, HOME[1] + 3.6)   # cape inspect: the audit before catch
CATCH = INSPECT[1] + 0.2

# the assistant's moves: it packs the payload, carries it to the rocket, and comes to audit the landing
PADX, STATION = 478, (390, 548)
ASSIST_HOME, ASSIST_PACK, ASSIST_LIFT, ASSIST_AUDIT = (316, 512), (334, 512), (390, 494), (372, 482)
ASSIST = [(0, ASSIST_HOME), (ASK[1] - 0.2, ASSIST_HOME), (ITEMS[0], ASSIST_PACK), (CLOSE[1], ASSIST_PACK),
          (LOAD[0], ASSIST_LIFT), (LOAD[0] + 0.55, (PADX - 60, 346)), (LOAD[1] - 0.25, (PADX, 328)),
          (LOAD[1] + 0.1, (PADX, 328)), (FUEL[1], ASSIST_HOME), (INSPECT[0] - 0.4, ASSIST_HOME),
          (INSPECT[0] + 0.2, ASSIST_AUDIT), (CATCH + 0.3, ASSIST_AUDIT), (CATCH + 1.1, ASSIST_HOME)]
END = T - 0.4
assert CATCH + 3 < END, "the timeline does not fit in T"

CAPTIONS = [
    (0.0, BOX + 0.2, "Mission control: you and your assistant run the mainline. A question comes up."),
    (BOX + 0.2, LOAD[0], "Your assistant packs the payload: the protocol and the codebase at one commit."),
    (LOAD[0], LIFT, "It loads the payload onto the rocket, fuelled with budget."),
    (LIFT, ROVER_C + 0.8, "cape launch: the rocket carries a rover to the Agent Workplace."),
    (ROVER_C + 0.8, 14.8, "Rovers work in parallel, each on its own question, in its own branch and worktree."),
    (14.8, 19.6, "cape submit: jobs queue in the Job Pool, which sends each to the next free GPU slot."),
    (19.6, HOME[0], "Jobs done: the facts wake the rover. It analyses and asks the next question."),
    (HOME[0], INSPECT[0], "cape land: rover C comes home with its code, experiments and report."),
    (INSPECT[0], CATCH, "cape inspect: you and your assistant audit the report, experiments, budget and code."),
    (CATCH, END, "cape catch: the code merges into main, the findings into the knowledge base."),
]

out = []
add = out.append
add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
    'aria-label="How Cape Canaveral works: at mission control the protocol and the codebase are packed into one '
    'payload, loaded onto a rocket fuelled with budget, and launched; the rocket carries a rover to the Agent '
    'Workplace, where rovers work in parallel; their jobs queue in the Job Pool, which sends each to the next free GPU '
    'slot on two clusters, and the facts wake them; a rover comes home and cape catch merges its code into main and '
    'its findings into the knowledge base.">')
add('<defs>'
    f'<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{SKY_TOP}"/><stop offset="1" stop-color="{SKY_BOTTOM}"/></linearGradient>'
    '<linearGradient id="moon" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#d7dde8"/><stop offset="1" stop-color="#8b97ab"/></linearGradient>'
    '<linearGradient id="ground" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1b2644"/><stop offset="1" stop-color="#0d1326"/></linearGradient>'
    '<linearGradient id="hull" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#cbd5e1"/></linearGradient>'
    '<linearGradient id="coat" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#d5dde8"/></linearGradient>'
    '<linearGradient id="box" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#d9a066"/><stop offset="1" stop-color="#b07a43"/></linearGradient>'
    '<linearGradient id="botshell" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#dfe3ee"/></linearGradient>'
    f'<radialGradient id="glow"><stop offset="0" stop-color="{VIOLET}" stop-opacity=".6"/><stop offset="1" stop-color="{VIOLET}" stop-opacity="0"/></radialGradient>'
    '<radialGradient id="wake"><stop offset="0" stop-color="#93c5fd" stop-opacity=".7"/><stop offset="1" stop-color="#93c5fd" stop-opacity="0"/></radialGradient>'
    '<radialGradient id="hover"><stop offset="0" stop-color="#c4b5fd" stop-opacity=".8"/><stop offset="1" stop-color="#c4b5fd" stop-opacity="0"/></radialGradient>'
    '<radialGradient id="flame" cx=".2" cy=".5" r=".9"><stop offset="0" stop-color="#fff7ed"/><stop offset=".35" stop-color="#fde047"/><stop offset=".75" stop-color="#f97316"/><stop offset="1" stop-color="#f97316" stop-opacity="0"/></radialGradient>'
    '<clipPath id="card"><rect x="0" y="0" width="1200" height="700" rx="16"/></clipPath>'
    '</defs>')
add('<g clip-path="url(#card)">')
add(f'<rect width="{W}" height="{H}" fill="url(#sky)"/>')

rng = random.Random(7)
for _ in range(90):
    x, y, r = rng.uniform(0, W), rng.uniform(0, 300), rng.choice((0.6, 0.8, 1.0, 1.3))
    if 20 < x < 350 and 85 < y < 440:
        continue
    add(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r}" fill="#fff"><animate attributeName="opacity" '
        f'values=".25;.9;.25" dur="{rng.uniform(2.5, 6):.1f}s" begin="{rng.uniform(0, 5):.1f}s" repeatCount="indefinite"/></circle>')

# ---------------------------------------------------------------- Agent Workplace (the moon)
add('<path d="M520,304 C590,252 760,222 865,214 C960,206 1080,198 1200,200 L1200,304 Z" fill="url(#moon)"/>')
for cx, cy, rx, ry in ((610, 284, 16, 4), (780, 256, 22, 5), (930, 236, 14, 3.5), (1000, 266, 26, 6), (1150, 240, 18, 4)):
    add(f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="#7b879b" opacity=".7"/>')
add(text(600, 44, "AGENT WORKPLACE", 15, ORANGE, 700, extra='letter-spacing="2"'))
add(text(600, 64, "rovers work in parallel, each in its own branch and worktree", 13, SUB))


def rover(x, y, key):
    name, q, col = ROVERS[key][2], ROVERS[key][3], ROVER_COLOR[key]
    wheels = "".join(f'<circle cx="{wx}" cy="12" r="7" fill="#1f2937" stroke="#94a3b8" stroke-width="2"/>'
                     f'<circle cx="{wx}" cy="12" r="2" fill="#94a3b8"/>' for wx in (-20, 0, 20))
    body = (f'<path d="M-20,12 L-10,2 L10,2 L20,12" fill="none" stroke="#94a3b8" stroke-width="2.5"/>'
            '<rect x="-24" y="-8" width="48" height="12" rx="3" fill="url(#hull)" stroke="#94a3b8"/>'
            f'<rect x="-24" y="-1" width="48" height="3" fill="{col}"/>'
            '<rect x="-29" y="-15" width="40" height="5" rx="1" fill="#2563eb" stroke="#93c5fd" stroke-width=".8"/>'
            + "".join(f'<line x1="{lx}" y1="-15" x2="{lx}" y2="-10" stroke="#93c5fd" stroke-width=".6"/>' for lx in (-19, -9, 1))
            + '<line x1="16" y1="-8" x2="16" y2="-28" stroke="#cbd5e1" stroke-width="2.5"/>'
            '<rect x="9" y="-36" width="16" height="9" rx="2" fill="url(#hull)" stroke="#94a3b8"/>'
            '<circle cx="21" cy="-31.5" r="2.4" fill="#0f172a"/>'
            f'<circle cx="-22" cy="-20" r="2.6" fill="{col}"><animate attributeName="opacity" values="1;.2;1" dur="1.4s" repeatCount="indefinite"/></circle>')
    tag = (f'<g transform="translate(0,-64)"><rect x="-62" y="-20" width="124" height="38" rx="8" fill="{CARD}" stroke="{col}" stroke-opacity=".8"/>'
           f'<rect x="-62" y="-20" width="6" height="38" rx="3" fill="{col}"/>'
           + text(3, -4, name, 12, col, 700, "middle", MONO) + text(3, 12, q, 12, TXT, 500, "middle") + '</g>')
    patrol = (f'<animateTransform attributeName="transform" type="translate" values="0,0;6,0;0,0;-4,0;0,0" '
              f'dur="{5 + (x % 3)}s" repeatCount="indefinite"/>')
    return f'<g transform="translate({x},{y})">{tag}<g>{patrol}{wheels}{body}</g></g>'


for key, (x, y, _, _) in ROVERS.items():
    times = [p for j in JOBS if j["rover"] == key for p in ((j["e"] + FACTS - 0.05, 0), (j["e"] + FACTS, .9), (j["e"] + FACTS + 0.9, 0))]
    add(f'<circle cx="{x}" cy="{y}" r="36" fill="url(#wake)" opacity="0"><animate attributeName="opacity" {kt((0, 0), *times)}/></circle>')
add(rover(*ROVERS["a"][:2], "a"))
add(rover(*ROVERS["b"][:2], "b"))
add(f'<g opacity="0">{fade(ROVER_C, HOME[0] + 0.2)}{rover(*ROVERS["c"][:2], "c")}</g>')
c_subs = [j["s"] for j in JOBS if j["rover"] == "c"]
fuel = [(ROVER_C, 62)] + [p for i, s in enumerate(c_subs) for p in ((s, 62 - 14 * i), (s + 0.4, 62 - 14 * (i + 1)))]
cx, cy = ROVERS["c"][0], ROVERS["c"][1]
add(f'<g opacity="0">{fade(ROVER_C + 0.4, HOME[0])}'
    f'<rect x="{cx + 70}" y="{cy - 88}" width="74" height="36" rx="8" fill="{CARD}" stroke="{CARD_LINE}"/>'
    + text(cx + 107, cy - 74, "budget", 11, SUB, 500, "middle")
    + f'<rect x="{cx + 76}" y="{cy - 66}" width="62" height="7" rx="3.5" fill="#1e293b"/>'
    f'<rect x="{cx + 76}" y="{cy - 66}" width="62" height="7" rx="3.5" fill="{YELLOW}"><animate attributeName="width" {kt(*fuel)}/></rect></g>')

# ---------------------------------------------------------------- Job Pool: queue and scheduler
add(f'<rect x="590" y="{POOL_Y - 28}" width="580" height="56" rx="12" fill="{CARD}" stroke="{TEAL}" stroke-width="1.5"/>')
add(text(606, POOL_Y - 4, "JOB POOL", 14, TEAL, 700, extra='letter-spacing="1.5"'))
add(text(606, POOL_Y + 14, "queue · schedule · budgets", 12, SUB))
# the queue track
add(f'<rect x="{QHEAD - 22}" y="{POOL_Y - 15}" width="{1160 - QHEAD + 22}" height="30" rx="8" fill="#0b1224" stroke="#1f3b3a"/>')
for i in range(7):
    add(f'<rect x="{QHEAD + i * QSTEP - 17}" y="{POOL_Y - 10}" width="34" height="20" rx="5" fill="none" stroke="{TEAL}" stroke-opacity=".18" stroke-dasharray="3 3"/>')
add(f'<path d="M{QHEAD + 6 * QSTEP + 22},{POOL_Y} l-8,-5 v10 z" fill="{TEAL}" opacity=".5"/>')
add(text(QHEAD + 3 * QSTEP, POOL_Y - 20, "← waiting jobs, first in first out", 10, DIM, 500, "middle"))
# the scheduler: a dial that turns
add(f'<g transform="translate({SCHED_X},{POOL_Y})"><circle r="17" fill="#0b1224" stroke="{TEAL}" stroke-width="1.5"/>'
    f'<g><animateTransform attributeName="transform" type="rotate" values="0;360" dur="3s" repeatCount="indefinite"/>'
    f'<path d="M0,-11 A11,11 0 0 1 11,0" fill="none" stroke="{TEAL}" stroke-width="3" stroke-linecap="round"/></g>'
    f'<circle r="3" fill="{TEAL}"/></g>')
add(text(SCHED_X, POOL_Y + 34, "scheduler", 10, TEAL, 600, "middle"))
# links: rovers into the queue, scheduler to each cluster
for key, (x, y, _, _) in ROVERS.items():
    add(f'<line x1="{x}" y1="{y + 22}" x2="{x}" y2="{POOL_Y - 28}" stroke="{ROVER_COLOR[key]}" stroke-opacity=".22" stroke-dasharray="3 5"/>')
for c, x in CLUSTERS.items():
    add(f'<path d="M{SCHED_X},{POOL_Y + 17} C{SCHED_X},{POOL_Y + 70} {x},{POOL_Y + 50} {x},{RACK_TOP}" fill="none" stroke="{TEAL}" stroke-opacity=".3" stroke-dasharray="3 5"/>')

# ---------------------------------------------------------------- ground
add(f'<rect x="0" y="460" width="{W}" height="{H - 460}" fill="url(#ground)"/>')
add(f'<line x1="0" y1="460" x2="{W}" y2="460" stroke="#334155"/>')

# clusters: two, two GPU slots each
add(text(600, 452, "CLUSTERS", 13, TEAL, 700, extra='letter-spacing="1.5"'))
for c, x in CLUSTERS.items():
    add(f'<rect x="{x - 100}" y="{RACK_TOP}" width="200" height="104" rx="12" fill="#0b1224" stroke="{CARD_LINE}"/>')
    for row in range(2):
        y = RACK_TOP + 12 + row * 14
        add(f'<rect x="{x - 86}" y="{y}" width="172" height="9" rx="2" fill="#1e293b"/>')
        add(f'<circle cx="{x + 78}" cy="{y + 4.5}" r="2" fill="{GREEN}"><animate attributeName="opacity" values="1;.3;1" dur="{1.1 + row * .5:.1f}s" repeatCount="indefinite"/></circle>')
    for i in range(2):
        sx, sy = SLOT_XY[(c, i)]
        add(f'<rect x="{sx - 34}" y="{sy - 18}" width="68" height="40" rx="7" fill="#111c33" stroke="#334155"/>')
        add(text(sx, sy + 33, f"GPU {i + 1}", 10, DIM, 600, "middle", MONO))
    add(text(x, RACK_TOP + 126, f"GPU cluster {c} · 2 slots", 13, TXT, 600, "middle"))

# jobs: rover -> queue (moving up as jobs ahead leave) -> slot (running) ; then facts -> rover
for j in JOBS:
    r = j["rover"]
    rx, ry = ROVERS[r][0], ROVERS[r][1]
    col = ROVER_COLOR[r]
    pts = [(j["s"], (rx, ry + 30))]
    first = True
    for t, i in j["pos"]:
        x = QHEAD + i * QSTEP
        if first:
            pts.append((t, (x, POOL_Y)))
            first = False
        else:
            prev = pts[-1][1]
            pts += [(t, prev), (t + 0.3, (x, POOL_Y))]
    sx, sy = SLOT_XY[j["slot"]]
    pts += [(j["d"], (QHEAD, POOL_Y)), (j["d"] + 0.15, (SCHED_X, POOL_Y)), (j["d"] + 0.75, (sx, sy - 2))]
    add(f'<g opacity="0">{fade(j["s"], j["e"], f=0.1)}{move(*pts)}{chip(j["name"], col, 40 if len(j["name"]) > 3 else 34)}</g>')
    # the slot lights and its progress bar runs while the job runs
    add(f'<rect x="{sx - 34}" y="{sy - 18}" width="68" height="40" rx="7" fill="none" stroke="{col}" stroke-width="2" opacity="0">{fade(j["d"] + 0.75, j["e"], f=0.1)}</rect>')
    add(f'<rect x="{sx - 28}" y="{sy + 13}" width="0" height="4" rx="2" fill="{col}" opacity="0">{fade(j["d"] + 0.75, j["e"], f=0.1)}'
        f'<animate attributeName="width" {kt((j["d"] + 0.75, 0), (j["e"], 56), (j["e"] + 0.1, 0))}/></rect>')
    add(f'<g opacity="0">{fade(j["e"], j["e"] + FACTS, f=0.08)}{move((j["e"], (sx, sy - 30)), (j["e"] + FACTS, (rx + 36, ry + 8)))}'
        f'{chip("facts", BLUE, 50)}</g>')

# ---------------------------------------------------------------- knowledge base
add(f'<rect x="24" y="96" width="320" height="338" rx="14" fill="{CARD}" stroke="{CARD_LINE}"/>')
add(text(42, 124, "KNOWLEDGE BASE", 14, BLUE, 700, extra='letter-spacing="1.5"'))
add(text(42, 143, "exps/ · shared by the mainline and every rover", 12, SUB))
add(text(42, 172, "exps/INDEX.md", 12, SUB, 600, font=MONO))


def row(y, eid, title, status, color):
    return (f'<rect x="36" y="{y - 15}" width="296" height="22" rx="5" fill="#111c33"/>'
            + text(44, y, eid, 12, TXT, 600, font=MONO) + text(110, y, title, 12, TXT)
            + f'<circle cx="252" cy="{y - 4}" r="4" fill="{color}"/>' + text(261, y, status, 11, color, 600))


for i, rr in enumerate([("exp-019", "baseline repro", "concluded", GREEN), ("exp-020", "data mix ablation", "concluded", GREEN),
                        ("exp-021", "long-context eval", "running", YELLOW)]):
    add(row(194 + i * 26, *rr))
add(f'<g opacity="0">{fade(CATCH + 1.3, END)}' + row(272, "exp-022", "warmup · rover/c", "caught", ORANGE)
    + f'<rect x="36" y="257" width="296" height="22" rx="5" fill="none" stroke="{ORANGE}"/></g>')
add(text(42, 312, "LESSONS.md", 12, SUB, 600, font=MONO))
for i, l in enumerate(["• lr above 3e-4 diverges at this scale (exp-009)", "• cosine decay beats step decay (exp-015)"]):
    add(text(44, 334 + i * 20, l, 12, TXT))
add(f'<g opacity="0">{fade(CATCH + 1.6, END)}' + text(44, 374, "• 2k warmup steps stabilise long runs (exp-022)", 12, ORANGE, 600) + '</g>')
add(text(42, 404, "ENV.md", 12, SUB, 600, font=MONO))
add(text(96, 404, "environments validated on each cluster", 12, TXT))
add(text(42, 424, "LAB INFRA", 10, DIM, 700, extra='letter-spacing="1.5"'))

# ---------------------------------------------------------------- mission control
add(text(32, 628, "MISSION CONTROL · the mainline", 13, BLUE, 700, extra='letter-spacing="1"'))
# desk, keyboard, monitors
add('<rect x="96" y="560" width="196" height="9" rx="3" fill="#3b4a63"/>'
    '<rect x="106" y="569" width="7" height="25" fill="#2b3850"/><rect x="276" y="569" width="7" height="25" fill="#2b3850"/>'
    '<rect x="112" y="553" width="44" height="6" rx="2" fill="#64748b"/>')
for mx in (136, 204):
    add(f'<rect x="{mx}" y="508" width="62" height="42" rx="5" fill="#0b1224" stroke="#64748b" stroke-width="2"/>'
        f'<rect x="{mx + 28}" y="550" width="6" height="7" fill="#64748b"/><rect x="{mx + 20}" y="556" width="22" height="3" rx="1.5" fill="#64748b"/>')
    for k in range(4):
        add(f'<rect x="{mx + 7}" y="{515 + k * 8}" width="{[36, 24, 44, 30][k]}" height="3" rx="1.5" fill="{[BLUE, TEAL, SUB, VIOLET][k]}" opacity=".85"/>')

# the PI: seated, facing the desk, lab coat, glasses, headset
add('<g transform="translate(64,0)">'
    # chair: base, post, seat, back
    '<path d="M-22,594 L22,594 M0,594 L0,566" stroke="#475569" stroke-width="4" stroke-linecap="round"/>'
    '<circle cx="-20" cy="596" r="3" fill="#334155"/><circle cx="20" cy="596" r="3" fill="#334155"/>'
    '<rect x="-20" y="558" width="40" height="9" rx="4" fill="#475569"/>'
    '<rect x="-26" y="514" width="11" height="48" rx="5" fill="#475569"/>'
    # legs: thigh forward, shin down, shoe
    '<path d="M-6,560 L30,560 L33,588" stroke="#1e3a8a" stroke-width="11" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    '<path d="M28,590 L44,590 Q46,584 38,583 L30,583 Z" fill="#111827"/>'
    # torso: lab coat over a blue shirt
    '<path d="M-14,562 L-12,522 Q-10,508 4,506 Q18,508 20,522 L22,562 Z" fill="url(#coat)" stroke="#94a3b8" stroke-width="1"/>'
    '<path d="M0,507 L5,522 L10,507 Z" fill="#3b82f6"/>'
    '<path d="M-1,507 L4,530 M11,507 L6,530" stroke="#94a3b8" stroke-width="1"/>'
    '<rect x="10" y="532" width="7" height="2" fill="#3b82f6"/>'                          # pen in the pocket
    # arm: shoulder to keyboard
    '<path d="M10,516 Q24,534 36,546 L52,552" stroke="url(#coat)" stroke-width="9" stroke-linecap="round" fill="none"/>'
    '<path d="M10,516 Q24,534 36,546 L52,552" stroke="#94a3b8" stroke-width="9.8" stroke-linecap="round" fill="none" opacity=".25"/>'
    '<circle cx="54" cy="552" r="4" fill="#f5c9a1"/>'
    # head: neck, face, ear, hair, glasses, headset
    '<rect x="0" y="496" width="8" height="12" rx="3" fill="#f5c9a1"/>'
    '<path d="M-7,486 Q-8,470 6,468 Q19,468 19,482 Q19,491 14,496 Q8,500 1,498 Q-6,495 -7,486 Z" fill="#f5c9a1"/>'
    '<circle cx="0" cy="485" r="3.4" fill="#eab48a"/>'
    '<path d="M-9,484 Q-11,466 5,464 Q21,463 21,476 Q15,470 8,472 Q2,471 -1,478 Q-4,476 -9,484 Z" fill="#3f2a1d"/>'
    '<circle cx="13" cy="481" r="4.2" fill="none" stroke="#1f2937" stroke-width="1.6"/>'
    '<line x1="6" y1="480" x2="8.8" y2="480.5" stroke="#1f2937" stroke-width="1.4"/>'
    '<circle cx="13.6" cy="481" r="1.1" fill="#1f2937"/>'
    '<path d="M14,491 Q17,492 18,490" stroke="#9a5b3b" stroke-width="1.2" fill="none" stroke-linecap="round"/>'
    '<path d="M-6,478 Q-2,458 14,461" stroke="#111827" stroke-width="2.6" fill="none"/>'      # headset band
    '<rect x="-5" y="479" width="7" height="11" rx="3" fill="#111827"/>'                       # ear cup
    '<path d="M1,488 Q8,498 16,495" stroke="#111827" stroke-width="1.6" fill="none"/>'        # mic boom
    f'<circle cx="16.5" cy="495" r="1.8" fill="{ORANGE}"/>'
    '</g>')
# the assistant: a hovering co-pilot bot
ASSISTANT_SVG = (f'<g>{move(*ASSIST)}<g>'
    '<animateTransform attributeName="transform" type="translate" values="0,0;0,-7;0,0" dur="3.2s" repeatCount="indefinite"/>'
    '<ellipse cx="0" cy="44" rx="20" ry="5" fill="url(#hover)"/>'
    # body
    '<path d="M-15,14 Q-16,36 0,38 Q16,36 15,14 Z" fill="url(#botshell)" stroke="#a5b4fc" stroke-width="1"/>'
    f'<circle cx="0" cy="25" r="5" fill="{VIOLET}"><animate attributeName="opacity" values=".5;1;.5" dur="2s" repeatCount="indefinite"/></circle>'
    '<circle cx="0" cy="25" r="8" fill="none" stroke="#c4b5fd" stroke-opacity=".6"/>'
    # arms
    '<path d="M-15,18 Q-24,24 -22,32" stroke="#cbd5e1" stroke-width="4" fill="none" stroke-linecap="round"/>'
    '<path d="M15,18 Q25,12 26,4" stroke="#cbd5e1" stroke-width="4" fill="none" stroke-linecap="round">'
    '<animateTransform attributeName="transform" type="rotate" values="0 15 18;-14 15 18;0 15 18" dur="1.6s" repeatCount="indefinite"/></path>'
    # head
    '<rect x="-22" y="-22" width="44" height="34" rx="12" fill="url(#botshell)" stroke="#a5b4fc" stroke-width="1"/>'
    f'<rect x="-27" y="-11" width="6" height="12" rx="3" fill="{VIOLET}"/><rect x="21" y="-11" width="6" height="12" rx="3" fill="{VIOLET}"/>'
    '<rect x="-16" y="-16" width="32" height="22" rx="8" fill="#111833"/>'
    '<rect x="-10" y="-11" width="6" height="9" rx="3" fill="#67e8f9"><animate attributeName="height" values="9;9;1;9" keyTimes="0;.92;.96;1" dur="3.5s" repeatCount="indefinite"/></rect>'
    '<rect x="4" y="-11" width="6" height="9" rx="3" fill="#67e8f9"><animate attributeName="height" values="9;9;1;9" keyTimes="0;.92;.96;1" dur="3.5s" repeatCount="indefinite"/></rect>'
    '<path d="M-4,2 Q0,5 4,2" stroke="#67e8f9" stroke-width="1.6" fill="none" stroke-linecap="round"/>'
    '<line x1="0" y1="-22" x2="0" y2="-31" stroke="#cbd5e1" stroke-width="2"/>'
    f'<circle cx="0" cy="-33" r="3.5" fill="{VIOLET}"><animate attributeName="r" values="3;4.2;3" dur="1.8s" repeatCount="indefinite"/></circle>'
    '</g></g>')
add(text(150, 606, "you · Human", 12, TXT, 600, "middle"))
add(text(316, 598, "assistant", 12, TXT, 600, "middle"))
add(text(316, 611, "(Codex, Claude Code, etc.)", 10, SUB, 500, "middle"))
add(text(406, 606, "packing", 12, SUB, 600, "middle"))
# the question
add(f'<g opacity="0">{fade(*ASK)}<rect x="88" y="430" width="228" height="30" rx="15" fill="#f8fafc"/>'
    '<path d="M98,458 L84,470 L112,458 Z" fill="#f8fafc"/>'
    + text(202, 450, "Does warmup stabilise long runs?", 13, "#0f172a", 600, "middle") + '</g>')
# main
MAIN_END = 350                   # main's latest commit before the catch; the merge commit then becomes the latest
add(f'<line x1="24" y1="648" x2="{MAIN_END}" y2="648" stroke="{BLUE}" stroke-width="3" stroke-linecap="round">'
    f'<animate attributeName="x2" {kt((CATCH + 0.6, MAIN_END), (CATCH + 1.1, PADX), (END, PADX), (END + 0.3, MAIN_END))}/></line>')
for x in (70, 140, 210, 280, MAIN_END):
    add(f'<circle cx="{x}" cy="648" r="5" fill="{SKY_BOTTOM}" stroke="{BLUE}" stroke-width="2.5"/>')
add(text(24, 640, "main", 12, BLUE, 700, font=MONO))

# ---------------------------------------------------------------- packing station, launch pad, fuel
PADX = 478
STATION = (390, 548)
add(f'<rect x="{STATION[0] - 36}" y="566" width="72" height="8" rx="3" fill="#3b4a63"/>'
    f'<rect x="{STATION[0] - 30}" y="574" width="6" height="20" fill="#2b3850"/><rect x="{STATION[0] + 24}" y="574" width="6" height="20" fill="#2b3850"/>')


def package(open_flaps):
    """The parcel, centred on (0, 0); flaps animated open -> closed when open_flaps."""
    flap_l = '<path d="M-26,-16 L0,-16 L0,-12 L-26,-12 Z" fill="#c78d52" stroke="#8a5a2b" stroke-width="1"/>'
    flap_r = '<path d="M0,-16 L26,-16 L26,-12 L0,-12 Z" fill="#c78d52" stroke="#8a5a2b" stroke-width="1"/>'
    if open_flaps:
        flap_l = (f'<g>{flap_l}<animateTransform attributeName="transform" type="rotate" '
                  f'{kt((CLOSE[0], "150 -26 -16"), (CLOSE[1], "0 -26 -16"))}/></g>')
        flap_r = (f'<g>{flap_r}<animateTransform attributeName="transform" type="rotate" '
                  f'{kt((CLOSE[0], "-150 26 -16"), (CLOSE[1], "0 26 -16"))}/></g>')
    return ('<rect x="-26" y="-16" width="52" height="34" rx="3" fill="url(#box)" stroke="#8a5a2b" stroke-width="1.2"/>'
            + flap_l + flap_r
            + f'<g opacity="0">{fade(CLOSE[1], LOAD[1] + 0.4, f=0.1)}'
            '<rect x="-4" y="-16" width="8" height="34" fill="#e8d3a8" opacity=".9"/>'
            '<rect x="-20" y="0" width="40" height="12" rx="2" fill="#f8fafc"/>'
            + text(0, 9.5, "PAYLOAD", 8, "#0f172a", 800, "middle", MONO) + '</g>')


PACKAGE_SVG = (f'<g opacity="0">{fade(BOX, LOAD[1] - 0.05, f=0.2)}'
    f'{move((BOX, STATION), (LOAD[0], STATION), (LOAD[0] + 0.55, (PADX - 60, 400)), (LOAD[1] - 0.25, (PADX, 382)))}'
    f'<g><animateTransform attributeName="transform" type="scale" {kt((LOAD[1] - 0.25, 1), (LOAD[1], .3))}/>{package(True)}</g></g>')


def doc_icon():
    return ('<path d="M-11,-14 L5,-14 L11,-8 L11,14 L-11,14 Z" fill="#f8fafc" stroke="#94a3b8"/>'
            '<path d="M5,-14 L5,-8 L11,-8" fill="#cbd5e1" stroke="#94a3b8"/>'
            f'<rect x="-7" y="-8" width="9" height="2.5" rx="1" fill="{ORANGE}"/>'
            + "".join(f'<rect x="-7" y="{-2 + k * 5}" width="{[14, 11, 14][k]}" height="2" rx="1" fill="#94a3b8"/>' for k in range(3)))


def code_icon():
    return ('<path d="M-14,-11 L-4,-11 L-1,-7 L14,-7 L14,12 L-14,12 Z" fill="#3b82f6" stroke="#93c5fd"/>'
            + text(0, 7, "</>", 10, "#fff", 800, "middle", MONO))


for icon, label, start, (t0, t1) in ((doc_icon(), "protocol.md", (167, 526), (ITEMS[0], ITEMS[0] + 0.8)),
                                     (code_icon(), "codebase @ 3f2a1c", (235, 526), (ITEMS[0] + 0.7, ITEMS[1]))):
    mid = (ASSIST_PACK[0] + 22, ASSIST_PACK[1] - 14)
    add(f'<g opacity="0">{fade(t0 - 0.2, t1 - 0.05, f=0.12)}'
        f'{move((t0 - 0.2, start), (t0, start), ((t0 + t1) / 2, mid), (t1, (STATION[0], STATION[1] - 6)))}'
        f'{icon}' + f'<rect x="{-6 - len(label) * 3.4}" y="-36" width="{12 + len(label) * 6.8}" height="18" rx="5" fill="{CARD}" stroke="{CARD_LINE}"/>'
        + text(0, -23, label, 11, TXT, 700, "middle", MONO) + '</g>')
# launch pad and tower
add(f'<rect x="{PADX - 46}" y="456" width="92" height="8" rx="2" fill="#475569"/>')
add(f'<g stroke="#64748b" stroke-width="2"><line x1="{PADX + 30}" y1="350" x2="{PADX + 30}" y2="456"/>'
    f'<line x1="{PADX + 40}" y1="350" x2="{PADX + 40}" y2="456"/>'
    + "".join(f'<line x1="{PADX + 30}" y1="{y}" x2="{PADX + 40}" y2="{y + 12}"/>' for y in range(352, 450, 14)) + '</g>')
add(text(PADX, 486, "launch pad", 12, SUB, 600, "middle"))
# loading flash on the rocket's payload bay
add(f'<circle cx="{PADX}" cy="382" r="16" fill="none" stroke="{YELLOW}" stroke-width="2" opacity="0">'
    f'<animate attributeName="opacity" {kt((LOAD[1] - 0.1, 0), (LOAD[1], 1), (LOAD[1] + 0.6, 0))}/>'
    f'<animate attributeName="r" {kt((LOAD[1] - 0.1, 8), (LOAD[1] + 0.6, 26))}/></circle>')
# fuel gauge = budget, right of the tower
GX = PADX - 76
add(f'<rect x="{GX}" y="372" width="14" height="80" rx="7" fill="#1e293b" stroke="#475569"/>')
add(f'<rect x="{GX}" y="452" width="14" height="0" rx="7" fill="{YELLOW}">'
    f'<animate attributeName="height" {kt((FUEL[0], 0), (FUEL[1], 80), (LIFT + 0.6, 80), (ARRIVE, 0))}/>'
    f'<animate attributeName="y" {kt((FUEL[0], 452), (FUEL[1], 372), (LIFT + 0.6, 372), (ARRIVE, 452))}/></rect>')
add(f'<g opacity="0">{fade(FUEL[0] - 0.3, LIFT + 0.8)}' + text(GX + 7, 364, "fuel = budget", 11, YELLOW, 700, "middle") + '</g>')
add(f'<g opacity="0">{fade(*COUNT, f=0.1)}' + text(PADX, 336, "3 · 2 · 1", 18, YELLOW, 800, "middle", MONO) + '</g>')

# the rocket (drawn along +x; rotate="auto" turns it up the path)
ROCKET_PATH = f"M{PADX},412 C{PADX},220 600,98 780,96 S960,100 1030,100"
rocket = ('<g>'
          f'<path d="M-44,0 L-80,-9 Q-96,0 -80,9 Z" fill="url(#flame)" opacity="0">'
          f'<animate attributeName="opacity" {kt((LIFT - 0.5, 0), (LIFT - 0.3, 1), (ARRIVE - 0.2, 1), (ARRIVE, 0))}/>'
          '<animateTransform attributeName="transform" type="scale" values="1,1;1.25,.85;.9,1.1;1,1" dur=".25s" repeatCount="indefinite"/></path>'
          '<path d="M-40,-11 L-52,-22 L-30,-11 Z M-40,11 L-52,22 L-30,11 Z" fill="#ef4444"/>'
          '<path d="M-44,-11 L24,-11 Q44,-8 52,0 Q44,8 24,11 L-44,11 Z" fill="url(#hull)" stroke="#94a3b8"/>'
          '<path d="M24,-11 Q44,-8 52,0 Q44,8 24,11 Z" fill="#ef4444"/>'
          '<rect x="-30" y="-11" width="6" height="22" fill="#ef4444"/>'
          '<rect x="4" y="-8" width="16" height="16" rx="3" fill="none" stroke="#94a3b8" stroke-dasharray="2 2"/>'
          f'<circle cx="-8" cy="0" r="5" fill="{BLUE}" stroke="#e2e8f0" stroke-width="2"/>'
          '</g>')
add(f'<g>{fade(0, ARRIVE, f=0.3)}<g>{rocket}'
    f'<animateMotion path="{ROCKET_PATH}" keyPoints="0;0;1;1" keyTimes="0;{LIFT / T:.4f};{ARRIVE / T:.4f};1" '
    f'calcMode="spline" keySplines="0 0 1 1;.5 0 .3 1;0 0 1 1" rotate="auto" dur="{T}s" repeatCount="indefinite"/></g></g>')
for dx in (-30, 0, 30):
    add(f'<circle cx="{PADX + dx}" cy="452" r="14" fill="#cbd5e1" opacity="0">'
        f'<animate attributeName="opacity" {kt((LIFT - 0.2, 0), (LIFT + 0.2, .5), (LIFT + 1.6, 0))}/>'
        f'<animate attributeName="r" {kt((LIFT - 0.2, 6), (LIFT + 1.6, 28))}/></circle>')
add(f'<ellipse cx="{ROVERS["c"][0]}" cy="{ROVERS["c"][1] + 18}" rx="10" ry="3" fill="none" stroke="#e2e8f0" opacity="0">'
    f'<animate attributeName="opacity" {kt((ARRIVE - 0.1, 0), (ARRIVE + 0.1, .8), (ARRIVE + 1.2, 0))}/>'
    f'<animate attributeName="rx" {kt((ARRIVE - 0.1, 8), (ARRIVE + 1.2, 46))}/></ellipse>')

# ---------------------------------------------------------------- home and catch
HOME_PATH = f"M{ROVERS['c'][0]},{ROVERS['c'][1] - 10} C1040,30 600,40 {PADX},440"
capsule = ('<g>'
           f'<g opacity="0"><animate attributeName="opacity" {kt((HOME[0] + 1.7, 0), (HOME[0] + 2.0, 1), (HOME[1] + 0.6, 1), (HOME[1] + 0.9, 0))}/>'
           '<path d="M-26,-40 Q0,-70 26,-40 Z" fill="#f97316"/><path d="M-26,-40 Q-13,-50 0,-40 Q13,-50 26,-40" fill="none" stroke="#fff" stroke-width="1.5"/>'
           '<line x1="-26" y1="-40" x2="-8" y2="-10" stroke="#e2e8f0"/><line x1="26" y1="-40" x2="8" y2="-10" stroke="#e2e8f0"/></g>'
           '<path d="M-14,8 L-9,-10 L9,-10 L14,8 Z" fill="url(#hull)" stroke="#94a3b8"/>'
           f'<circle cx="0" cy="-1" r="3.5" fill="{BLUE}"/></g>')
add(f'<g opacity="0">{fade(HOME[0], CATCH + 0.6)}<g>{capsule}'
    f'<animateMotion path="{HOME_PATH}" keyPoints="0;0;1;1" keyTimes="0;{HOME[0] / T:.4f};{HOME[1] / T:.4f};1" '
    f'calcMode="spline" keySplines="0 0 1 1;.4 0 .6 1;0 0 1 1" dur="{T}s" repeatCount="indefinite"/></g></g>')
add(f'<g opacity="0">{fade(HOME[0] - 0.6, HOME[0] + 1.4)}' + text(ROVERS["c"][0] + 4, ROVERS["c"][1] - 108, "cape land", 15, ORANGE, 800, "middle", MONO) + '</g>')
card = [f'<rect x="352" y="250" width="234" height="182" rx="12" fill="{CARD}" stroke="{ORANGE}" stroke-width="1.5"/>',
        text(366, 274, "cape inspect rover/c", 13, ORANGE, 800, font=MONO),
        text(366, 291, "audit the landing before catch", 11, SUB)]
for k, (what, seen) in enumerate((("report.md", "warmup 2k is stable"), ("experiments", "exp-022 · 5 jobs"),
                                  ("budget", "70% used"), ("code diff", "+142 −30 · tests ok"))):
    y = 318 + k * 22
    card.append(f'<g opacity="0">{fade(INSPECT[0] + 0.5 + 0.45 * k, CATCH + 0.6, f=0.15)}'
                f'<circle cx="372" cy="{y - 4}" r="7" fill="{GREEN}"/>' + text(372, y, "✓", 10, "#0b1020", 900, "middle")
                + text(386, y, what, 11, TXT, 700, font=MONO) + text(472, y, seen, 11, SUB) + '</g>')
card.append(f'<g opacity="0">{fade(INSPECT[1] - 0.8, CATCH + 0.6, f=0.12)}<g transform="rotate(-4 469 406)">'
            f'<rect x="384" y="393" width="170" height="24" rx="6" fill="none" stroke="{GREEN}" stroke-width="2"/>'
            + text(469, 410, "APPROVED → cape catch", 12, GREEN, 800, "middle", MONO) + '</g>'
            + text(469, 428, "(or salvage: records only)", 10, SUB, 500, "middle") + '</g>')
add(f'<g opacity="0">{fade(INSPECT[0], CATCH + 0.6)}' + "".join(card) + '</g>')
# the human signs off
add(f'<g opacity="0">{fade(INSPECT[1] - 1.1, CATCH + 0.5)}<rect x="96" y="430" width="180" height="30" rx="15" fill="#f8fafc"/>'
    '<path d="M98,458 L84,470 L112,458 Z" fill="#f8fafc"/>' + text(186, 450, "Looks right. Catch it.", 13, "#0f172a", 600, "middle") + '</g>')
add(f'<circle cx="{PADX}" cy="648" r="7" fill="{ORANGE}" stroke="#fff" stroke-width="2" opacity="0">{fade(CATCH + 1.1, END)}</circle>')
add(f'<g opacity="0">{fade(CATCH + 1.1, END)}' + text(PADX + 14, 635, "merge rover/c", 12, ORANGE, 700, font=MONO) + '</g>')
add(f'<g opacity="0">{fade(CATCH + 0.2, CATCH + 1.2, f=0.1)}{move((CATCH + 0.2, (PADX, 440)), (CATCH + 1.2, (PADX, 626)))}{chip("code", BLUE, 52)}</g>')
add(f'<g opacity="0">{fade(CATCH + 0.4, CATCH + 1.5, f=0.1)}{move((CATCH + 0.4, (PADX, 440)), (CATCH + 1.5, (186, 268)))}{chip("findings", ORANGE, 76)}</g>')

# the assistant last, so it is in front of everything it carries or passes
add(PACKAGE_SVG)
add(ASSISTANT_SVG)

# ---------------------------------------------------------------- captions
add(f'<rect x="0" y="660" width="{W}" height="40" fill="#0a1020" opacity=".92"/>')
for i, (s, e, c) in enumerate(CAPTIONS):
    add(f'<g opacity="{1 if s <= 0 else 0}">{fade(s, e, f=0.25)}'
        f'<circle cx="40" cy="680" r="12" fill="{ORANGE if 3 <= i <= 7 else BLUE}"/>'
        + text(40, 685, str(i + 1), 13, "#0b1020", 800, "middle")
        + text(64, 686, c, 17, TXT, 500) + '</g>')
add('</g>')
add(f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="16" fill="none" stroke="#334155" stroke-width="2"/>')
add('</svg>')

Path(__file__).with_suffix(".svg").write_text("\n".join(o for o in out if o) + "\n")
print(f"wrote {Path(__file__).with_suffix('.svg')}  (rover C home at {HOME[0]:.1f}s, catch at {CATCH:.1f}s, "
      f"longest queue {max(i for j in JOBS for _, i in j['pos']) + 1})")
