"""`cape tower`: one screen of tables: what needs you (the same facts notifications are sent for,
cape/members/mainline/notify), the jobs by experiment, the rovers that are not yet caught or salvaged."""
from __future__ import annotations

from cape.lab_infra import job_pool
from cape.members import rover
from cape.lab_infra.clusters.interface import ACTIVE, ENDED
from cape.members.mainline.notify import _age_h

SEP, RULE = " │ ", "─┼─"
MIN_COLUMN, MIN_LAST = 12, 24
JOB_ORDER = ("running", "queued", job_pool.PENDING, *ENDED)


def _fold(text: str, width: int) -> list[str]:
    """The lines of a cell: broken at spaces, and inside a longer word after a / _ or -. A \\n starts a new line."""
    out = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            if line and len(line) + 1 + len(word) <= width:
                line += " " + word
                continue
            if line:
                out.append(line)
            while len(word) > width:
                cut = max(word.rfind(c, 0, width) for c in "/_-") + 1 or width
                out.append(word[:cut])
                word = word[cut:]
            line = word
        out.append(line)
    return out


def table(head: list[str], rows: list[list[str]], width: int | None = None) -> list[str]:
    """The lines of a table. With a width, columns are narrowed until it fits and their cells
    folded: the last one first (it holds prose), then the widest (names, better left whole to copy)."""
    widths = [max(len(line) for r in [head, *rows] for line in r[i].split("\n")) for i in range(len(head))]
    room = width - len(SEP) * (len(head) - 1) if width else None
    while room and sum(widths) > room and max(widths) > MIN_COLUMN:
        widths[-1 if widths[-1] > MIN_LAST else widths.index(max(widths))] -= 1
    folded = [[_fold(c, w) for c, w in zip(r, widths)] for r in rows]
    rule = RULE.join("─" * w for w in widths)
    out = [SEP.join(h.ljust(w) for h, w in zip(head, widths)).rstrip(), rule]
    tall = any(len(c) > 1 for r in folded for c in r)            # then a rule between rows keeps them apart
    for n, r in enumerate(folded):
        if tall and n:
            out.append(rule)
        for i in range(max(len(c) for c in r)):
            out.append(SEP.join((c[i] if i < len(c) else "").ljust(w) for c, w in zip(r, widths)).rstrip())
    return out


def _ago(iso: str | None) -> str:
    h = _age_h(iso)
    if h is None:
        return ""
    return f"{h * 60:.0f} min ago" if h < 1 else f"{h:.0f} h ago" if h < 48 else f"{h / 24:.0f} days ago"


def _jobs(jobs: list, rovers: list, width: int | None) -> list[str]:
    """One row per experiment, member and cluster; the single jobs are in `cape jobs`."""
    done_with = {(r["project"], r["slug"]) for r in rovers if r.get("status") in ("caught", "salvaged", "aborted")}
    groups, past = {}, 0
    for j in jobs:
        live = j["status"] in (*ACTIVE, job_pool.PENDING)
        if not live and not (j["ended_at"] and (_age_h(j["ended_at"]) or 0) < 24):
            continue
        if not live and j["rover"] and (j["project"], j["rover"]) in done_with:
            past += 1
            continue
        counts = groups.setdefault((j["project"], j["exp_id"], j["rover"] or "mainline", j["cluster"]), {})
        counts[j["status"]] = counts.get(j["status"], 0) + 1
    rows = [[exp, who, cluster, ", ".join(f"{c[s]} {s}" for s in JOB_ORDER if s in c)]
            for (_, exp, who, cluster), c in groups.items()]
    out = table(["EXPERIMENT", "BY", "CLUSTER", "JOBS"], rows, width) + ["", "Each job: cape jobs"] if rows else []
    if past:
        out.append(f"{past} jobs of rovers already caught, salvaged or aborted ended in the last 24 h (cape inspect)")
    return out or ["(none)"]


def _rover_row(r: dict, jobs: list) -> list[str]:
    status, now = r.get("status", "?"), ""
    if status == rover.ACTIVE:
        mine = sum(1 for j in jobs if (j["project"], j["rover"]) == (r["project"], r["slug"])
                   and j["status"] in (*ACTIVE, job_pool.PENDING))
        if rover.thread_busy(r["project"], r["slug"]):
            now = "thread running"
        elif rover.agent_alive(r):
            now = f"agent running (pid {r['turn']['pid']})"
        else:
            now = f"waiting for {mine} job{'s' if mine > 1 else ''}" if mine else "idle"
    since = r.get("launched_at" if status == rover.ACTIVE else f"{status}_at")
    return [f"{r['slug']}\n{r['project']}", status, _ago(since), now]


def _rovers(rovers: list, jobs: list, width: int | None) -> list[str]:
    home = [r for r in rovers if r.get("status") in ("caught", "salvaged")]
    out = sorted((r for r in rovers if r not in home), key=lambda r: r.get("status") != rover.ACTIVE)
    lines = []
    if out:
        head, rows = ["ROVER", "STATUS", "SINCE", "NOW"], [_rover_row(r, jobs) for r in out]
        if not any(row[-1] for row in rows):                     # no rover is flying: nothing to say about now
            head, rows = head[:-1], [row[:-1] for row in rows]
        lines = table(head, rows, width)
    if home:
        n = {s: sum(1 for r in home if r["status"] == s) for s in ("caught", "salvaged")}
        lines += [""] * bool(lines) + ["Already home: " + ", ".join(f"{c} {s}" for s, c in n.items() if c)]
    return lines or ["(none)"]


def render(width: int | None = None) -> str:
    """width: the terminal's, to fold the tables into it; None (a pipe, an agent) keeps each fact on one line."""
    from cape.members.mainline import notify
    jobs, rovers = job_pool.jobs(), rover.all_rovers()
    needs = [[n["what"] + (f"\n{n['project']}" if n["project"] else ""), n["say"]] for n in notify.needs()]
    return "\n".join([
        f"NEEDS YOU ({len(needs)})", "", *(table(["WHAT", "WHY, AND WHAT TO DO"], needs, width) if needs else ["(nothing)"]),
        "", "", "JOBS (now, and ended in the last 24 h)", "", *_jobs(jobs, rovers, width),
        "", "", "ROVERS", "", *_rovers(rovers, jobs, width)])
