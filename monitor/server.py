"""The monitor's pages and HTTP server — Orca-inspired multi-pane dark CLI workspace (full-pane tab switching,
optimized for vertical/portrait secondary displays), served read-only on 127.0.0.1:

  /  /project  /exp  /record                   the lab view: monitor/lab_pages.py
  /rover?project=<p>&slug=<s>[&view=key|all][&tab=traj|outline][&doc=<rel>]
                                               rover workbench: trajectory / outline / docs as full-pane tabs + inspector
  /journal?project=<p>&slug=<s>                the rover's journal.md, as it is
  /doc?project=<p>&slug=<s>&path=<rel>         read-only view of this rover's own docs (rovers/<slug>/ or its exps/)

Only GET is answered. Reload the page (or press `r`) to see a flying rover's latest turn.
"""
from __future__ import annotations

from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
import sys
import webbrowser
from urllib.parse import parse_qs, quote, urlparse

from . import lab_pages, nav, trajectory, ui
from .ui import esc, insp_head, plural, section_head, status_glyph, status_token, status_tone

CMD_LINES = 3          # a command shows its first lines; the rest, and every output, folded
STATE_LINES_KEY = 6    # in key view, long prompts fold tighter so actions stay close
STATE_LINES_ALL = 20   # in full view, keep the original wider state preview
CODE_FILES = 3         # the outline names this many changed code files, then counts them
CHANGES_SHOWN = 12     # right inspector shows this many committed files before folding


def hms(seconds: float | None) -> str:
    if seconds is None:
        return "?"
    s = int(round(seconds))
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    out = f"{h}h{m:02d}m" if h or d else f"{m}m{s:02d}s"
    return f"{d}d{out}" if d else out


def clock(iso: str | None) -> str:
    t = trajectory.when(iso)
    return t.strftime("%m-%d %H:%M:%S") if t else "?"


def clock_span(start_iso: str | None, end_iso: str | None) -> str:
    a, b = trajectory.when(start_iso), trajectory.when(end_iso)
    if a and b and a.date() == b.date():
        return f"{a.strftime('%m-%d %H:%M')} → {b.strftime('%H:%M')}"
    return f"{a.strftime('%m-%d %H:%M') if a else '?'} → {b.strftime('%m-%d %H:%M') if b else '?'}"


def num(n) -> str:
    if n is None:
        return "?"
    n = float(n)
    for div, suf in ((1e6, "M"), (1e3, "k")):
        if abs(n) >= div:
            return f"{n / div:.2f}{suf}"
    return f"{n:g}"


def short(text: str, limit: int = 110) -> str:
    s = " ".join((text or "").split())
    return s if len(s) <= limit else s[:limit - 1] + "…"


def href(path: str, rec: dict, extra: dict[str, str] | None = None) -> str:
    qs = f"project={quote(rec['project'])}&slug={quote(rec['slug'])}"
    for k, v in (extra or {}).items():
        if v is not None and v != "":
            qs += f"&{quote(k)}={quote(v)}"
    return f"{path}?{qs}"


def link(path: str, rec: dict, text: str, extra: dict[str, str] | None = None, blank: bool = False,
         cls: str = "") -> str:
    target = " target='_blank'" if blank else ""
    c = f" class='{cls}'" if cls else ""
    return f"<a href='{esc(href(path, rec, extra))}'{target}{c}>{esc(text)}</a>"


def _budget_bar(spent: float, budget: float | None) -> str:
    if not budget or budget <= 0:
        return ""
    w = 10
    ratio = min(max(spent / budget, 0.0), 1.0)
    filled = int(round(w * ratio))
    if spent > 0 and filled == 0:
        filled = 1
    cls = "on-full" if ratio >= 0.95 else ("on-warn" if ratio >= 0.75 else "on")
    return (f"<span class='lane-bar'><span class='{cls}'>{'█' * filled}</span>"
            f"<span class='off'>{'░' * (w - filled)}</span></span>")


# ---------------------------------------------------------------- rover right inspector
def _change_row(item: dict, rec: dict, check, cur_view: str, cur_tab: str) -> str:
    st = item["status"]
    st_cls = "t-ok" if st in ("A", "?") else ("t-bad" if st == "D" else "t-warn")
    path = item["path"]
    parts = []
    if item["added"] is not None:
        parts.append(f"<span class='t-ok'>+{item['added']}</span>")
    if item["removed"] is not None:
        parts.append(f"<span class='t-bad'>-{item['removed']}</span>")
    stat_html = f"<span class='chg-stat'>{''.join(parts)}</span>" if parts else "<span class='dim'>—</span>"
    p = Path(path)
    fname = p.name
    parent = "" if str(p.parent) in (".", "") else f"{p.parent.as_posix()}/"
    label_html = f"{esc(fname)}<span class='chg-dir'>{esc(parent)}</span>" if parent else esc(fname)
    if check(path):
        doc_url = href("/rover", rec, {"view": cur_view, "tab": cur_tab, "doc": path})
        name_html = f"<a class='chg-path' href='{esc(doc_url)}' title='{esc(path)}'>{label_html}</a>"
    else:
        name_html = f"<span class='chg-path' title='{esc(path)}'>{label_html}</span>"
    return f"<div class='chg-row'><span class='chg-st {st_cls}'>{esc(st)}</span>{name_html}{stat_html}</div>"


def _rover_inspector(d: dict, view: str, tab: str, cur_doc: str | None, check) -> str:
    rec, o = d["rec"], d["overview"]
    agent = rec.get("agent") or {}
    loop = (rec.get("research_loop") or {}).get("name", "?")
    tok = o["tokens"]
    unit = o["unit"] or ""
    budget = f" / {o['budget']:g} {unit}" if o["budget"] is not None else (f" {unit}" if unit else "")
    exps = f"{o['experiments'] if o['experiments'] is not None else '?'}"
    if o["max_experiments"] is not None:
        exps += f" / {o['max_experiments']}"
    agent_str = " · ".join(str(x) for x in (agent.get("agent"), agent.get("model"), agent.get("effort")) if x)
    running_note = " <span class='t-info'>(in progress)</span>" if o["running_now"] else ""
    bbar = _budget_bar(o["spent"], o["budget"])

    # 1. STATS
    stats_sec = (
        "<section class='insp-sec'>"
        f"{insp_head('STATS')}"
        "<div class='insp-kv'>"
        f"<span class='insp-k'>status</span><span class='insp-v'>{status_token(d['activity'])}</span>"
        f"<span class='insp-k'>agent</span><span class='insp-v'>{esc(agent_str or '?')} · <span class='dim'>{esc(loop)}</span></span>"
        f"<span class='insp-k'>turns</span><span class='insp-v'>{o['turns']}{running_note}</span>"
        f"<span class='insp-k'>elapsed</span><span class='insp-v'>{esc(hms(o['wall_s']))} "
        f"<span class='dim'>({esc(clock_span(o['start'], o['end']))})</span></span>"
        f"<span class='insp-k'>time</span><span class='insp-v'>agent {esc(hms(o['agent_s']))} · "
        f"<span class='dim'>wait {esc(hms(o['wait_s']))}</span></span>"
        f"<span class='insp-k'>spent</span><span class='insp-v'>{bbar}{o['spent']:g}{esc(budget)}</span>"
        f"<span class='insp-k'>tokens</span><span class='insp-v'>in {esc(num(tok['input_tokens']))} "
        f"<span class='dim'>(cached {esc(num(tok['cached_input_tokens']))})</span> · out {esc(num(tok['output_tokens']))}</span>"
        f"<span class='insp-k'>exps</span><span class='insp-v'>{esc(exps)}</span>"
        f"<span class='insp-k'>log</span><span class='insp-v dim' title='{esc(d['wake_log'])}'>{esc(Path(d['wake_log']).name)}</span>"
        "</div></section>"
    )

    # 2. CHANGES (Orca-style git diff summary: changed files + +N -M)
    chg = d.get("changes") or {"uncommitted": [], "committed": [], "committed_added": 0, "committed_removed": 0}
    chg_parts = []
    if chg["uncommitted"]:
        chg_parts.append(f"<div class='chg-group-title'>[*] uncommitted ({len(chg['uncommitted'])})</div>")
        chg_parts.append("<div class='chg-list'>" + "".join(
            _change_row(x, rec, check, view, tab) for x in chg["uncommitted"]
        ) + "</div>")
    if chg["committed"]:
        net = (f"<span class='t-ok'>+{chg['committed_added']}</span> "
               f"<span class='t-bad'>-{chg['committed_removed']}</span>")
        chg_parts.append(f"<div class='dim' style='font-size:11px;margin-top:2px'>committed ({plural(len(chg['committed']), 'file')} · {net})</div>")
        top_c = "".join(_change_row(x, rec, check, view, tab) for x in chg["committed"][:CHANGES_SHOWN])
        chg_parts.append(f"<div class='chg-list'>{top_c}</div>")
        if len(chg["committed"]) > CHANGES_SHOWN:
            rest_c = "".join(_change_row(x, rec, check, view, tab) for x in chg["committed"][CHANGES_SHOWN:])
            chg_parts.append(
                f"<details class='fold'><summary class='dim' style='font-size:11px'>"
                f"<span class='caret'></span>{plural(len(chg['committed']) - CHANGES_SHOWN, 'more file')}</summary>"
                f"<div class='chg-list'>{rest_c}</div></details>"
            )
    if not chg_parts:
        chg_parts.append("<div class='empty'>(no git changes)</div>")
    changes_sec = (
        "<section class='insp-sec'>"
        f"{insp_head('CHANGES', len(chg['uncommitted']) + len(chg['committed']))}"
        f"{''.join(chg_parts)}</section>"
    )

    # 3. DOCS tree (click opens in split view; journal also keeps direct /journal link)
    dt = trajectory.doc_tree(rec, check)
    doc_rows = []
    top_docs = dt["top"]
    exp_docs = dt["exps"]
    j_rel = f"rovers/{rec['slug']}/journal.md"
    has_j = any(rel == j_rel for _, rel in top_docs)
    if not has_j:
        top_docs = [("journal.md", j_rel)] + top_docs

    for idx, (label, rel) in enumerate(top_docs):
        stem = "└─ " if (idx == len(top_docs) - 1 and not exp_docs) else "├─ "
        is_cur = cur_doc == rel
        if rel == j_rel:
            d_href = href("/rover", rec, {"view": view, "tab": tab, "doc": rel})
            j_href = href("/journal", rec)
            doc_a = (f"<a class='{'t-warn' if is_cur else ''}' href='{esc(d_href)}'>{esc(label)}</a>"
                     if has_j else f"<span class='dim'>{esc(label)}</span>")
            doc_rows.append(
                f"<div class='tree-row'><span class='tree-stem'>{stem}</span>"
                f"{doc_a} <a class='dim' style='font-size:11px' href='{esc(j_href)}'>[open page]</a></div>"
            )
        else:
            d_href = href("/rover", rec, {"view": view, "tab": tab, "doc": rel})
            cls = "t-warn" if is_cur else ""
            doc_rows.append(
                f"<div class='tree-row'><span class='tree-stem'>{stem}</span>"
                f"<a class='{cls}' href='{esc(d_href)}'>{esc(label)}</a></div>"
            )
    for ei, ex in enumerate(exp_docs):
        stem = "└─ " if ei == len(exp_docs) - 1 else "├─ "
        e_href = lab_pages.exp_href(rec["project"], ex["exp_id"])
        doc_rows.append(
            f"<div class='tree-row'><span class='tree-stem'>{stem}</span>"
            f"<a href='{esc(e_href)}'>{esc(ex['exp_id'])}</a> "
            f"<span class='dim' style='font-size:11px;flex:none'>{esc(ex['status'])}</span></div>"
        )
        prefix = "   " if ei == len(exp_docs) - 1 else "│  "
        for fi, (shown, rel) in enumerate(ex["files"]):
            fstem = prefix + ("└─ " if fi == len(ex["files"]) - 1 else "├─ ")
            d_href = href("/rover", rec, {"view": view, "tab": tab, "doc": rel})
            cls = "t-warn" if cur_doc == rel else ""
            doc_rows.append(
                f"<div class='tree-row'><span class='tree-stem'>{fstem}</span>"
                f"<a class='{cls}' href='{esc(d_href)}'>{esc(shown)}</a></div>"
            )
    docs_sec = (
        "<section class='insp-sec'>"
        f"{insp_head('DOCS')}"
        f"<div class='tree'>{''.join(doc_rows) if doc_rows else '<div class=empty>(none)</div>'}</div>"
        "</section>"
    )

    # 4. ROVER JOBS
    jobs = d.get("jobs") or []
    if jobs:
        j_rows = []
        for j in reversed(jobs):
            tone = status_tone(j["status"])
            cost_s = lab_pages.money(j["cost"], j["cost_unit"]) if j["cost"] is not None else "—"
            e_href = lab_pages.exp_href(rec["project"], j["exp_id"])
            j_rows.append(
                "<div class='rjob-row'>"
                f"<span class='st-{tone}' title='{esc(j['status'])}'>{status_glyph(tone)}</span>"
                f"<a class='rjob-id' href='{esc(e_href)}' title='{esc(j['run_id'])}'>"
                f"{esc(j['exp_id'])}/{esc(j['trial'])}</a>"
                f"<span class='num dim'>{esc(cost_s)}</span></div>"
            )
        jobs_body = "".join(j_rows[:12])
        if len(j_rows) > 12:
            jobs_body += (f"<details class='fold'><summary class='dim' style='font-size:11px'>"
                          f"<span class='caret'></span>{plural(len(j_rows) - 12, 'more job')}</summary>"
                          f"{''.join(j_rows[12:])}</details>")
    else:
        jobs_body = "<div class='empty'>(none)</div>"
    jobs_sec = f"<section class='insp-sec'>{insp_head('ROVER JOBS', len(jobs))}{jobs_body}</section>"

    return stats_sec + changes_sec + docs_sec + jobs_sec


# ---------------------------------------------------------------- rover main blocks
def _turn_duration(t: dict, flying_last: bool) -> str:
    a, b = trajectory.when(t["at"]), trajectory.when(t["ended"])
    if a and b:
        return hms((b - a).total_seconds())
    return "in progress" if flying_last else "?"


def _doc_links_inline(docs: list[tuple[str, list[str]]], rec: dict, check, view: str = "key", tab: str = "traj") -> str:
    items = []
    for name, paths in docs:
        text = name + (f" ×{len(paths)}" if len(paths) > 1 else "")
        if check(paths[0]):
            u = href("/rover", rec, {"view": view, "tab": tab, "doc": paths[0]})
            items.append(f"<a href='{esc(u)}'>{esc(text)}</a>")
        else:
            items.append(esc(text))
    return " · ".join(items)


def _file_list_inline(files: list[str]) -> str:
    names = ", ".join(files[:CODE_FILES])
    more = f" <span class='dim'>… {len(files)} files in all</span>" if len(files) > CODE_FILES else ""
    return f"{esc(names)}{more}"


def _tree_facts(rows: list[tuple[str, str]]) -> str:
    if not rows:
        return ""
    out = []
    for j, (k, v) in enumerate(rows):
        stem = "└─" if j == len(rows) - 1 else "├─"
        out.append(
            "<div class='ol-branch'>"
            f"<span class='ol-branch-stem'>{stem}</span>"
            f"<span class='ol-branch-k'>{esc(k)}</span>"
            f"<span class='ol-branch-v'>{v}</span></div>"
        )
    return f"<div class='ol-tree'>{''.join(out)}</div>"


def outline_block(d: dict, check, view: str = "key", tab: str = "traj", foldable: bool = False) -> str:
    turns = d["turns"]
    uncommitted = d.get("uncommitted")
    has_dirty = bool(uncommitted and uncommitted.get("files"))
    if not turns and not has_dirty:
        return ""
    rec = d["rec"]
    flying = d["overview"]["running_now"]
    rows_html = []
    for i, t in enumerate(turns, 1):
        ol = trajectory.turn_outline(t, rec)
        dur = _turn_duration(t, flying and i == len(turns))
        extras = []
        if ol["errors"]:
            err_n = len(ol["errors"])
            extras.append(f"<a class='t-bad' href='#L{ol['errors'][0]}'>[✗ {err_n} err]</a>")
        if t["end"] not in (None, "ok"):
            extras.append(f"<span class='t-bad'>[ended: {esc(t['end'])}]</span>")

        subs: list[tuple[str, str]] = []
        cape = []
        if ol["collected"]:
            cape.append(f"collected {plural(ol['collected'], 'run')}")
        if ol["submitted"]:
            cape.append(f"submitted {plural(ol['submitted'], 'job')} <span class='dim'>({esc(', '.join(ol['experiments']))})</span>")
        if ol["landed"]:
            cape.append("landed")
        if cape:
            subs.append(("cape", " · ".join(cape)))
        if ol["docs"]:
            subs.append(("docs", _doc_links_inline(ol["docs"], rec, check, view, tab)))
        if ol["code"]:
            subs.append(("code", _file_list_inline(ol["code"])))
        if ol["commits"]:
            subs.append(("git", " · ".join(
                f"<span class='dim'>{esc(c['hash'])}</span> {esc(c['subject'])}" for c in ol["commits"]
            )))
        if ol["last_say"]:
            ls = ol["last_say"]
            more = f" <span class='dim'>(+{ol['say_count'] - 1})</span>" if ol["say_count"] > 1 else ""
            subs.append(("say", f"<a href='#L{ls['line']}'>{esc(short(ls['text'], 115))}</a>{more}"))

        rows_html.append(
            "<div class='ol-turn'>"
            "<div class='ol-head'>"
            f"<a class='ol-id' href='#turn-{i}'>T{i}</a>"
            f"<span>{esc(t['trigger'])}</span>"
            f"<span class='dim'>{esc(clock(t['at']))} ({esc(dur)}) · {ol['steps']} steps</span>"
            f"{' '.join(extras)}</div>"
            f"{_tree_facts(subs)}</div>"
        )

    if has_dirty:
        subs = []
        if uncommitted["docs"]:
            subs.append(("docs", _doc_links_inline(uncommitted["docs"], rec, check, view, tab)))
        if uncommitted["code"]:
            subs.append(("code", _file_list_inline(uncommitted["code"])))
        if uncommitted["other"]:
            subs.append(("other", _file_list_inline(uncommitted["other"])))
        rows_html.append(
            "<div class='ol-turn ol-dirty'>"
            "<div class='ol-head'>"
            "<span class='t-warn'><b>[*] uncommitted</b></span>"
            "<span>changes in the worktree, not committed yet</span>"
            f"<span class='dim'>{plural(len(uncommitted['files']), 'file')}</span>"
            "</div>"
            f"{_tree_facts(subs)}</div>"
        )

    inner = f"<div class='ol'>{''.join(rows_html)}</div>"
    if foldable:
        return (
            "<details class='fold' open><summary>"
            "<div class='sec-head'>"
            f"<span class='sec-title plain'><span class='caret'></span>OUTLINE "
            f"<span class='sec-count'>({len(turns)})</span></span>"
            "<span class='sec-rule'></span>"
            "<span class='sec-note'>jobs from the Job Pool, docs and code from commits; click a T to jump to it</span></div>"
            f"</summary><div class='fold-body'>{inner}</div></details>"
        )
    return (
        "<section class='sec'>"
        f"{section_head('OUTLINE', 'jobs from the Job Pool, docs and code from commits, uncommitted from the worktree', count=len(turns))}"
        f"{inner}</section>"
    )


def _format_changes(changes: list[str], rec: dict, check, view: str, tab: str) -> str:
    parts = []
    for ch in changes:
        sp = ch.split(" ", 1)
        op, raw = (sp[0] + " ", sp[1]) if len(sp) == 2 else ("", ch)
        rel = trajectory.rel_path(raw, rec)
        if check(rel):
            u = href("/rover", rec, {"view": view, "tab": tab, "doc": rel})
            parts.append(f"<span class='dim'>{esc(op)}</span><a href='{esc(u)}'>{esc(rel)}</a>")
        else:
            parts.append(f"<span class='dim'>{esc(op)}</span>{esc(rel)}")
    return "; ".join(parts)


def action_line(i: int, a: dict, meta: dict, rec: dict, check, anchor: bool = True,
                view: str = "key", tab: str = "traj") -> str:
    aid = f" id='L{a['line']}'" if anchor else ""
    ln_html = f"<span>L{a['line']}</span>"
    idx_html = f"<span class='act-idx'>{i}</span>"
    sp = "<span></span>"

    if a["kind"] == "say":
        return (
            f"<div{aid} class='act-row say'>{sp}{idx_html}"
            "<span class='act-tag t-info'>say</span>"
            f"<pre class='act-body'>{esc(a['text'])}</pre>"
            f"<span class='act-tail'>{ln_html}</span></div>"
        )
    if a["kind"] == "search":
        return (
            f"<div{aid} class='act-row'>{sp}{idx_html}"
            "<span class='act-tag t-purple'>search</span>"
            f"<div class='act-body'>{esc(a['text'])}</div>"
            f"<span class='act-tail'>{ln_html}</span></div>"
        )
    if a["kind"] == "edit":
        cls = "t-info" if meta["tag"] == "edit doc" else "dim"
        shown = _format_changes(a["changes"], rec, check, view, tab)
        return (
            f"<div{aid} class='act-row'>{sp}{idx_html}"
            f"<span class='act-tag {cls}'>{esc(meta['tag'])}</span>"
            f"<div class='act-body'>{shown}</div>"
            f"<span class='act-tail'>{ln_html}</span></div>"
        )
    if a["kind"] == "text":
        return (
            f"<div{aid} class='act-row text-dim'>{sp}{idx_html}"
            "<span class='act-tag dim'>text</span>"
            f"<div class='act-body'>{esc(a['text'])}</div>"
            f"<span class='act-tail'>{ln_html}</span></div>"
        )

    # kind == "run"
    cmd = a["command"].splitlines() or [""]
    code = a["exit"]
    failed = code not in (0, None)
    status_str = f"exit {code}" if code is not None else "exit ?"
    status_html = f"<span class='t-bad'>✗ {esc(status_str)}</span>" if failed else f"<span>{esc(status_str)}</span>"
    out_n = len(a["output"].splitlines())
    shown = "\n".join(cmd[:CMD_LINES])
    more = f"\n… (+{len(cmd) - CMD_LINES} lines)" if len(cmd) > CMD_LINES else ""

    if meta["cape"]:
        tag_cls = "t-bad" if failed else "t-ok"
        tag_text = meta["tag"]
    elif meta["tag"] == "edit doc":
        tag_cls = "t-bad" if failed else "t-info"
        tag_text = "edit doc"
    elif failed:
        tag_cls = "t-bad"
        tag_text = "$"
    else:
        tag_cls = "dim"
        tag_text = "$"

    doc_links = ""
    if meta["docs"]:
        links = [
            f"<a href='{esc(href('/rover', rec, {'view': view, 'tab': tab, 'doc': p}))}'>[{esc(Path(p).name)}]</a>"
            for p in meta["docs"] if check(p)
        ]
        if links:
            doc_links = f"  {' '.join(links)}"

    row_cls = " failed" if failed else ""
    tail = f"<span class='act-tail'>{status_html}<span>{out_n}L</span>{ln_html}</span>"

    if len(cmd) <= CMD_LINES and not a["output"]:
        return (
            f"<div{aid} class='act-row{row_cls}'>{sp}{idx_html}"
            f"<span class='act-tag {tag_cls}'>{esc(tag_text)}</span>"
            f"<div class='act-body'><pre>{esc(shown)}</pre>{doc_links}</div>"
            f"{tail}</div>"
        )

    full = a["command"] + ("\n\n----- output\n" + a["output"] if a["output"] else "")
    return (
        f"<details{aid} class='act{row_cls}'><summary>"
        f"<span class='act-caret'></span>{idx_html}"
        f"<span class='act-tag {tag_cls}'>{esc(tag_text)}</span>"
        f"<div class='act-body'><pre>{esc(shown + more)}</pre>{doc_links}</div>"
        f"{tail}</summary><pre class='act-full'>{esc(full)}</pre></details>"
    )


def _range_str(items: list) -> str:
    a, b = items[0][0], items[-1][0]
    return str(a) if a == b else f"{a}–{b}"


def _line_span(items: list) -> str:
    l1, l2 = items[0][1]["line"], items[-1][1]["line"]
    return f"L{l1}" if l1 == l2 else f"L{l1}–L{l2}"


def batch_block(item: dict, rec: dict, check, view: str = "key", tab: str = "traj") -> str:
    items = item["items"]
    n = len(items)
    tag = item["tag"]
    first_line = items[0][1]["line"]
    cls = "t-ok" if tag.startswith("cape ") else ("t-info" if tag == "edit doc" else "dim")
    hint = ""
    if tag.startswith("cape "):
        hint = f"<span class='dim'>({n} ok)</span>"
    elif item["batch_key"] == "edit doc:analysis.md":
        hint = "<span class='dim'>analysis.md</span>"
    else:
        paths = [p for _, _, m in items for p in m["paths"]]
        parents = Counter(str(Path(p).parent) for p in paths)
        top = parents.most_common(1)[0][0] if parents else ""
        if top and top != ".":
            hint = f"<span class='dim'>{esc(top)}/…</span>"
    inner = "".join(action_line(i, a, m, rec, check, anchor=(k > 0), view=view, tab=tab)
                    for k, (i, a, m) in enumerate(items))
    return (
        f"<details id='L{first_line}' class='act batch'><summary>"
        "<span class='act-caret'></span>"
        f"<span class='act-idx'>{esc(_range_str(items))}</span>"
        f"<span class='act-tag {cls}'>{esc(f'{tag} ×{n}')}</span>"
        f"<div class='act-body'>{hint}</div>"
        f"<span class='act-tail'>{esc(_line_span(items))}</span>"
        f"</summary><div class='items'>{inner}</div></details>"
    )


def group_block(item: dict, rec: dict, check, view: str = "key", tab: str = "traj") -> str:
    items = item["items"]
    n = len(items)
    if n == 1:
        _, a, m = items[0]
        raw = a.get("command") or a.get("text") or ""
        desc = f"1 step ({m['tag']}: {short(raw, 68)})"
    else:
        counts = Counter(m["tag"] for _, _, m in items)
        parts = ", ".join(f"{k} ×{v}" for k, v in counts.most_common())
        desc = f"{n} steps ({parts})"
    inner = "".join(action_line(i, a, m, rec, check, anchor=True, view=view, tab=tab) for i, a, m in items)
    return (
        "<details class='act grp'><summary>"
        "<span class='act-caret'></span>"
        f"<span class='act-idx'>{esc(_range_str(items))}</span>"
        "<span class='act-tag dim'>...</span>"
        f"<div class='act-body'>{esc(desc)}</div>"
        f"<span class='act-tail'>{esc(_line_span(items))}</span>"
        f"</summary><div class='items'>{inner}</div></details>"
    )


def turn_block(n: int, t: dict, flying_last: bool, rec: dict, view: str, check, tab: str = "traj") -> str:
    a, b = trajectory.when(t["at"]), trajectory.when(t["ended"])
    if b:
        span = f"{clock(t['at'])} → {clock(t['ended'])} ({hms((b - a).total_seconds()) if a else '?'})"
    else:
        span = f"{clock(t['at'])} → " + ("in progress" if flying_last else "no end recorded (the log stops here)")
    tok = t["tokens"]
    usage = (f"token in {num(tok['input_tokens'])} (cached {num(tok['cached_input_tokens'])})"
             f" out {num(tok['output_tokens'])}") if tok["input_tokens"] is not None else ""
    end_html = "" if t["end"] in (None, "ok") else f"<span class='t-bad'>[ended: {esc(t['end'])}]</span>"

    lines = t["state"].splitlines() or ["(empty)"]
    state_limit = STATE_LINES_ALL if view == "all" else STATE_LINES_KEY
    if len(lines) > state_limit:
        preview = "\n".join(lines[:state_limit])
        state_html = (
            "<details class='state-fold'><summary>"
            f"<pre class='state-box state-preview'>{esc(preview)}</pre>"
            f"<span class='state-toggle state-more'>▸ show all of STATE (+{len(lines) - state_limit} lines)</span>"
            "<span class='state-toggle state-less'>▾ fold STATE</span>"
            f"</summary><pre class='state-box'>{esc(t['state'])}</pre></details>"
        )
    else:
        state_html = f"<pre class='state-box'>{esc(t['state'] or '(empty)')}</pre>"

    grouped = trajectory.group_actions(t["actions"], rec, view=view)
    if not grouped:
        act_html = "<div class='empty'>(none)</div>"
    else:
        items_html = []
        for item in grouped:
            if item["kind"] == "single":
                items_html.append(action_line(item["idx"], item["action"], item["meta"], rec, check, view=view, tab=tab))
            elif item["kind"] == "batch":
                items_html.append(batch_block(item, rec, check, view=view, tab=tab))
            else:
                items_html.append(group_block(item, rec, check, view=view, tab=tab))
        act_html = f"<div class='actions'>{''.join(items_html)}</div>"

    meta_parts = [f"<span>{esc(span)}</span>"]
    if usage:
        meta_parts.append(f"<span>{esc(usage)}</span>")
    if end_html:
        meta_parts.append(end_html)

    return (
        f"<section id='turn-{n}' class='turn'>"
        "<div class='turn-head'>"
        f"<span class='turn-title'>══ Turn {n} · {esc(t['trigger'])}</span>"
        f"<span class='turn-meta'>{''.join(meta_parts)}</span></div>"
        f"<div><div class='turn-label'>STATE</div>{state_html}</div>"
        f"<div><div class='turn-label'>ACTION</div>{act_html}</div>"
        "</section>"
    )


def _rover_doc_view(rec: dict, rel: str, view: str, tab: str) -> str | None:
    got = trajectory.read_doc(rec, rel)
    if got is None:
        return None
    source, text = got
    back_url = href("/rover", rec, {"view": view, "tab": tab})
    j_rel = f"rovers/{rec['slug']}/journal.md"
    full_url = href("/journal", rec) if rel == j_rel else href("/doc", rec, {"path": rel})
    return (
        "<div class='doc-head'>"
        f"<span class='doc-title' title='{esc(source)}'>{esc(rel)}</span>"
        "<span class='doc-actions'>"
        f"<a href='{esc(back_url)}'>[← Trajectory]</a>"
        f"<a class='dim' href='{esc(full_url)}'>[open page]</a>"
        "</span></div>"
        f"<pre class='doc-pre'>{esc(text)}</pre>"
    )


def rover_page(project: str, slug: str, view: str = "key", tab: str = "traj",
               doc: str | None = None, refresh: int | None = None) -> str | None:
    d = trajectory.load(project, slug)
    if d is None:
        return None
    view = "all" if view == "all" else "key"
    tab = "outline" if tab == "outline" else "traj"
    rec = d["rec"]
    check = trajectory.doc_checker(rec)

    doc_html = None
    if doc:
        doc_html = _rover_doc_view(rec, doc, view, tab)
        if doc_html is None:
            return None

    # Pane tabs: Trajectory | Outline | Journal | protocol | research | report (+ active extra doc)
    def ptab(label: str, url: str, is_active: bool) -> str:
        cls = "ptab is-active" if is_active else "ptab"
        return f"<a class='{cls}' href='{esc(url)}'>{esc(label)}</a>"

    traj_u = href("/rover", rec, {"view": view, "tab": "traj"})
    out_u = href("/rover", rec, {"view": view, "tab": "outline"})
    left_tabs = [
        ptab("Trajectory", traj_u, not doc and tab == "traj"),
        ptab(f"Outline ({len(d['turns'])})", out_u, not doc and tab == "outline"),
    ]
    shown_docs = set()
    j_rel = f"rovers/{slug}/journal.md"
    if check(j_rel):
        shown_docs.add(j_rel)
        left_tabs.append(ptab("Journal", href("/rover", rec, {"view": view, "tab": tab, "doc": j_rel}),
                              doc == j_rel))
    for label, rel in trajectory.top_docs(rec, check):
        shown_docs.add(rel)
        left_tabs.append(ptab(label, href("/rover", rec, {"view": view, "tab": tab, "doc": rel}),
                              doc == rel))
    if doc and doc not in shown_docs:
        left_tabs.append(f"<span class='ptab is-active'>{esc(Path(doc).name)}</span>")

    mode_key = href("/rover", rec, {"view": "key", "tab": tab})
    mode_all = href("/rover", rec, {"view": "all", "tab": tab})
    right_tabs = (
        f"<a class='ptab {'is-active' if view == 'key' else ''}' href='{esc(mode_key)}'>Key steps</a>"
        f"<a class='ptab {'is-active' if view == 'all' else ''}' href='{esc(mode_all)}'>All</a>"
    ) if not doc else ""
    tabs_html = (f"<div class='pane-tabs-left'>{''.join(left_tabs)}</div>"
                 f"<div class='pane-tabs-right'>{right_tabs}</div>")

    notes_html = "".join(f"<div class='note-line'>[!] {esc(n)}</div>" for n in d["notes"])
    flying = d["overview"]["running_now"]
    if doc_html is not None:
        main_html = doc_html
    elif tab == "outline":
        main_html = notes_html + (outline_block(d, check, view=view, tab=tab, foldable=False) or "<div class='empty'>(no turns)</div>")
    else:
        turns = [turn_block(i, t, flying and i == len(d["turns"]), rec, view, check, tab=tab)
                 for i, t in enumerate(d["turns"], 1)]
        ol_html = outline_block(d, check, view=view, tab=tab, foldable=True)
        main_html = notes_html + ol_html + ("".join(turns) if turns else "<div class='empty'>(no turns yet)</div>")

    snap = nav.snapshot()
    cur_path = href("/rover", rec, {"view": view, "tab": tab, "doc": doc or ""})
    crumbs = ([(project, lab_pages.project_href(project)), (slug, traj_u), (Path(doc).name, None)]
              if doc else [(project, lab_pages.project_href(project)), (slug, None)])
    return ui.shell_page(
        slug,
        main_html,
        sidebar_html=nav.render_sidebar(snap, active={"kind": "rover", "project": project, "slug": slug}),
        statusbar_html=nav.render_statusbar(snap, refresh=refresh, current_path=cur_path),
        inspector_html=_rover_inspector(d, view, tab, doc, check),
        tabs_html=tabs_html,
        crumbs=crumbs,
        right_html=status_token(d["activity"]),
        refresh=refresh,
    )


def journal_page(project: str, slug: str) -> str | None:
    rec = trajectory.rover.read(project, slug)
    if not rec:
        return None
    p = trajectory.journal(rec)
    text = p.read_text(errors="replace") if p.exists() else f"(no journal at {p})"
    body = (
        "<section class='sec'>"
        f"{section_head('journal.md', str(p))}"
        f"<pre class='doc-pre'>{esc(text)}</pre></section>"
    )
    snap = nav.snapshot()
    cur = href("/journal", rec)
    return ui.shell_page(
        f"{slug} · journal",
        body,
        sidebar_html=nav.render_sidebar(snap, active={"kind": "rover", "project": project, "slug": slug}),
        statusbar_html=nav.render_statusbar(snap, current_path=cur),
        crumbs=[(project, lab_pages.project_href(project)), (slug, href("/rover", rec)), ("journal.md", None)],
    )


def doc_page(project: str, slug: str, rel: str) -> str | None:
    rec = trajectory.rover.read(project, slug)
    if not rec:
        return None
    got = trajectory.read_doc(rec, rel)
    if got is None:
        return None
    source, text = got
    body = (
        "<section class='sec'>"
        f"{section_head(Path(rel).name, source)}"
        f"<pre class='doc-pre'>{esc(text)}</pre></section>"
    )
    snap = nav.snapshot()
    cur = href("/doc", rec, {"path": rel})
    return ui.shell_page(
        f"{slug} · {Path(rel).name}",
        body,
        sidebar_html=nav.render_sidebar(snap, active={"kind": "rover", "project": project, "slug": slug}),
        statusbar_html=nav.render_statusbar(snap, current_path=cur),
        crumbs=[(project, lab_pages.project_href(project)), (slug, href("/rover", rec)), (rel, None)],
    )


# ---------------------------------------------------------------- server & --app launcher
def _parse_refresh(raw: str) -> int | None:
    return int(raw) if raw.isdigit() and int(raw) >= 5 else None


class Handler(BaseHTTPRequestHandler):
    """GET only: any other method gets 501 from BaseHTTPRequestHandler itself."""

    def do_GET(self):  # noqa: N802
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            refresh = _parse_refresh(q.get("refresh", ""))
            doc_param = q.get("doc") or q.get("split") or None
            if url.path == "/":
                body = lab_pages.home(refresh=refresh, project_filter=q.get("project") or None)
            elif url.path == "/project" and q.get("name"):
                body = lab_pages.project_page(q["name"], tab=q.get("tab", "mainline"),
                                              doc=doc_param, refresh=refresh)
            elif url.path == "/exp" and q.get("project") and q.get("id"):
                body = lab_pages.exp_page(q["project"], q["id"], doc=doc_param, refresh=refresh)
            elif url.path == "/record" and q.get("project") and q.get("path"):
                body = lab_pages.record_page(q["project"], q["path"])
            elif url.path == "/rover" and q.get("project") and q.get("slug"):
                body = rover_page(q["project"], q["slug"], view=q.get("view", "key"),
                                  tab=q.get("tab", "traj"), doc=doc_param, refresh=refresh)
            elif url.path == "/journal" and q.get("project") and q.get("slug"):
                body = journal_page(q["project"], q["slug"])
            elif url.path == "/doc" and q.get("project") and q.get("slug") and q.get("path"):
                body = doc_page(q["project"], q["slug"], q["path"])
            else:
                body = None
        except Exception as e:  # a page that cannot be read says why, and the server keeps serving
            err_body = f"<div class='note-line'>[!] {esc(type(e).__name__)}: {esc(e)}</div>"
            self._send(500, ui.page("error", err_body))
            return
        if body is None:
            nf_body = "<div class='empty'>not found. <a href='/'>← lab</a></div>"
            self._send(404, ui.page("not found", nf_body))
        else:
            self._send(200, body)

    def _send(self, code: int, body: str) -> None:
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):  # quiet: one line per request is noise here
        pass


def open_app_window(url: str) -> str | None:
    """Open `url` in a chromeless standalone browser window (--app=), returning the launcher used or None on fallback."""
    if sys.platform == "darwin":
        apps = ("Google Chrome", "Brave Browser", "Microsoft Edge", "Chromium", "Vivaldi")
        for app in apps:
            if (Path("/Applications") / f"{app}.app").exists() or (Path.home() / "Applications" / f"{app}.app").exists():
                subprocess.Popen(
                    ["open", "-na", app, "--args", f"--app={url}", "--window-size=1440,900"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                return app
    else:
        for exe in ("google-chrome", "chromium", "chromium-browser", "brave-browser", "microsoft-edge"):
            if shutil.which(exe):
                subprocess.Popen(
                    [exe, f"--app={url}", "--window-size=1440,900"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                return exe
    webbrowser.open(url)
    return None


def serve(port: int, app_window: bool = False) -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"monitor (read-only): {url}   Ctrl-C to stop", flush=True)
    if app_window:
        launched = open_app_window(url)
        if launched:
            print(f"opened chromeless app window via {launched}", flush=True)
        else:
            print("no Chromium browser found for --app mode; opened default browser instead", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
