"""A rover: its record in ~/.cape/rovers/<project>/<slug>.json, its thread and turns, its account in the Job Pool,
and landing. What the mainline does with rovers (launch, tell, abort, inspect, catch, salvage) is
cape.members.mainline, which this package never imports.

    {slug, project, root, worktree, status: active|landed|aborted|caught|salvaged, agent: {agent, model, effort}, thread_id,
     wake_failures, last_wake_error, last_woken_at, ...}
"""
from __future__ import annotations

import contextlib
import fcntl
from pathlib import Path

import os
import subprocess
import sys

from cape import gitops, state, yamlish
from cape.errors import CapeError
from cape.lab_infra.records import envledger

ACTIVE = "active"
MAX_WAKE_FAILURES = 3
SPAWN_GRACE_SECONDS = 15
PKG_ROOT = Path(__file__).resolve().parents[3]       # the repository: python -m cape runs from here


def key(project: str) -> str:
    return project.replace("/", "__")


def path(project: str, slug: str) -> Path:
    return state.home() / "rovers" / key(project) / f"{slug}.json"


def read(project: str, slug: str) -> dict | None:
    return state.read_json(path(project, slug))


def write(rec: dict) -> None:
    state.write_json(path(rec["project"], rec["slug"]), rec)


def patch(project: str, slug: str, **fields) -> dict | None:
    """Re-read the rover record under the shared lock (state.lock) and update only `fields`, so concurrent writes (e.g. abort while
    thread_id is recorded mid-turn) never clobber other fields such as `status`."""
    with state.lock():
        rec = read(project, slug)
        if not rec:
            return None
        rec.update(fields)
        write(rec)
        return rec


def patch_turn(project: str, slug: str, **fields) -> dict | None:
    """Under the shared lock (state.lock), update fields inside `rec['turn']` without touching other top-level fields."""
    with state.lock():
        rec = read(project, slug)
        if not rec or not isinstance(rec.get("turn"), dict):
            return rec
        rec["turn"] = {**rec["turn"], **fields}
        write(rec)
        return rec


def all_rovers() -> list[dict]:
    d = state.home() / "rovers"
    return [state.read_json(f) for f in sorted(d.glob("*/*.json"))] if d.exists() else []


def wake_log(project: str, slug: str) -> Path:
    return path(project, slug).with_suffix(".wake.log")


@contextlib.contextmanager
def thread_lock(project: str, slug: str, blocking: bool = False):
    """Held while the rover's thread runs (a wake, or you talking to it). Yields False if someone else holds it."""
    f = path(project, slug).with_suffix(".lock")
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "w") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def inbox(project: str, slug: str) -> Path:
    """The leader's messages not yet passed on: [{at, text}]. Read and written under the shared lock (state.lock)."""
    return path(project, slug).with_suffix(".inbox")


def thread_busy(project: str, slug: str) -> bool:
    with thread_lock(project, slug) as got:
        return not got


def pid_start_time(pid: int) -> str | None:
    """Start time of `pid` (for PID-reuse checks after a reboot), or None if the process is gone or a zombie."""
    import os, subprocess
    if not pid or pid <= 0:
        return None
    r = subprocess.run(["ps", "-o", "stat=,lstart=", "-p", str(pid)],
                       env={**os.environ, "LC_ALL": "C"}, capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    parts = r.stdout.strip().split(None, 1)
    if len(parts) < 2 or parts[0].startswith("Z"):
        return None
    return parts[1].strip()


def agent_alive(rec: dict | None) -> bool:
    """True if the agent child process recorded in `rec['turn']` is still running (matching PID and start time)."""
    turn = (rec or {}).get("turn") or {}
    pid = turn.get("pid")
    if not pid:
        return False
    cur = pid_start_time(int(pid))
    if not cur:
        return False
    expected = turn.get("pid_started")
    return bool(expected) and cur == expected


def holder_alive(rec: dict | None) -> bool:
    """True if the cape process that holds the thread lock for `rec['turn']` (it wrote itself there as `holder_pid`
    once it had the lock) still runs (matching PID and start time)."""
    turn = (rec or {}).get("turn") or {}
    pid = turn.get("holder_pid")
    cur = pid_start_time(int(pid)) if pid else None
    return bool(cur) and cur == turn.get("holder_started")


def turn_state(rec: dict | None, peek: bool = False) -> str | None:
    """State of `rec['turn']`: None | 'running' | 'spawning' | 'orphaned' | 'interrupted'.
    peek: decide 'running' from the lock holder's process instead of trying the lock, so nothing is opened for
    writing and a wake starting at that moment is never refused (for a read-only view). A turn written before
    holders were recorded counts as running while its agent runs."""
    import datetime as dt
    turn = (rec or {}).get("turn")
    if not isinstance(turn, dict):
        return None
    if peek:
        busy = holder_alive(rec) if "holder_pid" in turn else agent_alive(rec)
    else:
        busy = thread_busy(rec["project"], rec["slug"])
    if busy:
        return "running"
    if agent_alive(rec):
        return "orphaned"
    if turn.get("pid") is None:
        started = turn.get("started_at")
        if started:
            age = (dt.datetime.now().astimezone() - dt.datetime.fromisoformat(started)).total_seconds()
            if age < SPAWN_GRACE_SECONDS:
                return "spawning"
    return "interrupted"


def launch_failed(rec: dict) -> bool:
    """True when the first turn exited non-zero or produced no thread."""
    return bool(rec.get("launch_failed") or (
        not rec.get("thread_id") and (rec.get("wake_failures") or 0) >= MAX_WAKE_FAILURES))


def first_turn_broken(rec: dict | None, peek: bool = False) -> bool:
    """True when the first turn either exited with an error or was killed/interrupted before completing."""
    if not rec:
        return False
    return launch_failed(rec) or (turn_state(rec, peek) == "interrupted"
                                  and (rec.get("turn") or {}).get("kind") == "start")


def work_reasons(proj, rec: dict, readonly: bool = False) -> list[str]:
    """What existing work (jobs, commits beyond launch, uncommitted files) stops automatic relaunch.
    readonly: the Pool is opened read-only (git status never takes its optional index lock anyway)."""
    from cape import gitops
    from cape.lab_infra import job_pool
    slug = rec["slug"]
    probs = []
    jobs = job_pool.jobs("WHERE project=? AND rover=?", (proj.name, slug), readonly=readonly)
    if jobs:
        probs.append(f"has {len(jobs)} submitted job(s)")
    old_branch = rec.get("branch") or proj.rover_branch(slug)
    lc = rec.get("launch_commit")
    if gitops.branch_exists(proj.root, old_branch):
        tip = gitops.git(proj.root, "rev-parse", old_branch, check=False)
        if not lc or tip != lc:
            probs.append(f"branch {old_branch} has new commit(s)")
    old_wt = Path(rec["worktree"])
    if old_wt.exists() and gitops.git(old_wt, "--no-optional-locks", "status", "--porcelain", "--untracked-files=all"):
        probs.append(f"worktree {old_wt} has uncommitted or untracked files")
    return probs


def work_reasons_for_rec(rec: dict, readonly: bool = False) -> list[str]:
    """Best-effort work check from a registry record alone (for NEEDS YOU hints)."""
    from cape.config import Project
    try:
        return work_reasons(Project.load(Path(rec["root"])), rec, readonly)
    except Exception:
        return []


def agent_home(project: str, slug: str) -> Path:
    return path(project, slug).with_suffix(".agent")


def here(start, slug: str | None):
    from cape import gitops
    from cape.config import ROVER_BRANCH_PREFIX, Project
    from cape.errors import CapeError
    proj = Project.load(Path(start))
    if not slug:
        b = gitops.current_branch(gitops.toplevel(Path(start)))
        slug = b[len(ROVER_BRANCH_PREFIX):] if b.startswith(ROVER_BRANCH_PREFIX) else None
    rec = read(proj.name, slug) if slug else None
    if not rec:
        raise CapeError(f"no rover {slug!r} registered for {proj.name}" if slug else "which rover? give its slug")
    return proj, rec


def land(start, slug: str | None = None) -> dict:
    """The rover says it is done. Checks facts only (cape judges no content): every working file the research loop gave
    it was filled in, code and records are committed and pushed, its jobs have ended and its runs are collected. Then
    marks it landed: it is not woken any more."""
    from cape import gitops
    from cape.lab_infra import job_pool
    from cape.lab_infra.clusters.interface import ENDED
    from cape.errors import CapeError

    proj, rec = here(start, slug)
    slug = rec["slug"]
    if rec["status"] != ACTIVE:
        raise CapeError(f"rover {slug} is {rec['status']}, not active")
    wt = Path(rec["worktree"])
    probs = []
    for f in rec.get("working_files") or []:
        rel = f"rovers/{slug}/{f}"
        if not (wt / rel).exists():
            probs.append(f"{rel} is missing")
        elif gitops.ok(wt, "diff", "--quiet", rec["launch_commit"], "HEAD", "--", rel):
            probs.append(f"{rel} is still as launch wrote it: fill it in and commit")
    dirty = gitops.git(wt, "status", "--porcelain", "--untracked-files=all")
    if dirty:
        probs.append("uncommitted or untracked files in the worktree (git add -A, commit): "
                     + ", ".join(l[3:] for l in dirty.splitlines()[:5]))
    elif not gitops.git(wt, "branch", "-r", "--contains", gitops.head(wt)):
        probs.append(f"{rec['branch']} is not pushed: push it")
    mine = job_pool.jobs("WHERE project=? AND rover=?", (proj.name, slug))
    running = [j["run_id"] for j in mine if j["status"] not in ENDED]
    if running:
        probs.append(f"jobs not ended: {', '.join(running)}")
    uncollected = [j["run_id"] for j in mine if j["status"] in ENDED and j["run_dir"] and not j["collected_at"]]
    if uncollected:
        probs.append(f"runs not collected (cape collect --exp ...): {', '.join(uncollected)}")
    if probs:
        raise CapeError(f"rover {slug} cannot land yet:\n  " + "\n  ".join(probs))
    rec = patch(proj.name, slug, status="landed", landed_at=state.now(), landed_commit=gitops.head(wt)) or rec
    return dict(rec, ignored=ignored_files(wt))


SELF_CANCELLED = ("cancelled by the rover with cape cancel", "rover aborted")      # marked woken without a wake


CACHE_PARTS = ("__pycache__", ".pytest_cache", ".mypy_cache", ".ipynb_checkpoints", ".DS_Store")
CODE_SUFFIXES = (".py", ".pyx", ".sh", ".ipynb", ".r", ".jl", ".c", ".cc", ".cpp", ".h", ".cu", ".js", ".ts",
                 ".yaml", ".yml", ".toml", ".cfg", ".ini")


def ignored_files(wt: Path) -> dict:
    """Files git ignores in a worktree, so they were never committed, caches left out:
    {"code": source, tests and configs that should have been committed, "other": the rest, such as data put into the
    repository instead of under $DATA_ROOT/data/}. A fact for the catch; land does not refuse."""
    from cape import gitops
    if not wt.exists():
        return {"code": [], "other": []}
    out = gitops.git(wt, "ls-files", "--others", "--ignored", "--exclude-standard")
    files = [f for f in out.splitlines() if f and not f.endswith(".pyc") and not set(f.split("/")) & set(CACHE_PARTS)]
    code = [f for f in files if f.lower().endswith(CODE_SUFFIXES)]
    return {"code": code, "other": [f for f in files if f not in code]}




# ---------------------------------------------------------------- the rover in the Job Pool
def protocol_on_main(proj, slug: str) -> dict:
    """The front-matter of main's rovers/<slug>/protocol.md (the copy the tools read: a rover cannot change it)."""
    from cape.members import protocol
    rel = f"rovers/{slug}/protocol.md"
    text = gitops.git(proj.root, "show", f"{proj.main_branch}:{rel}", strip=False, check=False)
    return protocol.split(text, rel)[0] if text else {}


def account(proj, slug: str) -> dict:
    """The rover's account for a submit (cape.lab_infra.job_pool.submit), called under the shared lock: refused unless
    the rover is active; cluster, environment and budget from main's protocol; `rover_env` of main's
    exps/project.yaml as extra job environment (it wins over `env:`); main's exps/ENV.md as the shared environments."""
    rec = read(proj.name, slug)
    if rec and rec.get("status") != ACTIVE:
        if rec.get("status") == "aborted":
            raise CapeError(f"rover {slug} is aborted: the leader called it back; commit your records and stop")
        raise CapeError(f"rover {slug} is {rec.get('status')}, not active: not submitted")
    meta = protocol_on_main(proj, slug)
    text = gitops.git(proj.root, "show", f"{proj.main_branch}:exps/project.yaml", strip=False, check=False)
    rover_env = yamlish.loads(text, "main:exps/project.yaml").get("rover_env") if text else None
    if rover_env is not None and not isinstance(rover_env, dict):
        raise CapeError("main:exps/project.yaml: rover_env must be a {NAME: value} map")
    ledger = gitops.git(proj.root, "show", f"{proj.main_branch}:{envledger.LEDGER}", strip=False, check=False)
    return {"cluster": meta.get("cluster"), "env": meta.get("env"),
            "budget": (meta.get("budget") or {}).get("cost"), "budget_where": f"rovers/{slug}/protocol.md on main",
            "extra_env": rover_env or {}, "envs": envledger.parse(ledger or ""), "env_home": f"envs/{slug}"}


def lends_mainline_slot(root: Path, slug: str) -> bool:
    """Does the rover's protocol on main say `use_mainline_slot: true`? (cape.lab_infra.job_pool.tick asks.)"""
    from cape.config import Project
    return protocol_on_main(Project.load(Path(root)), slug).get("use_mainline_slot") is True


def spawn(op: str, project: str, slug: str) -> None:
    """Run `python -m cape <op> <project> <slug>` (_start or _wake) in the background, detached."""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(PKG_ROOT)] + [p for p in [env.get("PYTHONPATH")] if p])
    subprocess.Popen([sys.executable, "-m", "cape", op, project, slug], env=env, cwd=str(PKG_ROOT),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
