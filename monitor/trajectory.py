"""One rover, read-only: the numbers for its overview, and its trajectory, turn by turn: the state cape gave the agent
and every action the agent took.

What is read, and nothing is written:
  - the rover record ~/.cape/rovers/<project>/<slug>.json (cape's);
  - the wake log next to it: for each turn cape writes a header (`===== <time> start`, or `===== <time> wake: …`),
    the prompt (the state), `----- agent output`, then the agent's own output, and `===== <time> agent ended: …`;
  - for codex, that output is `codex exec --json`, one JSON event per line. Its items are the actions:
    agent_message (what it says), command_execution (command, output, exit code), file_change, web_search;
    `turn.completed` carries the thread's token usage so far (cumulative). Any other line is kept as it is;
  - the Job Pool (pool.db), opened read-only, for what the rover's jobs cost and when each was submitted and collected;
  - the rover's commits since launch (`git log`), for the documents and code it changed;
  - main's rovers/<slug>/protocol.md (`git show`) for the budget;
  - the rover's records (its worktree while it flies, the project's main checkout once caught or salvaged) for
    journal.md and the experiments.

Only codex's output is read now. For any other agent, the turns keep their state and times, without actions.
Nothing here judges. An action's kind is the event it came from. The outline of a turn is what cape and git recorded
during it (attach_facts), not what its commands look like. Only the key view reads the text of commands, to choose
which actions to fold and how to tag them: it can miss one (e.g. cape called from a Python script), and never drops any.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import shlex
import sqlite3
from pathlib import Path

from cape import gitops, state
from cape.members import protocol, rover
from cape.config import Project
from cape.lab_infra.records import model

HEAD = re.compile(r"^===== (\S+) (.*)$")
HEAD_ANYWHERE = re.compile(r"^===== (\S+) (.*)$", re.M)
ENDED = re.compile(r"^agent ended: (.*)$")
OUTPUT = "----- agent output"
JOB_ENDED = ("done", "failed", "cancelled", "lost")     # cape/lab_infra/job_pool/ ENDED: the jobs whose cost is settled
TOKENS = ("input_tokens", "cached_input_tokens", "output_tokens")

# Command patterns for the key view's folding and tags only (syntactic, so they can miss; the outline doesn't use them).
CAPE_MUTATE = re.compile(
    r"(?:^|[;&|(\n]|\bthen\b|\bdo\b)\s*(?:[A-Za-z_]\w*=\S+\s+)*"
    r"cape\s+(land|submit|collect|cancel|exps\s+(?:new|set|archive|unarchive))\b"
    r"(?![^\n;&|]*\s(?:--help|-h)\b)"                   # asking for help changes nothing
)
CAPE_QUERY = re.compile(r"(?:^|[;&|(\n]|\bthen\b|\bdo\b)\s*(?:[A-Za-z_]\w*=\S+\s+)*cape\b")
PATCH_FILE = re.compile(r"^\*\*\* (?:Update|Add|Delete) File:\s+(\S+)", re.M)
SHELL_WRITE = re.compile(r"(?:>>?|tee(?:\s+-a)?)\s+['\"]?([^\s'\";&|]+)")
READERS = {"cat", "sed", "head", "tail", "less", "nl", "wc", "ls", "find", "rg", "grep", "jq", "tree", "stat",
           "file", "pwd"}
KEY_EXP_DOCS = {"plan.md", "analysis.md", "conclusion.md"}
CODEX_NOISE = {
    "Reading additional input from stdin. Close stdin to start the turn.",
    "Reading additional input from stdin.",
}


def when(iso: str | None) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(iso) if iso else None
    except ValueError:
        return None


def unwrap(command: str) -> str:
    """codex runs `/bin/zsh -lc '<command>'`: the command itself."""
    m = re.match(r"^/bin/(?:ba|z)?sh -lc (.*)$", command, re.S)
    if not m:
        return command
    try:
        parts = shlex.split(m.group(1))
        return parts[0] if len(parts) == 1 else m.group(1)
    except ValueError:
        return m.group(1)


def _action(ev: dict, line: int) -> dict | None:
    """A codex event → an action, or None for the events that are not one (turn and thread markers, tool calls)."""
    item = ev.get("item") or {}
    if ev.get("type") != "item.completed":
        return None
    t = item.get("type")
    if t == "agent_message":
        return {"kind": "say", "line": line, "text": item.get("text") or ""}
    if t == "command_execution":
        return {"kind": "run", "line": line, "command": unwrap(item.get("command") or ""),
                "exit": item.get("exit_code"), "output": item.get("aggregated_output") or ""}
    if t == "file_change":
        return {"kind": "edit", "line": line,
                "changes": [f"{c.get('kind')} {c.get('path')}" for c in item.get("changes") or []]}
    if t == "web_search":
        return {"kind": "search", "line": line, "text": item.get("query") or ""}
    return None


def parse(text: str, codex: bool = True) -> list[dict]:
    """The wake log → turns: {at, trigger, state, ended, end, actions, usage}. `line` is 1-based in the wake log.
    `ended` is the time of `agent ended` (None while the turn runs, or if the log stops there); `end` its text."""
    turns, cur, in_state = [], None, False
    for n, line in enumerate(text.splitlines(), 1):
        m = HEAD.match(line)
        if m:
            e = ENDED.match(m.group(2))
            if e:
                if cur is not None:
                    cur["ended"], cur["end"] = m.group(1), e.group(1)
                    cur = None
                continue
            cur = {"at": m.group(1), "trigger": m.group(2), "line": n, "state": [], "ended": None, "end": None,
                   "actions": [], "usage": None}
            turns.append(cur)
            in_state = True
            continue
        if cur is None:
            continue
        if in_state:
            if line == OUTPUT:
                in_state = False
            else:
                cur["state"].append(line)
            continue
        if not codex:
            continue
        ev = None
        if line.startswith("{"):
            try:
                ev = json.loads(line)
            except ValueError:
                ev = None
        if not isinstance(ev, dict):
            stripped = line.strip()
            if stripped and stripped not in CODEX_NOISE:
                cur["actions"].append({"kind": "text", "line": n, "text": line})
            continue
        if ev.get("type") == "turn.completed":
            cur["usage"] = ev.get("usage") or {}
            continue
        a = _action(ev, n)
        if a:
            cur["actions"].append(a)
    for t in turns:
        t["state"] = "\n".join(t["state"]).strip()
    _own_usage(turns)
    return turns


def _own_usage(turns: list[dict]) -> None:
    """The thread's cumulative usage → each turn's own. A drop means a new count began (e.g. a new thread)."""
    prev = {}
    for t in turns:
        u = t["usage"] or {}
        own = {}
        for k in TOKENS:
            v, p = u.get(k), prev.get(k, 0)
            own[k] = None if v is None else (v - p if v >= p else v)
        t["tokens"] = own
        if u:
            prev = u


def records_dir(rec: dict) -> Path:
    """Where the rover's records are: its worktree while it exists, else the project's main checkout (catch and
    salvage bring the records there)."""
    wt = Path(rec.get("worktree") or "")
    return wt if rec.get("worktree") and wt.exists() else Path(rec["root"])


def journal(rec: dict) -> Path:
    return records_dir(rec) / "rovers" / rec["slug"] / "journal.md"


def _protocol(rec: dict) -> dict:
    """The front-matter of main's rovers/<slug>/protocol.md, the copy cape reads ({} when it cannot be read)."""
    rel = f"rovers/{rec['slug']}/protocol.md"
    try:
        root = Path(rec["root"])
        text = gitops.git(root, "show", f"{Project.load(root).main_branch}:{rel}", strip=False, check=False)
        return protocol.split(text, rel)[0] if text else {}
    except Exception:
        return {}


def _spent(rec: dict) -> tuple[float, str | None]:
    """What the rover's ended jobs cost, from pool.db opened read-only (nothing when there is no pool.db)."""
    db = state.home() / "pool.db"
    if not db.exists():
        return 0.0, None
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        rows = con.execute("SELECT cost, cost_unit, status FROM jobs WHERE project=? AND rover=?",
                           (rec["project"], rec["slug"])).fetchall()
    finally:
        con.close()
    units = {u for c, u, s in rows if s in JOB_ENDED and u}
    return sum(c or 0 for c, u, s in rows if s in JOB_ENDED), (units.pop() if len(units) == 1 else None)


def _experiments(rec: dict) -> int | None:
    try:
        return sum(1 for e in model.all_experiments(records_dir(rec)) if model.rover_of(e) == rec["slug"])
    except Exception:
        return None


def rover_exps(rec: dict) -> list[dict]:
    """Experiments belonging to this rover under records_dir(rec) ([] when unreadable)."""
    try:
        return [e for e in model.all_experiments(records_dir(rec)) if model.rover_of(e) == rec["slug"]]
    except Exception:
        return []


def _protocol_text(rec: dict) -> str | None:
    """Read rovers/<slug>/protocol.md from records_dir if present, else main via `git show`."""
    rel = f"rovers/{rec['slug']}/protocol.md"
    local = records_dir(rec) / rel
    if local.is_file():
        return local.read_text(errors="replace")
    try:
        root = Path(rec["root"])
        text = gitops.git(root, "show", f"{Project.load(root).main_branch}:{rel}", strip=False, check=False)
        return text if text else None
    except Exception:
        return None


def _clean_rel(rel: str) -> str | None:
    p = rel.strip().replace("\\", "/").lstrip("./")
    if not p or p.startswith("/") or ".." in Path(p).parts:
        return None
    return p


def doc_checker(rec: dict):
    """Return a fast predicate `rel -> bool` checking whether `rel` is a readable file of this rover."""
    slug = rec["slug"]
    proto_rel = f"rovers/{slug}/protocol.md"
    proto_ok = _protocol_text(rec) is not None
    base = records_dir(rec).resolve()
    allowed = [(base / "rovers" / slug).resolve()] + [e["_dir"].resolve() for e in rover_exps(rec)]

    def ok(rel: str) -> bool:
        clean = _clean_rel(rel)
        if not clean:
            return False
        if clean == proto_rel:
            return proto_ok
        target = (base / clean).resolve()
        return any(target == d or target.is_relative_to(d) for d in allowed) and target.is_file()

    return ok


def read_doc(rec: dict, rel: str) -> tuple[str, str] | None:
    """Read-only access to this rover's own docs: rovers/<slug>/* or files inside its own experiments.
    Returns (display_source, text), or None if disallowed or missing."""
    clean = _clean_rel(rel)
    if not clean:
        return None
    slug = rec["slug"]
    proto_rel = f"rovers/{slug}/protocol.md"
    if clean == proto_rel:
        text = _protocol_text(rec)
        return (proto_rel, text) if text is not None else None
    base = records_dir(rec).resolve()
    allowed = [(base / "rovers" / slug).resolve()] + [e["_dir"].resolve() for e in rover_exps(rec)]
    target = (base / clean).resolve()
    if not any(target == d or target.is_relative_to(d) for d in allowed):
        return None
    if not target.is_file():
        return None
    return str(target), target.read_text(errors="replace")


def top_docs(rec: dict, check=None) -> list[tuple[str, str]]:
    """Top-level docs for this rover that exist (besides journal, which has /journal): (label, rel_path)."""
    check = check or doc_checker(rec)
    slug = rec["slug"]
    return [(name[:-3], f"rovers/{slug}/{name}")
            for name in ("protocol.md", "research.md", "report.md")
            if check(f"rovers/{slug}/{name}")]


# ---------------------------------------------------------------- folding and tags, facts, outline
def rel_path(path: str, rec: dict | None = None) -> str:
    """Shorten an absolute checkout/worktree path to a repo-relative path when recognizable."""
    p = path.strip().replace("\\", "/")
    if rec:
        for key in ("worktree", "root"):
            root = (rec.get(key) or "").rstrip("/")
            if root and p.startswith(root + "/"):
                p = p[len(root) + 1:]
                break
    for marker in ("/rovers/", "/exps/"):
        if p.startswith("/") and marker in p:
            p = p[p.index(marker) + 1:]
            break
    while p.startswith("./"):
        p = p[2:]
    return p


def is_key_doc(rel: str, slug: str = "") -> bool:
    """Objective path check: rover working markdown under rovers/<slug>/, or plan/analysis/conclusion under exps/."""
    parts = Path(rel).parts
    if len(parts) >= 3 and parts[0] == "rovers" and (not slug or parts[1] == slug) and rel.endswith(".md"):
        return True
    if len(parts) >= 2 and parts[0] == "exps" and parts[-1] in KEY_EXP_DOCS:
        return True
    return False


def _shell_kind(cmd: str) -> str:
    """Coarse syntactic label for a non-key shell command, used only in collapsed group summaries."""
    s = cmd.strip()
    if s.startswith("cd ") and "&&" in s:
        s = s.split("&&", 1)[1].strip()
    if CAPE_QUERY.search(s):
        return "cape"
    if re.search(r"(?:^|[;&|(\n])\s*git\b", s):
        return "git"
    if re.search(r"\b(?:pytest|unittest)\b", s):
        return "test"
    words = re.findall(r"[A-Za-z0-9_./-]+", s)
    first = Path(words[0]).name if words else ""
    if first in READERS:
        return "read"
    if first.startswith("python"):
        return "python"
    return "shell"


def _unique(seq: list[str]) -> list[str]:
    seen, out = set(), []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def classify_action(a: dict, rec: dict | None = None) -> dict:
    """Purely factual classification of an action for view=key grouping."""
    slug = (rec or {}).get("slug") or ""
    kind = a["kind"]
    if kind in ("say", "search"):
        return {"key": True, "tag": kind, "cape": [], "docs": [], "paths": [], "failed": False, "batch_key": None}
    if kind == "text":
        return {"key": False, "tag": "text", "cape": [], "docs": [], "paths": [], "failed": False, "batch_key": None}
    if kind == "edit":
        paths = []
        for ch in a.get("changes") or []:
            parts = ch.split(" ", 1)
            paths.append(rel_path(parts[1] if len(parts) == 2 else ch, rec))
        docs = _unique([p for p in paths if is_key_doc(p, slug)])
        if docs:
            only_analysis = all(Path(p).name == "analysis.md" for p in docs)
            return {"key": True, "tag": "edit doc", "cape": [], "docs": docs, "paths": paths, "failed": False,
                    "batch_key": "edit doc:analysis.md" if only_analysis else None}
        return {"key": True, "tag": "edit", "cape": [], "docs": [], "paths": paths, "failed": False,
                "batch_key": "edit"}
    # kind == "run"
    cmd = a.get("command") or ""
    failed = a.get("exit") not in (0, None)
    cape_cmds = _unique([" ".join(m.split()) for m in CAPE_MUTATE.findall(cmd)])
    written = [rel_path(p, rec) for p in PATCH_FILE.findall(cmd) + SHELL_WRITE.findall(cmd)]
    docs = _unique([p for p in written if is_key_doc(p, slug)])
    if cape_cmds:
        primary = "land" if "land" in cape_cmds else cape_cmds[0]
        bk = None if (failed or primary == "land" or len(cape_cmds) > 1) else f"cape:{primary}"
        return {"key": True, "tag": f"cape {primary}", "cape": cape_cmds, "docs": docs, "paths": written,
                "failed": failed, "batch_key": bk}
    if docs:
        only_analysis = all(Path(p).name == "analysis.md" for p in docs)
        return {"key": True, "tag": "edit doc", "cape": [], "docs": docs, "paths": written, "failed": failed,
                "batch_key": "edit doc:analysis.md" if (only_analysis and not failed) else None}
    if failed:
        return {"key": True, "tag": "error", "cape": [], "docs": [], "paths": [], "failed": True, "batch_key": None}
    return {"key": False, "tag": _shell_kind(cmd), "cape": [], "docs": [], "paths": [], "failed": False,
            "batch_key": None}


def group_actions(actions: list[dict], rec: dict | None = None, view: str = "key") -> list[dict]:
    """Arrange a turn's actions for display without dropping any action.
    - view='all': every action as its own `single` item.
    - view='key': contiguous non-key actions become a collapsible `group`; 2+ contiguous actions sharing a
      `batch_key` (e.g. consecutive successful `cape submit` or consecutive code/config edits) become a `batch`."""
    tagged = [(i, a, classify_action(a, rec)) for i, a in enumerate(actions, 1)]
    if view == "all":
        return [{"kind": "single", "idx": i, "action": a, "meta": m} for i, a, m in tagged]
    out, i, n = [], 0, len(tagged)
    while i < n:
        idx, a, m = tagged[i]
        if not m["key"]:
            j = i + 1
            while j < n and not tagged[j][2]["key"]:
                j += 1
            out.append({"kind": "group", "items": tagged[i:j]})
            i = j
            continue
        bk = m["batch_key"]
        if bk:
            j = i + 1
            while j < n and tagged[j][2]["key"] and tagged[j][2]["batch_key"] == bk:
                j += 1
            if j - i >= 2:
                out.append({"kind": "batch", "batch_key": bk, "tag": m["tag"], "items": tagged[i:j]})
                i = j
                continue
        out.append({"kind": "single", "idx": idx, "action": a, "meta": m})
        i += 1
    return out


def _rover_jobs(rec: dict) -> list[dict]:
    """The rover's jobs from pool.db opened read-only."""
    db = state.home() / "pool.db"
    if not db.exists():
        return []
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT exp_id, trial, run_id, cluster, status, submitted_at, ended_at, collected_at, "
            "cost, cost_unit, detail FROM jobs WHERE project=? AND rover=? ORDER BY id",
            (rec["project"], rec["slug"]),
        ).fetchall()
    finally:
        con.close()
    return [dict(r) for r in rows]


def _git_bounds(rec: dict) -> tuple[str | None, str | None]:
    base = rec.get("launch_commit") or rec.get("diff_base") or rec.get("base_commit")
    tip = rec.get("branch") if rec.get("status") == rover.ACTIVE else (
        rec.get("caught_tip") or rec.get("landed_commit") or rec.get("branch"))
    return base, tip


def _commits(rec: dict) -> list[dict] | None:
    """The rover's own commits since launch, oldest first: {at, hash, subject, files}; None when git cannot tell.
    Merges, and what they bring in from main, are left out. `files` has no deleted file."""
    base, tip = _git_bounds(rec)
    if not base or not tip:
        return None
    try:
        text = gitops.git(Path(rec["root"]), "--no-optional-locks", "-c", "core.quotepath=off", "log", "--reverse",
                          "--first-parent", "--no-merges", "--no-renames", "--name-status",
                          "--format=%x01%h%x09%cI%x09%s", f"{base}..{tip}", "--")
    except Exception:
        return None
    out = []
    for block in text.split("\x01")[1:]:
        head, *rest = block.splitlines()
        h, at, subject = head.split("\t", 2)
        files = [ln.split("\t", 1)[1] for ln in rest if "\t" in ln and not ln.startswith("D")]
        out.append({"hash": h, "at": at, "subject": subject, "files": files})
    return out


def _parse_numstat(text: str) -> dict[str, tuple[int | None, int | None]]:
    out: dict[str, tuple[int | None, int | None]] = {}
    for ln in text.splitlines():
        parts = ln.split("\t", 2)
        if len(parts) != 3:
            continue
        a, d, path = parts
        added = int(a) if a.isdigit() else None
        removed = int(d) if d.isdigit() else None
        out[path] = (added, removed)
    return out


def _count_lines(p: Path) -> int | None:
    try:
        if not p.is_file() or p.stat().st_size > 2_000_000:
            return None
        data = p.read_bytes()
        if b"\x00" in data[:4096]:
            return None
        return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)
    except OSError:
        return None


def diff_stats(rec: dict) -> dict:
    """Read-only git change summary for the Orca-style right inspector: uncommitted files (+N -M) and net committed
    files since launch (+N -M). Uses --no-optional-locks so .git is never touched."""
    uncomm: list[dict] = []
    wt = Path(rec.get("worktree") or "")
    if rec.get("worktree") and wt.exists():
        try:
            st_txt = gitops.git(wt, "--no-optional-locks", "-c", "core.quotepath=off",
                                "status", "--porcelain=v1", "-uall", strip=False)
            ns_txt = gitops.git(wt, "--no-optional-locks", "-c", "core.quotepath=off",
                                "diff", "--no-renames", "--numstat", "HEAD", strip=False, check=False)
            ns = _parse_numstat(ns_txt or "")
            for ln in st_txt.splitlines():
                if len(ln) < 4:
                    continue
                xy, raw = ln[:2], ln[3:]
                if " -> " in raw:
                    raw = raw.split(" -> ", 1)[1]
                if raw.startswith('"') and raw.endswith('"'):
                    raw = raw[1:-1]
                if xy == "??":
                    uncomm.append({"status": "?", "path": raw, "added": _count_lines(wt / raw), "removed": 0})
                else:
                    code = "D" if ("D" in xy) else ("A" if ("A" in xy) else "M")
                    a, r = ns.get(raw, (None, None))
                    uncomm.append({"status": code, "path": raw, "added": a, "removed": r})
        except Exception:
            pass

    comm: list[dict] = []
    base, tip = _git_bounds(rec)
    if base and tip:
        try:
            root = Path(rec["root"])
            ns_txt = gitops.git(root, "--no-optional-locks", "-c", "core.quotepath=off",
                                "diff", "--no-renames", "--numstat", f"{base}..{tip}", "--", strip=False)
            st_txt = gitops.git(root, "--no-optional-locks", "-c", "core.quotepath=off",
                                "diff", "--no-renames", "--name-status", f"{base}..{tip}", "--", strip=False)
            ns = _parse_numstat(ns_txt)
            for ln in st_txt.splitlines():
                parts = ln.split("\t", 1)
                if len(parts) != 2:
                    continue
                code, path = parts[0][:1], parts[1]
                a, r = ns.get(path, (None, None))
                comm.append({"status": code, "path": path, "added": a, "removed": r})
        except Exception:
            pass

    return {
        "uncommitted": uncomm,
        "committed": comm,
        "committed_added": sum(x["added"] or 0 for x in comm),
        "committed_removed": sum(x["removed"] or 0 for x in comm),
    }


def doc_tree(rec: dict, check=None) -> dict:
    """Structured read-only docs for this rover: top-level rover docs + per-experiment markdown docs."""
    check = check or doc_checker(rec)
    slug = rec["slug"]
    top = []
    for name in ("journal.md", "protocol.md", "research.md", "report.md"):
        rel = f"rovers/{slug}/{name}"
        if check(rel):
            top.append((name, rel))
    base = records_dir(rec)
    exps = []
    for e in rover_exps(rec):
        eid = e.get("exp_id") or e["_dir"].name
        files = []
        for f in sorted(e["_dir"].rglob("*.md")):
            if f.is_file():
                rel = f.relative_to(base).as_posix()
                shown = f.relative_to(e["_dir"]).as_posix()
                files.append((shown, rel))
        exps.append({"exp_id": eid, "status": e.get("status") or "?", "files": files})
    return {"top": top, "exps": exps}


_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)


def _md_section(text: str, headings: tuple[str, ...]) -> str:
    """Extract cleaned prose under the first matching `## <heading>` section, stripping template HTML comments."""
    lines = text.splitlines()
    buf: list[str] = []
    in_sec = False
    for ln in lines:
        s = ln.strip()
        if s.startswith("## "):
            if in_sec:
                break
            title = s[3:].strip()
            if any(title == h or title.startswith(h) for h in headings):
                in_sec = True
            continue
        if in_sec:
            buf.append(ln)
    if not buf:
        return ""
    body = _HTML_COMMENT_RE.sub("", "\n".join(buf)).strip()
    cleaned = [l.strip().lstrip("-* ").strip() for l in body.splitlines() if l.strip()]
    return " ".join(cleaned)


def rover_brief(rec: dict) -> dict:
    """Read-only mission (from protocol.md), return reason/answer (from report.md), and doc paths for a rover."""
    slug = rec["slug"]
    meta = _protocol(rec)
    goal = " ".join(str(meta.get("goal") or meta.get("question") or meta.get("objective") or "").split())
    check = doc_checker(rec)
    rep_rel = f"rovers/{slug}/report.md"
    jrn_rel = f"rovers/{slug}/journal.md"
    prt_rel = f"rovers/{slug}/protocol.md"
    report_doc = rep_rel if check(rep_rel) else None
    journal_doc = jrn_rel if check(jrn_rel) else None
    protocol_doc = prt_rel if check(prt_rel) else None

    answer = ""
    return_reason = ""
    if report_doc:
        got = read_doc(rec, report_doc)
        if got:
            txt = got[1]
            answer = _md_section(txt, ("Answer", "一句话回答", "结论", "Summary"))
            return_reason = _md_section(txt, ("Why come back now", "为什么现在回来", "归来理由", "停止原因"))
    error = str(rec.get("abort_reason") or rec.get("last_wake_error") or "").strip()
    return {
        "goal": goal,
        "answer": answer,
        "return_reason": return_reason,
        "error": error,
        "report_doc": report_doc,
        "journal_doc": journal_doc,
        "protocol_doc": protocol_doc,
    }


def uncommitted(rec: dict) -> dict | None:
    """Uncommitted files in a live rover worktree (read-only via --no-optional-locks), or None when there is no
    worktree or git cannot be read. Returns {files, docs, code, other} (empty when clean)."""
    wt = Path(rec.get("worktree") or "")
    if not rec.get("worktree") or not wt.exists():
        return None
    try:
        text = gitops.git(wt, "--no-optional-locks", "-c", "core.quotepath=off", "status",
                          "--porcelain=v1", "-uall", strip=False)
    except Exception:
        return None
    files = []
    for ln in text.splitlines():
        if len(ln) < 4:
            continue
        xy, raw = ln[:2], ln[3:]
        if xy[0] == "D" or xy[1] == "D":
            continue
        if " -> " in raw:
            raw = raw.split(" -> ", 1)[1]
        if raw.startswith('"') and raw.endswith('"'):
            raw = raw[1:-1]
        files.append(raw)
    files = _unique(files)
    slug = rec.get("slug") or ""
    docs: dict[str, list[str]] = {}
    code, other = [], []
    for p in files:
        if is_key_doc(p, slug):
            docs.setdefault(Path(p).name, []).append(p)
        elif Path(p).parts and Path(p).parts[0] not in ("exps", "rovers"):
            code.append(p)
        else:
            other.append(p)
    return {"files": files, "docs": list(docs.items()), "code": code, "other": other}


def attach_facts(rec: dict, turns: list[dict]) -> list[str]:
    """Give each turn `facts`: what cape and git recorded in it, placed by time (from the turn's start to the next
    turn's start), never read from the text of a command. Returns the notes for what could not be read."""
    notes = []
    for t in turns:
        t["facts"] = {"submitted": [], "collected": 0, "commits": [], "landed": False}
    starts = [when(t["at"]) for t in turns]

    def at(iso):
        x = when(iso)
        i = max((i for i, s in enumerate(starts) if x and s and s <= x), default=None)
        return None if i is None else turns[i]["facts"]

    for j in _rover_jobs(rec):
        f = at(j["submitted_at"])
        if f:
            f["submitted"].append(j["exp_id"])
        f = at(j["collected_at"])
        if f:
            f["collected"] += 1
    commits = _commits(rec)
    if commits is None:
        notes.append("the rover's commits cannot be read from git: the outline shows no docs or code")
    for c in commits or []:
        f = at(c["at"])
        if f:
            f["commits"].append(c)
    f = at(rec.get("landed_at"))
    if f:
        f["landed"] = True
    return notes


def turn_outline(turn: dict, rec: dict | None = None) -> dict:
    """One turn for the top-of-page outline: the recorded facts (see attach_facts), the commands that failed, and
    the agent's last words. `docs`: (name, paths) of the key documents committed; `code`: the files committed
    outside exps/ and rovers/."""
    slug = (rec or {}).get("slug") or ""
    f = turn["facts"]
    files = _unique([p for c in f["commits"] for p in c["files"]])
    docs: dict[str, list[str]] = {}
    for p in files:
        if is_key_doc(p, slug):
            docs.setdefault(Path(p).name, []).append(p)
    says = [{"text": a["text"].strip(), "line": a["line"]} for a in turn["actions"]
            if a["kind"] == "say" and a["text"].strip()]
    return {
        "steps": len(turn["actions"]),
        "errors": [a["line"] for a in turn["actions"] if a["kind"] == "run" and a["exit"] not in (0, None)],
        "submitted": len(f["submitted"]), "experiments": _unique(f["submitted"]),
        "collected": f["collected"], "landed": f["landed"],
        "commits": f["commits"],
        "docs": list(docs.items()),
        "code": [p for p in files if Path(p).parts[0] not in ("exps", "rovers")],
        "say_count": len(says),
        "last_say": says[-1] if says else None,
    }


def activity(rec: dict) -> str:
    """A rover's status; for a flying one, its turn read without the lock (rover.turn_state(peek=True), the same
    facts `cape tower` reads with it)."""
    status = rec.get("status") or "?"
    if status != rover.ACTIVE:
        return status
    ts = rover.turn_state(rec, peek=True)
    return f"{status}, " + {None: "waiting", "running": "agent running", "spawning": "agent starting",
                            "orphaned": "agent left running", "interrupted": "turn interrupted"}.get(ts, ts)


def overview(rec: dict, turns: list[dict], now: dt.datetime | None = None) -> dict:
    """The numbers: turns, wall clock, agent time and the rest (waiting for jobs), tokens, cost, experiments."""
    now = now or dt.datetime.now().astimezone()
    flying = rec.get("status") == rover.ACTIVE
    start = when(rec.get("launched_at")) or (when(turns[0]["at"]) if turns else None)
    times = [x for t in turns for x in (when(t["at"]), when(t["ended"])) if x]
    end = now if flying else (max(times) if times else None)
    work = 0.0
    for i, t in enumerate(turns):
        a, b = when(t["at"]), when(t["ended"])
        if a and not b and flying and i == len(turns) - 1:
            b = now
        if a and b:
            work += (b - a).total_seconds()
    wall = (end - start).total_seconds() if start and end else None
    meta = _protocol(rec)
    budget = meta.get("budget") or {}
    spent, unit = _spent(rec)
    limit = protocol.amount(budget.get("cost"))
    return {
        "turns": len(turns),
        "start": start.isoformat() if start else None, "end": end.isoformat() if end else None,
        "wall_s": wall, "agent_s": work, "wait_s": (wall - work) if wall is not None else None,
        "running_now": flying and bool(turns) and not turns[-1]["ended"],
        "tokens": {k: sum(t["tokens"][k] or 0 for t in turns) for k in TOKENS},
        "spent": spent, "unit": unit or (limit[1] if limit else None), "budget": limit[0] if limit else None,
        "experiments": _experiments(rec), "max_experiments": budget.get("max_experiments"),
    }


def load(project: str, slug: str) -> dict | None:
    """Everything the rover page shows, or None if there is no such rover."""
    rec = rover.read(project, slug)
    if not rec:
        return None
    agent = (rec.get("agent") or {}).get("agent")
    log = rover.wake_log(project, slug)
    text = log.read_text(errors="replace") if log.exists() else ""
    turns = parse(text, codex=agent == "codex")
    notes = []
    if not log.exists():
        notes.append(f"no wake log at {log}")
    if agent != "codex":
        notes.append(f"this rover ran {agent}: only codex's output is read so far, so the turns show no actions")
    notes += attach_facts(rec, turns)
    return {"rec": rec, "activity": activity(rec), "wake_log": str(log), "journal": str(journal(rec)),
            "overview": overview(rec, turns), "turns": turns, "uncommitted": uncommitted(rec),
            "changes": diff_stats(rec), "jobs": _rover_jobs(rec), "notes": notes}


def rovers() -> list[dict]:
    """Every registered rover: the flying ones first, then the newest first."""
    recs = [r for r in rover.all_rovers() if r and r.get("project") and r.get("slug")]
    recs.sort(key=lambda r: r.get("launched_at") or "", reverse=True)
    recs.sort(key=lambda r: r.get("status") != rover.ACTIVE)
    return recs
