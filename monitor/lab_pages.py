"""The lab view's pages — Orca-inspired multi-pane dark CLI workspace over monitor/lab.py (full-pane tab switching,
optimized for vertical/portrait secondary displays):

  /                                           JOB POOL (NEEDS YOU, cluster_instances, jobs, projects) + CLUSTERS inspector
  /project?name=<p>[&tab=exp|rovers][&doc=<rel>]
                                              project view: Experience Base, Rover Center (active + history), or doc
  /exp?project=<p>&id=<e>[&doc=<rel>]         experiment view: Overview & Jobs, or any record doc
  /record?project=<p>&path=<exps/...>         one record file, standalone inside the workspace shell
"""
from __future__ import annotations

import json
from urllib.parse import quote

from cape.members import rover as rover_mod

from . import lab, nav, trajectory, ui
from .ui import esc, insp_head, plural, section_head, status_glyph, status_token, status_tone

DETAIL_W = 72
ENDED_SHOWN = 8


def cut(s: str, limit: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= limit else s[:limit - 1] + "…"


def ago(seconds: float | None) -> str:
    if seconds is None:
        return "never"
    s = int(seconds)
    return f"{s}s ago" if s < 120 else f"{s // 60}m ago" if s < 7200 else f"{s // 3600}h ago"


def money(x: float, unit: str | None) -> str:
    return f"{x:g} {unit}" if unit else f"{x:g}"


def _clock(iso: str | None) -> str:
    t = trajectory.when(iso)
    return t.strftime("%m-%d %H:%M") if t else ""


def q(**kw) -> str:
    return "&".join(f"{k}={quote(str(v))}" for k, v in kw.items() if v is not None and v != "")


def project_href(name: str, **extra) -> str:
    return f"/project?{q(name=name, **extra)}"


def exp_href(project: str, exp_id: str, **extra) -> str:
    return f"/exp?{q(project=project, id=exp_id, **extra)}"


def rover_href(project: str, slug: str, **extra) -> str:
    return f"/rover?{q(project=project, slug=slug, **extra)}"


def record_href(project: str, rel: str) -> str:
    return f"/record?{q(project=project, path=rel)}"


def _count_tokens(d: dict) -> str:
    if not d:
        return "<span class='dim'>—</span>"
    items = sorted(d.items(), key=lambda kv: -kv[1])
    parts = []
    for k, n in items:
        tone = status_tone(k)
        parts.append(f"<span class='st st-{tone}'>{status_glyph(tone)} {n} {esc(k)}</span>")
    return "<span class='st-list'>" + "".join(parts) + "</span>"


def _lane_meter(info: dict) -> str:
    """Unicode block bar: ██░░░ 2/5  main 1 · rover 1  ([full] when full; — when lane absent)."""
    used, slots = info["used"], info["slots"]
    if not slots and not used:
        return "<span class='dim'>—</span>"
    full = slots > 0 and used >= slots
    warn = slots > 0 and not full and used / slots >= 0.8
    bar_w = min(slots, 12) if slots > 0 else min(used, 12)
    filled = bar_w if (not slots or used >= slots) else int(round(bar_w * used / slots))
    if used > 0 and filled == 0:
        filled = 1
    on_cls = "on-full" if full else ("on-warn" if warn else "on")
    bar_html = (f"<span class='lane-bar'>"
                f"<span class='{on_cls}'>{'█' * filled}</span>"
                f"<span class='off'>{'░' * max(bar_w - filled, 0)}</span></span>")
    full_tag = " <span class='t-bad'>[full]</span>" if full else ""
    m, r = info["mainline"], info["rover"]
    sub = f"<span class='lane-sub'>main {m} · rover {r}</span>"
    return f"<span class='lane'>{bar_html}<span>{used}/{slots}</span>{full_tag}{sub}</span>"


# ---------------------------------------------------------------- shared tables & doc viewer
def _jobs_table(jobs: list[dict], with_project: bool = True, with_exp: bool = True, with_run: bool = False,
                empty_text: str = "(none)") -> str:
    if not jobs:
        return f"<div class='empty'>{esc(empty_text)}</div>"
    heads = ["status", "cluster", "lane"]
    if with_project:
        heads.append("project")
    heads.append("owner")
    if with_exp:
        heads.append("experiment")
    heads.append("trial")
    if with_run:
        heads.append("run")
    heads += ["submitted", "ended", ("cost", True), "detail"]

    ths = [f"<th class='r'>{esc(h[0])}</th>" if isinstance(h, tuple) else f"<th>{esc(h)}</th>" for h in heads]
    trs = []
    for j in jobs:
        bad = j["status"] in ("failed", "lost")
        ln = lab.lane(j)
        ln_html = f"<span class='t-ok'>{esc(ln)}</span>" if ln == "free" else f"<span class='dim'>{esc(ln)}</span>"
        who_html = (f"<a href='{esc(rover_href(j['project'], j['rover']))}'>{esc(j['rover'])}</a>"
                    if j["rover"] else "<span class='dim'>mainline</span>")
        cells = [
            f"<td>{status_token(j['status'])}</td>",
            f"<td>{esc(j['cluster'])}</td>",
            f"<td>{ln_html}</td>",
        ]
        if with_project:
            cells.append(f"<td><a href='{esc(project_href(j['project']))}'>{esc(j['project'])}</a></td>")
        cells.append(f"<td>{who_html}</td>")
        if with_exp:
            cells.append(f"<td><a href='{esc(exp_href(j['project'], j['exp_id']))}'>{esc(j['exp_id'])}</a></td>")
        cells.append(f"<td>{esc(j['trial'])}</td>")
        if with_run:
            cells.append(f"<td>{esc(j['run_id'].rsplit('__', 1)[-1])}</td>")
        cost_str = money(j["cost"], j["cost_unit"]) if j["cost"] is not None else ""
        cost_html = esc(cost_str) if cost_str else "<span class='dim'>—</span>"
        detail_str = cut(j["detail"], DETAIL_W) if j["detail"] else ""
        detail_html = f"<span class='t-bad'>{esc(detail_str)}</span>" if (bad and detail_str) else esc(detail_str)
        cells += [
            f"<td class='num dim'>{esc(_clock(j['submitted_at']))}</td>",
            f"<td class='num dim'>{esc(_clock(j['ended_at']))}</td>",
            f"<td class='num r'>{cost_html}</td>",
            f"<td>{detail_html}</td>",
        ]
        trs.append("<tr>" + "".join(cells) + "</tr>")
    return (f"<div class='table-wrap'><table class='t'><thead><tr>{''.join(ths)}</tr></thead>"
            f"<tbody>{''.join(trs)}</tbody></table></div>")


def _record_doc_view(project: str, rel: str, back_url: str, back_label: str) -> str | None:
    got = lab.read_doc(project, rel)
    if got is None:
        return None
    source, text = got
    return (
        "<div class='doc-head'>"
        f"<span class='doc-title' title='{esc(source)}'>{esc(rel)}</span>"
        "<span class='doc-actions'>"
        f"<a href='{esc(back_url)}'>[← {esc(back_label)}]</a>"
        f"<a class='dim' href='{esc(record_href(project, rel))}'>[open page]</a>"
        "</span></div>"
        f"<pre class='doc-pre'>{esc(text)}</pre>"
    )


# ---------------------------------------------------------------- home page
def home(refresh: int | None = None, project_filter: str | None = None) -> str:
    snap = nav.snapshot()
    p, ps = snap["pool"], snap["projects"]

    active_jobs = [j for j in p["active"] if not project_filter or j["project"] == project_filter]
    ended_jobs = [j for j in p["ended"] if not project_filter or j["project"] == project_filter]

    job_projs = sorted({j["project"] for j in p["active"] + p["ended"]})
    tabs_html = ""
    if len(job_projs) > 1 or project_filter:
        chips = [f"<a class='ptab {'is-active' if not project_filter else ''}' href='/'>all projects</a>"]
        for jp in job_projs:
            short = jp.split("/")[-1]
            chips.append(
                f"<a class='ptab {'is-active' if project_filter == jp else ''}' "
                f"href='/?{q(project=jp)}'>{esc(short)}</a>"
            )
        tabs_html = f"<div class='pane-tabs-left'>{''.join(chips)}</div><div class='pane-tabs-right'></div>"

    parts = [section_head("JOB POOL", major=True)]

    # 1. NEEDS YOU
    if p["needs"]:
        rows = "".join(
            f"<div class='needs-row'><span class='t-bad'>[!]</span><span>{esc(n)}</span></div>" for n in p["needs"]
        )
        needs_body = f"<div class='needs-box'>{rows}</div>"
    else:
        needs_body = "<div class='needs-ok'>✓ nothing needs you now</div>"
    parts.append(
        "<section class='sec'>"
        f"{section_head('NEEDS YOU', 'the same list as cape tower', count=len(p['needs']))}"
        f"{needs_body}</section>"
    )

    # 2. CLUSTER INSTANCES (registered available clusters in cape-lab)
    insts = p.get("cluster_instances") or []
    ci_rows = []
    for ci in insts:
        cname = f"<span class='t-bad'>{esc(ci['name'])}</span>" if ci["problem"] else f"<b>{esc(ci['name'])}</b>"
        gpus_html = "".join(f"<span class='gpu-tag'>{esc(g)}</span>" for g in ci["gpus"]) if ci["gpus"] else "<span class='dim'>—</span>"
        slots_s = f"paid {ci['slots']}" + (f" · free {ci['free_slots']}" if ci["free_slots"] else "")
        rules_s = "<span class='t-ok'>✓</span>" if ci["has_rules"] else "<span class='dim'>—</span>"
        ci_rows.append(
            "<tr>"
            f"<td>{cname}</td>"
            f"<td class='dim'>{esc(ci['driver'])}</td>"
            f"<td style='min-width:140px'>{gpus_html}</td>"
            f"<td class='num'>{esc(slots_s)}</td>"
            f"<td class='num dim'>{esc(ci['cost_unit'] or '—')}</td>"
            f"<td class='num'>{rules_s}</td>"
            f"<td class='dim' style='font-size:11.5px'>{esc(ci['source'])}</td>"
            "</tr>"
        )
    ci_body = (
        "<div class='table-wrap'><table class='t'><thead><tr>"
        "<th>cluster</th><th>driver</th><th>GPUs</th><th>slots</th><th>cost unit</th><th>rules</th><th>source</th>"
        "</tr></thead><tbody>" + "".join(ci_rows) + "</tbody></table></div>"
    ) if ci_rows else "<div class='empty'>(no cluster configured)</div>"
    parts.append(
        "<section class='sec'>"
        f"{section_head('CLUSTER INSTANCES', 'the clusters cape knows', count=len(insts))}"
        f"{ci_body}</section>"
    )

    # 3. JOBS active & ended 24h
    parts.append(
        "<section class='sec'>"
        f"{section_head('JOBS running and waiting', count=len(active_jobs))}"
        f"{_jobs_table(active_jobs, empty_text='(none)')}</section>"
    )

    ended_tbl = _jobs_table(list(reversed(ended_jobs)), empty_text="(none)")
    if len(ended_jobs) > ENDED_SHOWN:
        parts.append(
            "<details class='fold'><summary>"
            "<div class='sec-head'>"
            f"<span class='sec-title plain'><span class='caret'></span>JOBS ended in the last 24 h "
            f"<span class='sec-count'>({len(ended_jobs)})</span></span>"
            "<span class='sec-rule'></span><span class='sec-note'>click to see all</span></div>"
            f"</summary><div class='fold-body'>{ended_tbl}</div></details>"
        )
    else:
        parts.append(
            "<section class='sec'>"
            f"{section_head('JOBS ended in the last 24 h', count=len(ended_jobs))}"
            f"{ended_tbl}</section>"
        )

    # 4. PROJECTS
    p_rows = []
    for x in ps:
        reg_html = "<span class='t-ok'>✓ registered</span>" if x["registered"] else "<span class='t-bad'>✗ not registered</span>"
        active_html = f"<span class='t-info'>{x['jobs_active']}</span>" if x["jobs_active"] else "<span class='dim'>0</span>"
        p_rows.append(
            "<tr>"
            f"<td><a style='font-weight:600' href='{esc(project_href(x['name']))}'>{esc(x['name'])}</a></td>"
            f"<td class='num'>{reg_html}</td>"
            f"<td>{_count_tokens(x['mainline'])}</td>"
            f"<td><a href='{esc(project_href(x['name'], tab='rovers'))}'>{_count_tokens(x['rovers'])}</a></td>"
            f"<td class='num r'>{active_html}</td>"
            f"<td class='num r dim'>{esc(_clock(x['last'])) or '—'}</td>"
            "</tr>"
        )
    p_body = (
        "<div class='table-wrap'><table class='t'><thead><tr>"
        "<th>project</th><th>registered</th><th>Experience Base</th><th>Rover Center</th>"
        "<th class='r'>running / waiting</th><th class='r'>last activity</th>"
        "</tr></thead><tbody>" + "".join(p_rows) + "</tbody></table></div>"
    ) if p_rows else "<div class='empty'>(none)</div>"
    parts.append(
        "<section class='sec'>"
        f"{section_head('PROJECTS', 'each has an Experience Base and a Rover Center; all share the Job Pool above', count=len(ps), major=True)}"
        f"{p_body}</section>"
    )

    # Right Inspector: CLUSTERS live lane usage cards
    cl_cards = []
    for c in p["clusters"]:
        cname = f"<span class='t-bad'>{esc(c['name'])}</span>" if c["problem"] else f"<b>{esc(c['name'])}</b>"
        wait_html = f"<span class='t-warn'>wait {c['pending']}</span>" if c["pending"] else "<span class='dim'>wait 0</span>"
        spend_html = f"<span class='dim'>24h {esc(money(c['spent_recent'], c['unit']))}</span>"
        prob_html = f"<div class='t-bad' style='font-size:11px'>{esc(cut(c['problem'], 60))}</div>" if c["problem"] else ""
        gpus_line = (f"<div style='margin-top:2px'>{''.join(f'<span class=gpu-tag>{esc(g)}</span>' for g in c.get('gpus') or [])}</div>"
                     if c.get("gpus") else "")
        cl_cards.append(
            "<div class='cl-card'>"
            f"<div class='cl-card-head'>{cname}<span class='num' style='font-size:11.5px'>{wait_html} · {spend_html}</span></div>"
            f"{prob_html}"
            f"<div class='cl-lane-row'><span class='cl-lane-lbl'>paid</span>{_lane_meter(c['lanes']['paid'])}</div>"
            f"<div class='cl-lane-row'><span class='cl-lane-lbl'>free</span>{_lane_meter(c['lanes']['free'])}</div>"
            f"{gpus_line}"
            "</div>"
        )
    inspector = (
        "<section class='insp-sec'>"
        f"{insp_head('CLUSTERS', len(p['clusters']))}"
        "<div class='dim' style='font-size:11px'>counted from the Job Pool's records; no cluster is contacted</div>"
        + ("".join(cl_cards) if cl_cards else "<div class='empty'>(none)</div>")
        + "</section>"
    )

    cur_path = f"/?{q(project=project_filter)}" if project_filter else "/"
    return ui.shell_page(
        "Cape Canaveral",
        "".join(parts),
        sidebar_html=nav.render_sidebar(snap, active={"kind": "lab"}),
        statusbar_html=nav.render_statusbar(snap, refresh=refresh, current_path=cur_path),
        inspector_html=inspector,
        tabs_html=tabs_html,
        refresh=refresh,
    )


# ---------------------------------------------------------------- rovers fleet view (two tables + ASCII orbit)
def _rover_rows(name: str, rovers: list[dict], flying_mode: bool) -> str:
    if not rovers:
        return "<div class='empty'>(no rover in flight)</div>" if flying_mode else "<div class='empty'>(none)</div>"
    trs = []
    for r in rovers:
        slug = r["slug"]
        log = trajectory.rover.wake_log(r["project"], slug)
        text = log.read_text(errors="replace") if log.exists() else ""
        heads = trajectory.HEAD_ANYWHERE.findall(text)
        turns = sum(1 for _, what in heads if not what.startswith("agent ended:"))
        spent, unit = trajectory._spent(r)
        brief = trajectory.rover_brief(r)

        doc_links = []
        if brief["report_doc"]:
            doc_links.append(f"<a href='{esc(rover_href(name, slug, doc=brief['report_doc']))}'>[report]</a>")
        if brief["journal_doc"]:
            doc_links.append(f"<a href='{esc(rover_href(name, slug, doc=brief['journal_doc']))}'>[journal]</a>")
        if brief["protocol_doc"]:
            doc_links.append(f"<a class='dim' href='{esc(rover_href(name, slug, doc=brief['protocol_doc']))}'>[protocol]</a>")
        links_line = f"<div class='cmd-links' style='font-size:11px'>{''.join(doc_links)}</div>" if doc_links else ""

        if flying_mode:
            tone = status_tone(r["activity"])
            dot_cls = "pulse-dot bad" if tone == "bad" else "pulse-dot"
            st_html = (f"<span class='st st-{tone}' style='display:inline-flex;align-items:center;gap:5px'>"
                       f"<span class='{dot_cls}'></span>{esc(r['activity'])}</span>")
        else:
            st_html = status_token(r["activity"])

        qa_parts = []
        if brief["goal"]:
            qa_parts.append(f"<div class='exp-q'><span class='dim'>mission </span>{esc(brief['goal'])}</div>")
        else:
            qa_parts.append("<div class='dim' style='font-size:11.5px'>(no goal in protocol.md)</div>")

        if flying_mode:
            if brief["error"]:
                qa_parts.append(f"<div class='exp-concl abandoned'><span class='exp-concl-tree'>└─ error</span>"
                                f"<span>{esc(cut(brief['error'], 140))}</span></div>")
        else:
            has_return = False
            if brief["return_reason"]:
                has_return = True
                qa_parts.append(
                    "<div class='exp-concl'><span class='exp-concl-tree'>└─ why back</span>"
                    f"<span>{esc(brief['return_reason'])}</span></div>"
                )
            if brief["answer"]:
                has_return = True
                qa_parts.append(
                    "<div class='exp-concl'><span class='exp-concl-tree'>└─ answer</span>"
                    f"<span>{esc(brief['answer'])}</span></div>"
                )
            if not has_return and brief["error"]:
                has_return = True
                qa_parts.append(
                    "<div class='exp-concl abandoned'><span class='exp-concl-tree'>└─ reason</span>"
                    f"<span>{esc(cut(brief['error'], 160))}</span></div>"
                )
            if not has_return:
                qa_parts.append("<div class='dim' style='font-size:11.5px'>└─ (no report yet)</div>")

        cost_line = f"{plural(turns, 'turn')} · {money(spent, unit)}"
        last_at = _clock(heads[-1][0] if heads else r.get("launched_at")) or "—"
        trs.append(
            "<tr>"
            f"<td><div class='exp-id-col'><a style='font-weight:600' href='{esc(rover_href(name, slug))}'>{esc(slug)}</a>"
            f"{links_line}</div></td>"
            f"<td>{st_html}<div class='dim num' style='font-size:11px'>{esc(last_at)}</div></td>"
            f"<td class='num r'>{esc(cost_line)}</td>"
            f"<td><div class='exp-qa'>{''.join(qa_parts)}</div></td>"
            "</tr>"
        )
    last_col = "mission" if flying_mode else "mission and why it came back"
    return (
        "<div class='table-wrap'><table class='t'><thead><tr>"
        f"<th>rover</th><th>status</th><th class='r'>turns / cost</th><th>{last_col}</th>"
        "</tr></thead><tbody>" + "".join(trs) + "</tbody></table></div>"
    )


def _orbit_banner(rovers: list[dict], flying: list[dict], history: list[dict]) -> str:
    landed = [r for r in history if r.get("status") == "landed"]
    landed_n = len(landed)
    total_spent = 0.0
    units = set()
    for r in rovers:
        sp, u = trajectory._spent(r)
        total_spent += sp
        if u:
            units.add(u)
    unit = next(iter(units)) if len(units) == 1 else ""
    spend_s = money(round(total_spent, 2), unit) if total_spent else "0"
    active_n = len(flying)
    fleet_payload = [
        {"slug": r["slug"], "status": "active", "tone": status_tone(r.get("activity"))}
        for r in flying
    ] + [
        {"slug": r["slug"], "status": "landed", "tone": "warn"}
        for r in landed
    ]
    fleet_json = json.dumps(fleet_payload, ensure_ascii=False)
    if active_n:
        mode_cls, mode_txt = "orbit-mode live", "LIVE TRACKING"
    elif landed_n:
        mode_cls, mode_txt = "orbit-mode dock", "AWAITING CATCH"
    else:
        mode_cls, mode_txt = "orbit-mode", "STANDBY ORBIT"
    act_badge = (f"<span class='orbit-stat t-info'><span class='pulse-dot'></span>in flight {active_n}</span>"
                 if active_n else "<span class='orbit-stat dim'>○ in flight 0</span>")
    land_badge = f"<span class='orbit-stat t-warn'>[!] to review {landed_n}</span>" if landed_n else ""
    return (
        "<div class='orbit-banner'>"
        "<div class='orbit-canvas-wrap'>"
        f"<canvas id='orbit-canvas' class='orbit-canvas' data-active='{active_n}' "
        f"data-fleet='{esc(fleet_json)}'></canvas></div>"
        "<div class='orbit-telemetry'>"
        "<div class='orbit-head-row'>"
        "<span class='orbit-title'>CAPE CANAVERAL · ROVER CENTER</span>"
        f"<span class='{mode_cls}'>{mode_txt}</span>"
        "</div>"
        "<div class='orbit-stats'>"
        f"{act_badge}{land_badge}"
        f"<span class='orbit-stat dim'>past {len(history)}</span>"
        f"<span class='orbit-stat dim'>total {len(rovers)}</span>"
        f"<span class='orbit-stat'>spent {esc(spend_s)}</span>"
        "</div>"
        "</div></div>"
    )


# ---------------------------------------------------------------- project page
def project_page(name: str, tab: str = "exp", doc: str | None = None,
                 refresh: int | None = None) -> str | None:
    pr = lab.project(name)
    if pr is None:
        return None
    tab = "rovers" if tab == "rovers" else "exp"

    doc_html = None
    if doc:
        doc_html = _record_doc_view(name, doc, project_href(name, tab=tab),
                                    "Rover Center" if tab == "rovers" else "Experience Base")
        if doc_html is None:
            return None

    # Center pane tabs: Experience Base | Rover Center | INDEX.md | LESSONS.md | ENV.md (+ active extra doc)
    left_tabs = [
        f"<a class='ptab {'is-active' if (not doc and tab == 'exp') else ''}' "
        f"href='{esc(project_href(name))}'>Experience Base ({len(pr['experiments'])})</a>",
        f"<a class='ptab {'is-active' if (not doc and tab == 'rovers') else ''}' "
        f"href='{esc(project_href(name, tab='rovers'))}'>Rover Center ({len(pr['rovers'])})</a>",
    ]
    for d in pr["docs"]:
        fname = d.split("/")[-1]
        left_tabs.append(
            f"<a class='ptab {'is-active' if doc == d else ''}' "
            f"href='{esc(project_href(name, doc=d))}'>{esc(fname)}</a>"
        )
    if doc and doc not in pr["docs"]:
        left_tabs.append(f"<span class='ptab is-active'>{esc(doc.split('/')[-1])}</span>")
    tabs_html = f"<div class='pane-tabs-left'>{''.join(left_tabs)}</div><div class='pane-tabs-right'></div>"

    problem_html = f"<div class='note-line'>{esc(pr['problem'])}</div>" if pr["problem"] else ""

    if doc_html is not None:
        main_html = problem_html + doc_html
    elif tab == "rovers":
        flying = [r for r in pr["rovers"] if r.get("status") == rover_mod.ACTIVE]
        history = [r for r in pr["rovers"] if r.get("status") != rover_mod.ACTIVE]
        history.sort(key=lambda r: r.get("status") != "landed")     # landed awaiting catch/salvage on top
        banner = _orbit_banner(pr["rovers"], flying, history)
        flying_sec = (
            "<section class='sec'>"
            f"{section_head('ROVERS IN FLIGHT', 'click a slug to see its trajectory', count=len(flying))}"
            f"{_rover_rows(name, flying, flying_mode=True)}</section>"
        )
        history_sec = (
            "<section class='sec'>"
            f"{section_head('PAST ROVERS', 'missions from protocol.md; answers and reasons from report.md', count=len(history))}"
            f"{_rover_rows(name, history, flying_mode=False)}</section>"
        )
        main_html = problem_html + banner + flying_sec + history_sec
    else:
        exps = pr["experiments"]
        e_rows = []
        for e in reversed(exps):
            cost_str = money(e["cost"], e["unit"]) if e["jobs"] else "—"
            jobs_str = f"{e['ended']}/{e['jobs']}"
            sub_links = []
            if e.get("archived_at"):
                sub_links.append("<span class='t-warn'>[archived]</span>")
            if e.get("conclusion_doc"):
                sub_links.append(
                    f"<a class='dim' href='{esc(project_href(name, doc=e['conclusion_doc']))}'>[conclusion.md]</a>"
                )
            sub_line = f"<div class='cmd-links' style='font-size:11px'>{''.join(sub_links)}</div>" if sub_links else ""

            qa_parts = []
            if e.get("question"):
                qa_parts.append(f"<div class='exp-q'><span class='dim'>Q </span>{esc(e['question'])}</div>")
            if e.get("summary"):
                qa_parts.append(
                    "<div class='exp-concl'><span class='exp-concl-tree'>└─ conclusion</span>"
                    f"<span>{esc(e['summary'])}</span></div>"
                )
            elif e.get("status") == "abandoned" and e.get("abandoned_reason"):
                qa_parts.append(
                    "<div class='exp-concl abandoned'><span class='exp-concl-tree'>└─ abandoned</span>"
                    f"<span>{esc(e['abandoned_reason'])}</span></div>"
                )
            else:
                qa_parts.append("<div class='dim' style='font-size:11.5px'>└─ (no conclusion yet)</div>")

            e_rows.append(
                "<tr>"
                f"<td><div class='exp-id-col'><a href='{esc(exp_href(name, e['exp_id']))}'>"
                f"{esc(e['exp_id'])}</a>{sub_line}</div></td>"
                f"<td>{status_token(e['status'])}</td>"
                f"<td class='num r'>{esc(jobs_str)}</td>"
                f"<td class='num r'>{esc(cost_str)}</td>"
                f"<td><div class='exp-qa'>{''.join(qa_parts)}</div></td>"
                "</tr>"
            )
        e_body = (
            "<div class='table-wrap'><table class='t'><thead><tr>"
            "<th>experiment</th><th>status</th><th class='r'>jobs</th><th class='r'>cost</th><th>question and conclusion</th>"
            "</tr></thead><tbody>" + "".join(e_rows) + "</tbody></table></div>"
        ) if e_rows else "<div class='empty'>(none)</div>"
        main_html = (
            problem_html
            + "<section class='sec'>"
            + f"{section_head('Experience Base', 'conclusions from the summary in experiment.yaml; only jobs in the Job Pool are counted', count=len(exps))}"
            + f"{e_body}</section>"
        )

    # Right Inspector: project metadata + docs tree
    reg_html = "<span class='t-ok'>✓ registered</span>" if pr["registered"] else "<span class='t-bad'>✗ not registered</span>"
    doc_tree_rows = []
    for i, d in enumerate(pr["docs"]):
        stem = "└─ " if i == len(pr["docs"]) - 1 else "├─ "
        fname = d.split("/")[-1]
        cls = "t-warn" if doc == d else ""
        doc_tree_rows.append(
            f"<div class='tree-row'><span class='tree-stem'>{stem}</span>"
            f"<a class='{cls}' href='{esc(project_href(name, doc=d))}'>{esc(fname)}</a></div>"
        )
    inspector = (
        "<section class='insp-sec'>"
        f"{insp_head('PROJECT')}"
        "<div class='insp-kv'>"
        f"<span class='insp-k'>status</span><span class='insp-v'>{reg_html}</span>"
        f"<span class='insp-k'>main</span><span class='insp-v'>{esc(pr['main_branch'] or '?')}</span>"
        f"<span class='insp-k'>cluster</span><span class='insp-v'>{esc(pr['default_cluster'] or '?')}</span>"
        f"<span class='insp-k'>root</span><span class='insp-v dim'>{esc(pr['root'])}</span>"
        "</div></section>"
        "<section class='insp-sec'>"
        f"{insp_head('KNOWLEDGE DOCS', len(pr['docs']))}"
        f"<div class='tree'>{''.join(doc_tree_rows) if doc_tree_rows else '<div class=empty>(none)</div>'}</div>"
        "</section>"
    )

    snap = nav.snapshot()
    cur_path = project_href(name, tab=tab, doc=doc or "")
    crumbs = [(name, project_href(name)), (doc.split("/")[-1], None)] if doc else (
        [(name, project_href(name)), ("Rover Center", None)] if tab == "rovers" else [(name, None)]
    )
    return ui.shell_page(
        name,
        main_html,
        sidebar_html=nav.render_sidebar(snap, active={"kind": "project", "project": name, "tab": tab}),
        statusbar_html=nav.render_statusbar(snap, refresh=refresh, current_path=cur_path),
        inspector_html=inspector,
        tabs_html=tabs_html,
        crumbs=crumbs,
        refresh=refresh,
    )


def record_tree(project: str, e: dict, doc_base: str | None = None, cur_doc: str | None = None) -> str:
    """The experiment's records as a box-drawing tree: top files, then one branch per trial."""
    top, trials = [], {}
    for d in e["docs"]:
        rel = d[len(e["dir"]) + 1:]
        parts = rel.split("/")
        if len(parts) >= 3 and parts[0] == "trials":
            shown = "/".join(["…__" + parts[2].rsplit("__", 1)[-1] if "__" in parts[2] else parts[2]] + parts[3:])
            trials.setdefault(parts[1], []).append((shown, d))
        else:
            top.append((rel, d))
    if not top and not trials:
        return "<div class='empty'>(none)</div>"

    def a(shown: str, d: str) -> str:
        href = f"{doc_base}&doc={quote(d)}" if doc_base else record_href(project, d)
        cls = " class='t-warn'" if cur_doc == d else ""
        return f"<a{cls} href='{esc(href)}'>{esc(shown)}</a>"

    rows = []
    total_top = len(top) + (1 if trials else 0)
    for i, (shown, d) in enumerate(top):
        stem = "└─ " if (i == total_top - 1) else "├─ "
        rows.append(f"<div class='tree-row'><span class='tree-stem'>{stem}</span>{a(shown, d)}</div>")
    if trials:
        rows.append("<div class='tree-row'><span class='tree-stem'>└─ </span><span class='dim'>trials/</span></div>")
        names = sorted(trials)
        for i, t in enumerate(names):
            stem = "   └─ " if i == len(names) - 1 else "   ├─ "
            links = "  ".join(a(shown, d) for shown, d in trials[t])
            rows.append(f"<div class='tree-row'><span class='tree-stem'>{stem}</span>"
                        f"<span class='dim'>{esc(t)}/</span>  {links}</div>")
    return f"<div class='tree'>{''.join(rows)}</div>"


def exp_page(project: str, exp_id: str, doc: str | None = None, refresh: int | None = None) -> str | None:
    e = lab.experiment(project, exp_id)
    if e is None:
        return None

    base_url = exp_href(project, exp_id)
    doc_html = None
    if doc:
        doc_html = _record_doc_view(project, doc, base_url, "Overview & Jobs")
        if doc_html is None:
            return None

    st = e["fields"].get("status")
    concl_doc = next((d for d in e["docs"] if d == f"{e['dir']}/conclusion.md"), None)
    plan_doc = next((d for d in e["docs"] if d == f"{e['dir']}/plan.md"), None)
    anal_doc = next((d for d in e["docs"] if d == f"{e['dir']}/analysis.md"), None)
    tab_docs = [x for x in (plan_doc, anal_doc, concl_doc) if x]

    left_tabs = [f"<a class='ptab {'is-active' if not doc else ''}' href='{esc(base_url)}'>Overview &amp; Jobs</a>"]
    for label, d in (("plan.md", plan_doc), ("analysis.md", anal_doc), ("conclusion.md", concl_doc)):
        if d:
            left_tabs.append(
                f"<a class='ptab {'is-active' if doc == d else ''}' "
                f"href='{esc(exp_href(project, exp_id, doc=d))}'>{esc(label)}</a>"
            )
    if doc and doc not in tab_docs:
        left_tabs.append(f"<span class='ptab is-active'>{esc(doc.split('/')[-1])}</span>")
    right_tabs = (f"<a class='ptab' href='{esc(rover_href(project, e['rover']))}'>rover: {esc(e['rover'])}</a>"
                  if e["rover"] else "")
    tabs_html = f"<div class='pane-tabs-left'>{''.join(left_tabs)}</div><div class='pane-tabs-right'>{right_tabs}</div>"

    if doc_html is not None:
        main_html = doc_html
    else:
        concl_html = ""
        if e["fields"].get("summary"):
            concl_html = (
                "<div class='hero-concl'>"
                "<span class='t-ok' style='font-size:11.5px;font-weight:700'>Conclusion</span>"
                f"<span>{esc(e['fields']['summary'])}</span></div>"
            )
        elif st == "abandoned" and e["fields"].get("abandoned_reason"):
            concl_html = (
                "<div class='hero-concl abandoned'>"
                "<span class='t-warn' style='font-size:11.5px;font-weight:700'>Why it was abandoned</span>"
                f"<span>{esc(e['fields']['abandoned_reason'])}</span></div>"
            )

        q_html = (f"<div class='exp-q'><span class='dim'>Q </span>{esc(e['fields']['question'])}</div>"
                  if e["fields"].get("question") else "")
        head = (
            "<section class='meta-head'>"
            "<div class='meta-title-row'>"
            f"<h1 class='meta-title'><span>{esc(exp_id)}</span>{status_token(st) if st else ''}</h1>"
            "</div>"
            f"{q_html}{concl_html}</section>"
        )

        jobs_sec = (
            "<section class='sec'>"
            f"{section_head('JOBS', 'sorted by trial', count=len(e['jobs']))}"
            f"{_jobs_table(e['jobs'], with_project=False, with_exp=False, with_run=True, empty_text='(none)')}"
            "</section>"
        )
        main_html = head + jobs_sec

    rec_sec = (
        "<section class='insp-sec'>"
        f"{insp_head('RECORDS', len(e['docs']))}"
        f"{record_tree(project, e, doc_base=base_url, cur_doc=doc)}</section>"
    )

    f_rows = "".join(
        f"<span class='insp-k'>{esc(k)}</span>"
        f"<span class='insp-v'>{esc(v if not isinstance(v, (list, dict)) else str(v))}</span>"
        for k, v in e["fields"].items()
    )
    yaml_sec = (
        "<section class='insp-sec'>"
        f"{insp_head('experiment.yaml')}"
        f"<div class='insp-kv'>{f_rows}</div>"
        "<div class='insp-kv' style='margin-top:4px;padding-top:4px;border-top:1px solid var(--border-soft)'>"
        f"<span class='insp-k'>dir</span><span class='insp-v dim'>{esc(e['dir'])}</span>"
        f"<span class='insp-k'>root</span><span class='insp-v dim'>{esc(e['checkout'])}</span>"
        "</div></section>"
    )

    dirs = [(j["run_id"], j["run_dir"]) for j in e["jobs"] if j["run_dir"]]
    dirs_sec = ""
    if dirs:
        items = "".join(
            f"<div><div>{esc(rid)}</div><div class='dim' style='padding-left:1ch;word-break:break-all'>{esc(d)}</div></div>"
            for rid, d in dirs
        )
        dirs_sec = (
            "<details class='fold'><summary class='insp-head'>"
            f"<span class='caret'></span><span>run directories ({len(dirs)})</span><span class='sec-rule'></span></summary>"
            f"<div class='fold-body rundir-list'>{items}</div></details>"
        )

    snap = nav.snapshot()
    cur_path = exp_href(project, exp_id, doc=doc or "")
    crumbs = ([(project, project_href(project)), (exp_id, base_url), (doc.split("/")[-1], None)]
              if doc else [(project, project_href(project)), (exp_id, None)])
    return ui.shell_page(
        exp_id,
        main_html,
        sidebar_html=nav.render_sidebar(snap, active={"kind": "exp", "project": project, "slug": e["rover"]}),
        statusbar_html=nav.render_statusbar(snap, refresh=refresh, current_path=cur_path),
        inspector_html=rec_sec + yaml_sec + dirs_sec,
        tabs_html=tabs_html,
        crumbs=crumbs,
        right_html=status_token(st) if st else "",
        refresh=refresh,
    )


def record_page(project: str, rel: str) -> str | None:
    got = lab.read_doc(project, rel)
    if got is None:
        return None
    source, text = got
    fname = rel.split("/")[-1]
    body = (
        "<section class='sec'>"
        f"{section_head(fname, source)}"
        f"<pre class='doc-pre'>{esc(text)}</pre></section>"
    )
    snap = nav.snapshot()
    return ui.shell_page(
        fname,
        body,
        sidebar_html=nav.render_sidebar(snap, active={"kind": "record", "project": project}),
        statusbar_html=nav.render_statusbar(snap, current_path=record_href(project, rel)),
        crumbs=[(project, project_href(project)), (rel, None)],
    )
