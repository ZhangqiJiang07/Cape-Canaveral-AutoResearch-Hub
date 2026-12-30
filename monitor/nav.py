"""Persistent left sidebar (NEEDS YOU, LAB, PROJECTS -> Experience Base + Rover Center + active rovers with blue
breathing dot) and bottom status bar (cluster slots, tick, notify), shared read-only by every monitor page."""
from __future__ import annotations

from urllib.parse import quote

from cape.lab_infra import job_pool
from cape.members import rover as rover_mod

from . import lab, trajectory
from .ui import esc, status_tone


def _q(**kw) -> str:
    return "&".join(f"{k}={quote(str(v))}" for k, v in kw.items())


def _ago(seconds: float | None) -> str:
    if seconds is None:
        return "never"
    s = max(0, int(seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m"
    if s < 86400:
        return f"{s // 3600}h"
    return f"{s // 86400}d"


def _rel_time(iso: str | None, now) -> str:
    t = trajectory.when(iso)
    if not t:
        return ""
    return _ago((now - t).total_seconds())


def _short_activity(act: str) -> str:
    s = act.lower()
    if "running" in s:
        return "run"
    if "starting" in s or "spawning" in s:
        return "start"
    if "waiting" in s:
        return "wait"
    if "left" in s or "orphaned" in s:
        return "orphan"
    if "interrupted" in s:
        return "intr"
    return act


def _mini_bar(used: int, slots: int) -> str:
    if not slots and not used:
        return ""
    w = min(slots, 6) if slots > 0 else min(used, 6)
    filled = w if (not slots or used >= slots) else int(round(w * used / slots))
    if used > 0 and filled == 0:
        filled = 1
    full = slots > 0 and used >= slots
    warn = slots > 0 and not full and used / slots >= 0.8
    cls = "on-full" if full else ("on-warn" if warn else "on")
    return (f"<span class='lane-bar'><span class='{cls}'>{'█' * filled}</span>"
            f"<span class='off'>{'░' * max(w - filled, 0)}</span></span>{used}/{slots}")


def snapshot(pool_data: dict | None = None, projects_data: list[dict] | None = None) -> dict:
    """Read-only lab snapshot for the global chrome (left sidebar + bottom status bar)."""
    jobs = job_pool.jobs(readonly=True) if (pool_data is None or projects_data is None) else None
    p = lab.pool(jobs=jobs) if pool_data is None else pool_data
    ps = lab.projects(jobs=jobs) if projects_data is None else projects_data
    by_proj: dict[str, list[dict]] = {}
    for r in trajectory.rovers():
        act = trajectory.activity(r)
        by_proj.setdefault(r["project"], []).append({
            "project": r["project"],
            "slug": r["slug"],
            "status": r.get("status") or "?",
            "activity": act,
            "active": r.get("status") == rover_mod.ACTIVE,
            "at": r.get("last_woken_at") or r.get("landed_at") or r.get("launched_at"),
        })
    return {"pool": p, "projects": ps, "rovers": by_proj, "now": lab.now()}


def render_sidebar(snap: dict, active: dict | None = None) -> str:
    """Orca-inspired left sidebar: filter box, NEEDS YOU, Lab entry, Projects -> Experience Base + Rover Center."""
    active = active or {}
    cur_kind = active.get("kind")
    cur_proj = active.get("project")
    cur_slug = active.get("slug")
    cur_tab = active.get("tab")
    p = snap["pool"]
    now = snap["now"]

    # 1. Search filter
    filter_html = (
        "<div class='nav-search'>"
        "<input id='nav-filter' type='search' placeholder='/ filter projects &amp; rovers' "
        "aria-label='Filter projects and rovers' autocomplete='off'>"
        "</div>"
    )

    # 2. NEEDS YOU
    needs = p["needs"]
    if needs:
        items = "".join(
            f"<a class='nav-need-item' href='/' title='{esc(n)}'>{esc(n)}</a>" for n in needs[:4]
        )
        more = f"<div class='nav-need-more'>+{len(needs) - 4} more…</div>" if len(needs) > 4 else ""
        needs_html = (
            "<div class='nav-needs has-needs'>"
            f"<a class='nav-needs-head' href='/'><span class='t-bad'>[!] NEEDS YOU</span>"
            f"<span class='nav-badge bad'>{len(needs)}</span></a>"
            f"<div class='nav-needs-list'>{items}{more}</div></div>"
        )
    else:
        needs_html = (
            "<div class='nav-needs'>"
            "<a class='nav-needs-head dim' href='/'><span class='t-ok'>✓</span> NEEDS YOU"
            "<span class='nav-meta'>0</span></a></div>"
        )

    # 3. LAB overview entry
    lab_cls = "nav-row is-active" if cur_kind == "lab" else "nav-row"
    act_jobs = len(p["active"])
    jobs_badge = f"<span class='nav-badge info'>● {act_jobs}</span>" if act_jobs else "<span class='nav-meta'>0</span>"
    lab_html = (
        "<div class='nav-sec'>"
        "<div class='nav-sec-title'>LAB</div>"
        f"<a class='{lab_cls}' href='/' data-nav-item data-search='lab job pool jobs clusters'>"
        "<span class='nav-glyph t-info'>◈</span><span class='nav-label'>Job Pool &amp; Jobs</span>"
        f"{jobs_badge}</a></div>"
    )

    # 4. PROJECTS tree: Experience Base + Rover Center + currently active rovers (blue breathing dot)
    proj_blocks = []
    for pr in snap["projects"]:
        name = pr["name"]
        short_name = name.split("/")[-1]
        rs = snap["rovers"].get(name, [])
        flying = [r for r in rs if r["active"]]
        exp_total = sum(pr["mainline"].values())

        # Experience Base row
        wiki_active = (cur_proj == name and ((cur_kind == "project" and cur_tab != "rovers")
                                             or cur_kind in ("exp", "record")))
        wiki_cls = "nav-row nav-leaf is-active" if wiki_active else "nav-row nav-leaf"
        wiki_meta = f"{exp_total} exp" if exp_total else "0 exp"
        wiki_href = f"/project?{_q(name=name)}"
        wiki_row = (
            f"<a class='{wiki_cls}' href='{esc(wiki_href)}' data-nav-item "
            f"data-search='{esc((name + ' experience base wiki mainline').lower())}'>"
            "<span class='nav-stem'>├─</span>"
            "<span class='nav-glyph dim'>◇</span>"
            "<span class='nav-label'>Experience Base</span>"
            f"<span class='nav-meta'>{esc(wiki_meta)}</span></a>"
        )

        # Rover Center row
        rv_active = (cur_proj == name and cur_kind == "project" and cur_tab == "rovers")
        rv_cls = "nav-row nav-leaf is-active" if rv_active else "nav-row nav-leaf"
        rv_href = f"/project?{_q(name=name, tab='rovers')}"
        rv_meta = f"{len(flying)}/{len(rs)}" if flying else f"{len(rs)}"
        rv_meta_cls = "nav-badge info" if flying else "nav-meta"
        rv_row = (
            f"<a class='{rv_cls}' href='{esc(rv_href)}' data-nav-item "
            f"data-search='{esc((name + ' rover center rovers').lower())}'>"
            "<span class='nav-stem'>└─</span>"
            "<span class='nav-glyph dim'>◎</span>"
            "<span class='nav-label'>Rover Center</span>"
            f"<span class='{rv_meta_cls}'>{esc(rv_meta)}</span></a>"
        )

        # Only currently flying/active rovers under Rovers, with blue breathing dot
        f_rows = []
        for idx, r in enumerate(flying):
            is_cur = (cur_proj == name and cur_slug == r["slug"])
            cls = "nav-row nav-leaf nav-active-rover is-active" if is_cur else "nav-row nav-leaf nav-active-rover"
            tone = status_tone(r["activity"])
            dot_cls = "pulse-dot bad" if tone == "bad" else "pulse-dot"
            stem = "└─" if idx == len(flying) - 1 else "├─"
            age = _rel_time(r["at"], now)
            tag = _short_activity(r["activity"])
            meta = f"{tag} {age}".strip()
            href = f"/rover?{_q(project=name, slug=r['slug'])}"
            f_rows.append(
                f"<a class='{cls}' href='{esc(href)}' data-nav-item "
                f"data-search='{esc((name + ' ' + r['slug'] + ' ' + r['activity']).lower())}' "
                f"title='{esc(r['slug'] + ' · ' + r['activity'])}'>"
                f"<span class='nav-stem'>{stem}</span>"
                f"<span class='{dot_cls}' aria-label='running'></span>"
                f"<span class='nav-label'>{esc(r['slug'])}</span>"
                f"<span class='nav-meta st-{tone}'>{esc(meta)}</span></a>"
            )
        flying_wrap = f"<div class='nav-rover-children'>{''.join(f_rows)}</div>" if f_rows else ""

        unreg = " <span class='t-bad' title='not registered'>[!]</span>" if not pr["registered"] else ""
        active_dot = f"<span class='nav-badge info'>{pr['jobs_active']}</span>" if pr["jobs_active"] else ""
        proj_blocks.append(
            f"<details class='nav-proj' open data-nav-group data-search='{esc(name.lower())}'>"
            "<summary class='nav-proj-sum'>"
            "<span class='caret'></span>"
            f"<span class='nav-proj-name' title='{esc(name)}'>{esc(short_name)}{unreg}</span>"
            f"{active_dot}</summary>"
            f"<div class='nav-proj-body'>{wiki_row}{rv_row}{flying_wrap}</div></details>"
        )

    projs_html = (
        "<div class='nav-sec'>"
        f"<div class='nav-sec-title'>PROJECTS <span class='dim'>({len(snap['projects'])})</span></div>"
        + ("".join(proj_blocks) if proj_blocks else "<div class='empty' style='padding:4px 8px'>(none)</div>")
        + "</div>"
    )
    return filter_html + needs_html + lab_html + projs_html


def render_statusbar(snap: dict, refresh: int | None = None, current_path: str = "/") -> str:
    """Slim ~26px Orca-style bottom status bar: compact cluster slot meters on left, tick/notify/time on right."""
    p = snap["pool"]
    cl_parts = []
    for c in p["clusters"]:
        paid = c["lanes"]["paid"]
        free = c["lanes"]["free"]
        segs = []
        if paid["slots"] or paid["used"]:
            segs.append(f"<span class='dim'>p</span> {_mini_bar(paid['used'], paid['slots'])}")
        if free["slots"] or free["used"]:
            segs.append(f"<span class='t-ok'>f</span> {_mini_bar(free['used'], free['slots'])}")
        if c["pending"]:
            segs.append(f"<span class='t-warn'>wait {c['pending']}</span>")
        name_cls = "t-bad" if c["problem"] else "sb-cname"
        cl_parts.append(f"<a class='sb-cl' href='/'><span class='{name_cls}'>{esc(c['name'])}</span> {' '.join(segs)}</a>")
    left = "".join(cl_parts) if cl_parts else "<span class='dim'>no clusters</span>"

    tick_str = f"{_ago(p['tick_age_s'])} ago" if p["tick_age_s"] is not None else "never"
    tick_cls = "t-warn" if (p["tick_age_s"] is not None and p["tick_age_s"] > 600) else ""
    now_str = snap["now"].strftime("%H:%M:%S")
    if refresh:
        rf_html = f"<a class='t-warn' href='{esc(current_path)}'>↻ {refresh}s [stop]</a>"
    else:
        sep = "&" if "?" in current_path else "?"
        rf_html = f"<a href='{esc(current_path + sep + 'refresh=30')}'>↻ 30s</a>"
    right = (
        f"<span class='{tick_cls}'>tick {esc(tick_str)}</span>"
        "<span class='sb-sep'>·</span>"
        f"<span>notify {esc(p['sender'] or 'off')}</span>"
        "<span class='sb-sep'>·</span>"
        f"<span class='num'>{esc(now_str)}</span>"
        "<span class='sb-sep'>·</span>"
        f"{rf_html}"
    )
    return f"<div class='sb-left'>{left}</div><div class='sb-right'>{right}</div>"
