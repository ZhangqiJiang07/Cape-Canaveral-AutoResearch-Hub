"""The Job Pool: where every member's runs wait for a slot, run, and are accounted for.

Members put runs in with `cape submit`; `cape job-pool tick` (launchd, every 60 s; also after submit and tower)
moves them on, under the shared lock (state.lock; a round is skipped if another tick holds it):

    ask each cluster about its active jobs (one jobs() call per cluster) → record what changed in pool.db
    → fill free slots: prepare() the commit's snapshot, start() the run.

pool.db is the one source of what was submitted, where it runs, how it ended and what it cost.

The Pool knows owners, not members: a run's owner is the checkout it was submitted from (main: the mainline,
column `rover` NULL; a worktree on rover/<slug>: owner <slug>). What an owner may do comes with each submit as its
account (see submit), and whether an owner may take the mainline's slot comes with each tick (lends_mainline_slot);
both are worked out by cape.members, which this package never imports. Waking rovers is cape.members too.

Guards:
- An owner with a budget is checked once, at submit: what its ended jobs cost, plus the most its waiting and running
  jobs can cost (each to its time limit), plus the most this run can cost, must stay within the budget. Checking
  again before a start is not needed: a job never costs more than its worst case. A run cancelled after it was
  started counts at its worst case until a tick has read what it cost (_unsettled).
- The mainline keeps a slot on every cluster: other owners' runs never hold more than slots - 1 of it. Otherwise
  first come, first served; nothing is preempted. The free lane (`--free`) counts apart, against `free_slots`, by the
  same rule. An owner that lends_mainline_slot lets take that last slot may, while no mainline run waits for it in
  the same lane; a mainline run submitted after that waits until a slot frees (at most that run's --time).
"""
from __future__ import annotations

import fnmatch
import json
import os
import posixpath
import re
import sqlite3
import subprocess
from pathlib import Path

from cape import gitops, state
from cape.lab_infra.clusters.interface import ACTIVE, ENDED, JobState, ProjectRef, RunSpec, driver
from cape.config import Project
from cape.errors import CapeError, ClusterUnreachable
from cape.lab_infra.records import envledger, model

PENDING = "pending"              # in the pool, waiting for a slot
EVENTS = ENDED                   # the jobs whose end is a fact to hand to their owner (cape.members does)
TRIAL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    project TEXT NOT NULL, root TEXT NOT NULL, checkout TEXT NOT NULL, rover TEXT,
    exp_id TEXT NOT NULL, trial TEXT NOT NULL, run_id TEXT NOT NULL UNIQUE,
    cluster TEXT NOT NULL, spec TEXT NOT NULL,
    status TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
    job_id TEXT, run_dir TEXT,
    submitted_at TEXT NOT NULL, started_at TEXT, ended_at TEXT,
    cost REAL, cost_unit TEXT,
    woken_at TEXT, collected_at TEXT
);
"""


def db(readonly: bool = False) -> sqlite3.Connection | None:
    """The Pool's database. readonly: opened read-only, nothing created (None when there is no pool.db yet), for
    a view that must change nothing (monitor/)."""
    f = state.home() / "pool.db"
    if readonly:
        if not f.exists():
            return None
        con = sqlite3.connect(f"file:{f}?mode=ro", uri=True, timeout=30)
        con.row_factory = sqlite3.Row
        return con
    state.home().mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(f, timeout=30)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def _unsettled(row) -> bool:
    """Cancelled after it was started on its cluster, and a tick has not yet read how long it ran, so what it cost."""
    return row["status"] == "cancelled" and bool(row["job_id"]) and row["cost"] is None


def spec_of(row) -> RunSpec:
    s = RunSpec.from_json(json.loads(row["spec"]))
    s.run_dir = row["run_dir"]
    return s


# ---------------------------------------------------------------- submit
def submit(start, exp_id: str, trial: str, command: str, cluster: str | None = None,
           resources: dict | None = None, commit: str | None = None, account=None, env: str | None = None) -> dict:
    """Put one run of an experiment trial in the pool. The code must be committed and pushed: the run is of a commit.
    `commit`: the commit to run (the plan's implementation commit), which must be in this checkout's history;
    default HEAD. One plan's runs then share one snapshot, however many record commits come after it.

    `env`: the exps/ENV.md environment to run in; default the cluster's `default_env`. It must belong to the cluster; one
    not validated yet is allowed (its witness is run this way) and said in the row's "note".
    `account`: for a run whose owner is not the mainline (a checkout on rover/<slug>), a function called under the
    shared lock that returns the owner's account, or raises when the owner may not submit now:
        {cluster, env, budget: "<amount> <unit>", budget_where: where the budget is written, extra_env: {NAME: value},
         envs: the shared environments, whose entries the owner cannot change (envledger.parse),
         env_home: the folder under data_root for the environments it makes itself}
    A mainline run has no account: the project's default cluster and environment, no budget."""
    checkout = model.checkout_of(Path(start))
    proj = Project.load(checkout)
    model.find_exp(checkout, exp_id)
    if not TRIAL_RE.match(trial or ""):
        raise CapeError(f"bad trial name {trial!r}: letters, digits, '.', '_' and '-'")
    if not command.strip():
        raise CapeError("no command: cape submit --exp ... --trial ... -- <command>")
    if gitops.tracked_changes(checkout):
        raise CapeError("uncommitted changes to tracked files: commit (and push) first; a run is of a commit")
    head = gitops.head(checkout)
    if commit:
        sha = gitops.git(checkout, "rev-parse", "--verify", "-q", f"{commit}^{{commit}}", check=False)
        if not sha:
            raise CapeError(f"--commit {commit}: no such commit here")
        if not gitops.ok(checkout, "merge-base", "--is-ancestor", sha, head):
            raise CapeError(f"--commit {commit}: not in the history of this checkout's HEAD; run the commit of this "
                            "branch that the plan records")
        commit = sha
    else:
        commit = head
    if not gitops.git(checkout, "branch", "-r", "--contains", commit):
        raise CapeError(f"commit {commit[:12]} is not pushed to origin: push it first")
    origin = gitops.git(checkout, "remote", "get-url", "origin")
    owner = model.rover_here(checkout)
    if owner and account is None:
        raise CapeError(f"a run of {owner} needs its account: submit it with `cape submit`")
    cfg = model.project(checkout)
    with state.lock():
        acct = account() if owner else {}
        if owner and cluster and cluster != acct.get("cluster"):
            raise CapeError(f"{owner} runs on cluster {acct.get('cluster')} ({acct.get('budget_where') or 'its account'}),"
                            f" not {cluster}: leave out --cluster")
        cluster = cluster or acct.get("cluster") or proj.default_cluster
        binding = proj.binding(cluster)
        d = driver(cluster)                                # the cluster must be known
        if (resources or {}).get("free") and d.free_lane() is None:
            raise CapeError(f"cluster {cluster} has no free lane (no free_lane in its cluster.yaml): not submitted; "
                            "submit without --free")
        job_env = {**(cfg.get("env") or {}), **(acct.get("extra_env") or {})}
        name, note, activation = env or acct.get("env") or binding.get("default_env"), "", {}
        if name:
            entry, note = _environment(checkout, head, name, binding, acct if owner else None)
            activation = {"name": name, **envledger.activation(entry)}
            if env:
                note = "\n".join(x for x in (note, _check_env(entry, cluster)) if x)
        con = db()
        runs = [r["run_id"] for r in con.execute("SELECT run_id FROM jobs WHERE exp_id=? AND trial=?", (exp_id, trial))]
        n = 1 + max([int(r.rsplit("__r", 1)[1]) for r in runs] or [0])
        run_id = f"{exp_id}__{trial}__r{n:03d}"
        spec = RunSpec(project=ProjectRef(proj.name, origin, binding), exp_id=exp_id, trial=trial, run_id=run_id,
                       commit=commit, command=command, env=job_env,
                       resources={**(cfg.get("defaults") or {}), **(resources or {})}, activation=activation)
        line = _budget(con, proj.name, owner, acct, d, spec) if owner else ""
        con.execute("INSERT INTO jobs (project, root, checkout, rover, exp_id, trial, run_id, cluster, spec, status,"
                    " submitted_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (proj.name, str(proj.root), str(checkout), owner, exp_id, trial, run_id,
                     cluster, json.dumps(spec.to_json()), PENDING, state.now()))
        con.commit()
        row = dict(con.execute("SELECT * FROM jobs WHERE run_id=?", (run_id,)).fetchone())
    row["budget"], row["note"] = line, note
    return row


AMOUNT_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s+(\S+)\s*$")


def amount(value) -> tuple[float, str] | None:
    """'20000 SU' → (20000.0, 'SU'); a cost must carry its unit, so a bare number gives None."""
    m = AMOUNT_RE.match(value) if isinstance(value, str) else None
    return (float(m.group(1)), m.group(2)) if m else None


def _budget(con, project: str, owner: str, acct: dict, d, spec: RunSpec) -> str:
    """An owner's budget with this run added (one line). Raises when the run would take it over the budget."""
    where = acct.get("budget_where") or f"the account of {owner}"
    limit = amount(acct.get("budget"))
    if not limit:
        raise CapeError(f"{where} has no budget (an amount with its unit, e.g. \"2000 SU\"): not submitted")
    worst, unit = d.cost(spec)
    if unit != limit[1]:
        raise CapeError(f"the budget in {where} is in {limit[1]}, but cluster {d.name} charges in {unit}: "
                        "not submitted")
    rows = con.execute("SELECT * FROM jobs WHERE project=? AND rover=?", (project, owner)).fetchall()
    used = sum(r["cost"] or 0 for r in rows if r["status"] in ENDED)
    flight = sum(driver(r["cluster"]).cost(spec_of(r))[0] for r in rows
                 if r["status"] in (PENDING, *ACTIVE) or _unsettled(r))
    left = limit[0] - used - flight
    line = (f"budget {limit[0]:g} {unit}: used {used:g}; waiting or running, at most {flight:g}; "
            f"this run, at most {worst:g}; left after it {left - worst:g}")
    if worst > left:
        raise CapeError(f"not submitted: this run would go over the budget ({line}). A run costs at most its rate "
                        "times its GPUs times its --time")
    return line


def _environment(checkout: Path, commit: str, name: str, binding: dict, acct: dict | None) -> tuple[dict, str]:
    """The entry of environment `name`, and a line to show ("" if none). From exps/ENV.md at `commit` (HEAD: the ledger
    is a record, its latest entry is the one that was validated). For an owner with an account, a shared environment is
    always the account's entry, whatever its own branch says; one it made itself must live in its env_home."""
    text = gitops.git(checkout, "show", f"{commit}:{envledger.LEDGER}", strip=False, check=False)
    here = envledger.find(envledger.parse(text or ""), name)
    shared = envledger.find((acct or {}).get("envs") or [], name)
    if shared:
        changed = here and envledger.activation(here) != envledger.activation(shared)
        return shared, (f"note: {name} is a shared environment: main's entry is used, not the changed one on this branch"
                        if changed else "")
    if here is None:
        raise CapeError(f"{envledger.LEDGER} at {commit[:12]} has no environment {name!r}: record it there, "
                        "commit and push first")
    if acct is not None:
        home = posixpath.join(str(binding.get("data_root") or ""), acct.get("env_home") or "")
        for k in ("conda", "venv"):
            if here.get(k) and not posixpath.normpath(here[k]).startswith(home.rstrip("/") + "/"):
                raise CapeError(f"environment {name} is not on main, so it is your own, and its {k} must be in {home}/ "
                                f"(written like that), not {here[k]}: not submitted")
    return here, ""


def _check_env(env: dict, cluster: str) -> str:
    """An environment chosen with --env: refused if it is another cluster's; a line to show if it is not validated."""
    if env.get("where") != cluster:
        raise CapeError(f"environment {env['name']} is on {env.get('where')} ({envledger.LEDGER}), not on {cluster}: "
                        "not submitted")
    probs = envledger.problems(env)
    return "note: this environment is not validated yet: " + "; ".join(probs) if probs else ""


def cancel(start, run_ids: list[str]) -> list[str]:
    """Withdraw pending runs and cancel active jobs of this project. Inside a rover's worktree, only that rover's runs;
    a rover is not woken for a run it cancelled itself."""
    checkout = model.checkout_of(Path(start))
    proj, slug = Project.load(checkout), model.rover_here(checkout)
    done = []
    with state.lock():
        con = db()
        for run_id in run_ids:
            r = con.execute("SELECT * FROM jobs WHERE run_id=? AND project=?", (run_id, proj.name)).fetchone()
            if not r:
                raise CapeError(f"no run {run_id} in project {proj.name}")
            if slug and r["rover"] != slug:
                raise CapeError(f"{run_id} is not a run of rover {slug}")
            if r["status"] not in (PENDING, *ACTIVE):
                raise CapeError(f"{run_id} has already ended ({r['status']})")
            if r["status"] in ACTIVE:
                driver(r["cluster"]).cancel([r["job_id"]])
            # who cancelled is in the detail: an owner's own cancel is never handed to it (cape.members.rover
            # SELF_CANCELLED); the leader's is, with the batch
            who = "the rover" if slug else "the leader"
            con.execute("UPDATE jobs SET status='cancelled', detail=?, ended_at=?, woken_at=? WHERE id=?",
                        (f"cancelled by {who} with cape cancel", state.now(), state.now() if slug else None, r["id"]))
            con.commit()
            done.append(run_id)
    return done


# ---------------------------------------------------------------- tick
def last_tick_file():
    """When `cape job-pool tick` (the command launchd runs every 60 s) last ran; ticks inside submit and tower don't
    count, so `cape tower` can tell whether the Job Pool runs on its own."""
    return state.home() / "logs" / "last_scheduled_tick"


def mark_scheduled_tick() -> None:
    f = last_tick_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(state.now() + "\n")


def tick(lends_mainline_slot=None) -> dict | None:
    """One round: poll the clusters, then fill free slots. None if another tick holds the lock.
    `lends_mainline_slot(root, owner) -> bool`: may this owner of the project at `root` take the mainline's last slot
    (asked once per owner in a round; without it, no owner may)."""
    out = {"changed": [], "started": [], "unreachable": {}}
    with state.lock(blocking=False) as got:
        if not got:
            return None
        con = db()
        _poll(con, out)
        _fill(con, out, lends_mainline_slot)
        con.commit()
    return out


def _poll(con, out) -> None:
    rows = con.execute(f"SELECT * FROM jobs WHERE status IN ({','.join('?' * len(ACTIVE))})"
                       " OR (status='cancelled' AND job_id IS NOT NULL AND cost IS NULL)", ACTIVE).fetchall()
    for cluster in sorted({r["cluster"] for r in rows}):
        mine = [r for r in rows if r["cluster"] == cluster]
        try:
            d = driver(cluster)
            states = d.jobs([r["job_id"] for r in mine])
        except (CapeError, OSError) as e:
            out["unreachable"][cluster] = str(e)
            continue
        for r in mine:
            st = states.get(r["job_id"]) or JobState("lost", "the cluster does not know this job")
            if _unsettled(r):                                  # it stays cancelled, as cancel() recorded it
                if st.status in ENDED and st.status != "lost":   # lost: how long it ran is not known; ask again
                    cost, unit = d.cost(spec_of(r), st)
                    con.execute("UPDATE jobs SET cost=?, cost_unit=? WHERE id=?", (cost, unit, r["id"]))
                continue
            if (st.status, st.detail) == (r["status"], r["detail"]):
                continue
            if st.status in ENDED:
                cost, unit = d.cost(spec_of(r), st)
                con.execute("UPDATE jobs SET status=?, detail=?, ended_at=?, cost=?, cost_unit=? WHERE id=?",
                            (st.status, st.detail, state.now(), cost, unit, r["id"]))
            else:
                con.execute("UPDATE jobs SET status=?, detail=? WHERE id=?", (st.status, st.detail, r["id"]))
            out["changed"].append((r["run_id"], st.status))


def _lane(row) -> str:
    return "free" if json.loads(row["spec"]).get("resources", {}).get("free") else "paid"


def _may_use_mainline_slot(row, seen: dict, lends) -> bool:
    """May this run's owner take the mainline's last slot? Asked once per owner in a round (`seen`)."""
    k = (row["root"], row["rover"])
    if k not in seen:
        try:
            seen[k] = bool(lends and lends(Path(row["root"]), row["rover"]))
        except (CapeError, OSError):
            seen[k] = False
    return seen[k]


def _fill(con, out, lends) -> None:
    pending = con.execute("SELECT * FROM jobs WHERE status=? ORDER BY id", (PENDING,)).fetchall()
    borrow = {}
    for cluster in sorted({r["cluster"] for r in pending}):
        if cluster in out["unreachable"]:
            continue
        try:
            d = driver(cluster)
            cap = d.capacity()
        except (CapeError, OSError) as e:
            out["unreachable"][cluster] = str(e)
            continue
        active = con.execute(f"SELECT rover, spec FROM jobs WHERE cluster=? AND status IN ({','.join('?' * len(ACTIVE))})",
                             (cluster, *ACTIVE)).fetchall()
        lanes = {}                                            # lane → [slots, active, of them rovers']
        for lane, key in (("paid", "slots"), ("free", "free_slots")):
            mine = [a for a in active if _lane(a) == lane]
            lanes[lane] = [cap[key], len(mine), sum(1 for a in mine if a["rover"])]
        mine = [r for r in pending if r["cluster"] == cluster]
        waiting = {"paid": 0, "free": 0}                      # mainline runs not yet reached in this pass
        for r in mine:
            if not r["rover"]:
                waiting[_lane(r)] += 1
        for r in mine:
            if not r["rover"]:
                waiting[_lane(r)] -= 1
            slots, used, rovers = lanes[_lane(r)]
            if used >= slots:
                continue
            if r["rover"] and rovers >= slots - 1:           # the last slot of each lane is the mainline's,
                if waiting[_lane(r)] or not _may_use_mainline_slot(r, borrow, lends):   # unless it is lent
                    continue
            spec = spec_of(r)
            try:
                spec.snapshot = d.prepare(spec.project, spec.commit)
                job_id, run_dir = d.start(spec)
            except ClusterUnreachable as e:                   # still pending: try again next tick
                out["unreachable"][cluster] = str(e)
                break
            except (CapeError, OSError) as e:
                con.execute("UPDATE jobs SET status='failed', detail=?, ended_at=? WHERE id=?",
                            (f"could not start: {e}"[:500], state.now(), r["id"]))
                out["changed"].append((r["run_id"], "failed"))
                continue
            spec.run_dir = run_dir
            con.execute("UPDATE jobs SET status='queued', job_id=?, run_dir=?, spec=?, started_at=? WHERE id=?",
                        (job_id, run_dir, json.dumps(spec.to_json()), state.now(), r["id"]))
            lanes[_lane(r)][1] += 1
            lanes[_lane(r)][2] += 1 if r["rover"] else 0
            out["started"].append(r["run_id"])


# ---------------------------------------------------------------- collect
def collect(start, exp_id: str, run_id: str | None = None) -> list[tuple[str, Path, list[str], list[str]]]:
    """Copy the small records of an experiment's ended runs into exps/: <exp>/trials/<trial>/<run_id>/.
    A run is collected once; name it with run_id to collect it again. Per run: (run_id, dest, files kept, files left
    out because the project's git ignores them)."""
    checkout = model.checkout_of(Path(start))
    e = model.find_exp(checkout, exp_id)
    rules = model.collect_rules(model.project(checkout), e)
    con = db()
    q = f"SELECT * FROM jobs WHERE exp_id=? AND status IN ({','.join('?' * len(EVENTS))})"
    args = [exp_id, *EVENTS]
    if run_id:
        q, args = q + " AND run_id=?", args + [run_id]
    else:
        q += " AND collected_at IS NULL"
    got = []
    for r in con.execute(q + " ORDER BY id", args).fetchall():
        dest = e["_dir"] / "trials" / r["trial"] / r["run_id"]
        dest.mkdir(parents=True, exist_ok=True)
        files = driver(r["cluster"]).fetch(spec_of(r), dest, rules) if r["run_dir"] else []
        ignored = _drop_ignored(checkout, dest, files)
        files = [f for f in files if f not in ignored]
        rec = {k: r[k] for k in ("run_id", "status", "detail", "cluster", "job_id", "run_dir", "submitted_at",
                                 "started_at", "ended_at", "cost", "cost_unit")}
        rec["commit"] = spec_of(r).commit
        state.write_json(dest / "run_state.json", rec)
        con.execute("UPDATE jobs SET collected_at=? WHERE id=?", (state.now(), r["id"]))
        got.append((r["run_id"], dest, files, ignored))
    con.commit()
    return got


def _drop_ignored(checkout: Path, dest: Path, files: list[str]) -> list[str]:
    """Delete again the fetched files that the project's git ignores (e.g. a `*.lock` its training writes): they can
    never be committed into exps/, and left in the worktree they read as data put into the repository (cape inspect).
    Returns them, relative to `dest`."""
    if not files:
        return []
    rel = {os.path.relpath(dest / f, checkout): f for f in files}
    p = subprocess.run(["git", "-C", str(checkout), "check-ignore", "--stdin", "-z"], input="\0".join(rel) + "\0",
                       capture_output=True, text=True)
    out = [rel[x] for x in p.stdout.split("\0") if x in rel]
    for f in out:
        path = dest / f
        path.unlink()
        for d in path.parents:                            # and the folders that are now empty, up to dest
            if d == dest or not d.is_relative_to(dest) or any(d.iterdir()):
                break
            d.rmdir()
    return out


# ---------------------------------------------------------------- clean
def clean(start, exp_id: str, apply: bool = False, whole: bool = False) -> dict:
    """Delete a finished experiment's large run artifacts, and the snapshots of its commits, on each cluster.

    Only for an experiment that is concluded or abandoned, with every run ended and collected. Per trial:
    a trial whose name matches project.yaml `smoke_trials` (a glob; only if the project sets one) keeps only its records; a trial whose last run is done
    (or any trial of an abandoned experiment) also keeps what `retention_keep` names; a trial whose last run did not
    finish is left alone, it may still be resumed. With `whole` (the leader's choice, `--all`) every run dir of every
    trial is removed entirely, records included: they were collected into exps/ first. A snapshot still used by a
    job pending, queued or running is left alone.
    Without `apply` nothing is deleted. Returns {cluster: cape-run's report}, plus `skipped` trials.
    """
    checkout = model.checkout_of(Path(start))
    e = model.find_exp(checkout, exp_id)
    cfg = model.project(checkout)
    if e.get("status") not in ("concluded", "abandoned"):
        raise CapeError(f"{exp_id} is {e.get('status')}: clean only a concluded or abandoned experiment")
    keep = model.retention_rules(cfg, e)
    smoke = cfg.get("smoke_trials")
    rows = jobs("WHERE exp_id=? AND project=?", (exp_id, Project.load(checkout).name))
    waiting = [r["run_id"] for r in rows if r["status"] not in EVENTS or (r["run_dir"] and not r["collected_at"])]
    if waiting:
        raise CapeError("runs not yet ended and collected: " + ", ".join(waiting) + " (cape collect first)")
    out = {"skipped": []}
    for cluster in sorted({r["cluster"] for r in rows}):
        mine = [r for r in rows if r["cluster"] == cluster]
        runs = {}
        for trial in sorted({r["trial"] for r in mine}):
            chain = [r for r in mine if r["trial"] == trial]
            if whole:
                rule = None
            elif smoke and fnmatch.fnmatch(trial, str(smoke)):
                rule = None
            elif chain[-1]["status"] == "done" or e.get("status") == "abandoned":
                rule = keep
            else:
                out["skipped"].append((trial, chain[-1]["run_id"], chain[-1]["status"]))
                continue
            runs.update({r["run_dir"]: rule for r in chain if r["run_dir"]})
        live = {spec_of(r).commit for r in jobs(f"WHERE cluster=? AND status IN ({','.join('?' * (len(ACTIVE) + 1))})",
                                                 (cluster, PENDING, *ACTIVE))}
        commits = sorted({spec_of(r).commit for r in mine if r["run_dir"]} - live)
        out[cluster] = driver(cluster).clean(spec_of(mine[-1]).project, runs, commits, apply, whole)
    if apply:
        log = e["_dir"] / "clean_log.json"
        entries = state.read_json(log, [])
        entries.append({"at": state.now(), "all": whole, "keep": keep, "smoke_trials": smoke, "result": out})
        state.write_json(log, entries)
    return out


def jobs(where: str = "", args: tuple = (), readonly: bool = False) -> list[dict]:
    if not readonly:
        return [dict(r) for r in db().execute("SELECT * FROM jobs " + where + " ORDER BY id", args).fetchall()]
    con = db(readonly=True)
    if con is None:
        return []
    try:
        return [dict(r) for r in con.execute("SELECT * FROM jobs " + where + " ORDER BY id", args).fetchall()]
    finally:
        con.close()


# ---------------------------------------------------------------- the Pool, read-only
def _hours_ago(iso: str | None) -> float:
    if not iso:
        return float("inf")
    import datetime as dt
    return (dt.datetime.now().astimezone() - dt.datetime.fromisoformat(iso)).total_seconds() / 3600


def view(owner: str | None = None, project: str | None = None, hours: float = 24) -> str:
    """`cape jobs`: each cluster's slots in use (everyone's runs), then the jobs waiting or running and those that ended
    in the last `hours`. With owner (and project): only that owner's jobs. Reads no cluster."""
    rows = jobs()
    live = [r for r in rows if r["status"] in (PENDING, *ACTIVE)]
    lines = ["SLOTS"]
    for cluster in sorted({r["cluster"] for r in live}):
        try:
            cap = driver(cluster).capacity()
        except (CapeError, OSError) as e:
            lines.append(f"  {cluster}: {e}")
            continue
        parts = []
        for lane, key in (("paid", "slots"), ("free", "free_slots")):
            mine = [r for r in live if r["cluster"] == cluster and r["status"] in ACTIVE and _lane(r) == lane]
            waiting = sum(1 for r in live if r["cluster"] == cluster and r["status"] == PENDING and _lane(r) == lane)
            if cap[key] or mine or waiting:
                parts.append(f"{lane} {len(mine)}/{cap[key]} in use, {waiting} waiting")
        lines.append(f"  {cluster}: " + "; ".join(parts))
    if len(lines) == 1:
        lines.append("  (no job waiting or running)")
    shown = [r for r in rows if not owner or (r["rover"] == owner and (not project or r["project"] == project))]
    lines.append("JOBS" + (f" of {owner}" if owner else ""))
    now = [r for r in shown if r["status"] in (PENDING, *ACTIVE)]
    ended = [r for r in shown if r["status"] in ENDED and _hours_ago(r["ended_at"]) < hours]
    for r in now + ended:
        who = "" if owner else f"{r['rover'] or 'mainline':<16} "
        detail = f"  ({r['detail']})" if r["detail"] else ""
        lines.append(f"  {r['status']:<9} {r['cluster']:<10} {who}{r['run_id']}{detail}")
    if not now and not ended:
        lines.append(f"  (none waiting or running, none ended in the last {hours:g} h)")
    return "\n".join(lines)
