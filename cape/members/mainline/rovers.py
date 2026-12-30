"""What the mainline does with its rovers: launch, tell, abort, extend a landed one, and, once one is back, inspect, catch or salvage it.
The rover itself (its record, thread, turns, wakes, land) is cape.members.rover."""
from __future__ import annotations

from pathlib import Path

from cape import state
from cape.members.rover import (ACTIVE, agent_alive, agent_home, first_turn_broken, here, ignored_files, inbox,
                                path, protocol_on_main, read, spawn, thread_busy, thread_lock, turn_state, wake_log,
                                work_reasons, write)


def tell(start, slug: str, text: str) -> bool:
    """Leave the leader's message for an active rover; it goes, word for word, with its next wake. Returns True if a
    wake started now (the thread was free), False if the message waits for the current or first turn to finish."""
    from cape.lab_infra import job_pool
    from cape.errors import CapeError
    if not text.strip():
        raise CapeError("no message: cape tell <slug> \"<message>\"")
    proj, rec = here(start, slug)
    if rec["status"] != ACTIVE:
        raise CapeError(f"rover {rec['slug']} is {rec['status']}: only an active rover can be told")
    ts = turn_state(rec)
    if ts == "orphaned":
        raise CapeError(f"rover {rec['slug']}'s agent process (pid {rec['turn']['pid']}) is still running; "
                        "wait for it to exit before resuming")
    if first_turn_broken(rec):
        work = work_reasons(proj, rec)
        if not work:
            raise CapeError(f"rover {rec['slug']} failed to launch ({rec.get('last_wake_error') or 'first turn interrupted'}) "
                            f"with no work yet; relaunch with `cape launch {rec['slug']}`")
        if not rec.get("thread_id"):
            raise CapeError(f"rover {rec['slug']} failed during its first turn without a thread id, and already has work "
                            f"({'; '.join(work)}); cannot resume — commit any uncommitted files in {rec['worktree']} "
                            f"if needed, then use `cape abort {rec['slug']}` and `cape salvage {rec['slug']}`")
    with state.lock():
        notes = state.read_json(inbox(proj.name, rec["slug"]), []) or []
        state.write_json(inbox(proj.name, rec["slug"]), notes + [{"at": state.now(), "text": text.strip()}])
    if ts in ("running", "spawning") or not rec.get("thread_id") or thread_busy(proj.name, rec["slug"]):
        return False
    spawn("_wake", proj.name, rec["slug"])
    return True


def _clear_for_relaunch(proj, old: dict) -> None:
    """Remove a previous rover's worktree, branches and registry so it can be launched again, only if it is
    launch-failed/aborted/salvaged, idle (no live agent process), and has no new commits, uncommitted files or jobs."""
    import shutil
    from cape import gitops
    from cape.errors import CapeError

    slug = old["slug"]
    ts = turn_state(old)
    if ts == "orphaned":
        raise CapeError(f"rover {slug}'s agent process (pid {old['turn']['pid']}) is still running; "
                        "wait for it to exit before relaunching")
    if ts == "running":
        raise CapeError(f"rover {slug} is currently running; wait for its turn to finish")
    if old.get("status") == ACTIVE and not first_turn_broken(old):
        raise CapeError(f"rover {slug} is already registered ({path(proj.name, slug)})")
    if old.get("status") not in (ACTIVE, "aborted", "salvaged"):
        raise CapeError(f"rover {slug} is already registered ({old.get('status')}, {path(proj.name, slug)})")
    with thread_lock(proj.name, slug) as got:
        if not got:
            raise CapeError(f"rover {slug} is currently running; wait for its turn to finish")
        old = read(proj.name, slug) or old
        if agent_alive(old):
            raise CapeError(f"rover {slug}'s agent process (pid {old['turn']['pid']}) is still running; "
                            "wait for it to exit before relaunching")
        probs = work_reasons(proj, old)
        if probs:
            hint = (f"; resume with `cape tell {slug} \"...\"` or abort + salvage"
                    if old.get("status") == ACTIVE and old.get("thread_id") else "")
            raise CapeError(f"rover {slug} already has work and cannot be relaunched (" + "; ".join(probs) + ")" + hint)
        old_branch = old.get("branch") or proj.rover_branch(slug)
        old_wt = Path(old["worktree"])
        if old_wt.exists():
            gitops.git(proj.root, "worktree", "remove", "--force", str(old_wt))
        gitops.git(proj.root, "worktree", "prune", check=False)
        if gitops.remote_branch_exists(proj.root, old_branch):
            gitops.git(proj.root, "push", "-q", "origin", "--delete", old_branch)
        if gitops.branch_exists(proj.root, old_branch):
            gitops.git(proj.root, "branch", "-D", old_branch)
        for f in (path(proj.name, slug), inbox(proj.name, slug), wake_log(proj.name, slug)):
            f.unlink(missing_ok=True)
        shutil.rmtree(agent_home(proj.name, slug), ignore_errors=True)


def _fill(text: str, **kw) -> str:
    for k, v in kw.items():
        text = text.replace("{{" + k + "}}", str(v))
    return text


def launch(start, slug: str, research_loop: str | None = None, agent: str | None = None, model: str | None = None,
           effort: str | None = None, start_agent: bool = True) -> dict:
    """Send a rover out: from main's rovers/<slug>/protocol.md, a branch and worktree, the research loop's files, an
    agent home with only the loop's skills, the registry record; then the agent's first turn starts in the background."""
    from cape.members.rover import agents
    from cape import gitops
    from cape.lab_infra import job_pool
    from cape.members import protocol
    from cape.members.rover import research_loop as rl
    from cape.config import Project, check_slug
    from cape.errors import CapeError

    check_slug(slug)
    proj = Project.load(Path(start))
    root, main = proj.root, proj.main_branch
    rel = f"rovers/{slug}/protocol.md"
    if not gitops.ok(root, "cat-file", "-e", f"{main}:{rel}"):
        raise CapeError(f"{rel} is not on {main}: write the protocol and commit it to {main} first")
    meta, _ = protocol.split(gitops.git(root, "show", f"{main}:{rel}", strip=False), rel)
    errs = protocol.validate(meta, slug)
    if not errs and meta["cluster"] not in proj.clusters:
        errs.append(f"cluster {meta['cluster']!r} has no block under `clusters` in exps/project.yaml")
    if not errs:
        errs += _cluster_problems(proj, meta)
    if errs:
        raise CapeError(f"{rel} (on {main}) is not ready:\n  " + "\n  ".join(errs))
    loop = rl.load(research_loop or proj.cfg.get("default_research_loop") or "improve_method")
    ag = {**proj.default_agent, **{k: v for k, v in (("agent", agent), ("model", model), ("effort", effort)) if v}}
    if not ag.get("agent"):
        raise CapeError("which agent? --agent (or default_agent in exps/project.yaml)")
    agents.adapter(ag["agent"])
    old = read(proj.name, slug)
    if old:
        _clear_for_relaunch(proj, old)
    branch, wt = proj.rover_branch(slug), proj.rover_worktree(slug)
    if gitops.branch_exists(root, branch) or wt.exists():
        raise CapeError(f"branch {branch} or worktree {wt} already exists")
    base = gitops.git(root, "rev-parse", main)

    gitops.git(root, "worktree", "add", "-q", "-b", branch, str(wt), main)
    files = proj.rover_files(wt, slug)
    files.mkdir(parents=True, exist_ok=True)
    kw = {"slug": slug, "goal": meta.get("goal", "")}
    (files / "PROCEDURE.md").write_text(_fill(loop["procedure"].read_text(), **kw))
    for t in loop["templates"]:
        (files / t.name).write_text(_fill(t.read_text(), **kw))
    gitops.git(wt, "add", f"rovers/{slug}")
    gitops.git(wt, "commit", "-q", "--allow-empty", "-m", f"rover {slug}: launch (research loop {loop['name']})")
    launch_commit = gitops.head(wt)
    gitops.git(wt, "push", "-q", "-u", "origin", branch)

    home = agent_home(proj.name, slug)
    agents.make_home(ag["agent"], home, loop["skills"])
    now = state.now()
    rec = {"slug": slug, "project": proj.name, "root": str(root), "worktree": str(wt), "branch": branch,
           "base_commit": base, "status": ACTIVE, "protocol_version": str(meta.get("version")),
           "research_loop": {"name": loop["name"], "commit": gitops.git(rl.REPO, "rev-parse", "HEAD")},
           "launch_commit": launch_commit, "working_files": [t.name for t in loop["templates"]],
           "agent": ag, "agent_home": str(home), "thread_id": None, "launched_at": now,
           "turn": {"kind": "start", "started_at": now, "pid": None, "pid_started": None} if start_agent else None}
    write(rec)
    if start_agent:
        spawn("_start", proj.name, slug)
    return rec


def _cluster_problems(proj, meta: dict) -> list[str]:
    """What stops this rover from ever submitting to its cluster: the budget's unit is not what the cluster charges
    in, or main's exps/ENV.md has no environment `env` validated there."""
    from cape import gitops
    from cape.members import protocol
    from cape.lab_infra.clusters.interface import driver
    from cape.errors import CapeError
    from cape.lab_infra.records import envledger
    c, errs = meta["cluster"], []
    try:
        unit = driver(c).cost_unit()
    except CapeError as e:
        return [str(e)]
    cost = protocol.amount(meta["budget"].get("cost"))
    if cost and cost[1] != unit:
        errs.append(f"budget.cost is in {cost[1]}, but cluster {c} charges in {unit}")
    text = gitops.git(proj.root, "show", f"{proj.main_branch}:{envledger.LEDGER}", strip=False, check=False) or ""
    errs += envledger.usable_problems(None, str(meta["env"]), c, envledger.parse(text))
    return errs


def abort(start, slug: str, reason: str) -> dict:
    """Stop a rover: cancel its jobs, never wake it again. Its worktree and branch stay for you to look at."""
    from cape.lab_infra import job_pool
    from cape.lab_infra.clusters.interface import ACTIVE as JOB_ACTIVE, driver
    from cape.errors import CapeError

    if not reason.strip():
        raise CapeError("say why: --reason \"...\"")
    proj, rec = here(start, slug)
    with state.lock():
        rec = read(proj.name, slug) or rec
        if rec["status"] != ACTIVE:
            raise CapeError(f"rover {slug} is {rec['status']}, not active")
        # mark aborted under the shared lock (state.lock) before cancelling jobs, so no submit can slip in between
        rec.update(status="aborted", aborted_at=state.now(), abort_reason=reason.strip(), cancelled=[])
        write(rec)
        con = job_pool.db()
        rows = con.execute("SELECT * FROM jobs WHERE project=? AND rover=? AND status IN (?,?,?)",
                           (proj.name, slug, job_pool.PENDING, *JOB_ACTIVE)).fetchall()
        for cluster in {r["cluster"] for r in rows if r["status"] in JOB_ACTIVE}:
            driver(cluster).cancel([r["job_id"] for r in rows if r["cluster"] == cluster and r["job_id"]])
        for r in rows:
            con.execute("UPDATE jobs SET status='cancelled', detail='rover aborted', ended_at=?, woken_at=? WHERE id=?",
                        (state.now(), state.now(), r["id"]))
        con.commit()
        rec["cancelled"] = [r["run_id"] for r in rows]
        write(rec)
    return dict(rec, busy=thread_busy(proj.name, slug) or agent_alive(rec))


def _version(v) -> tuple:
    return tuple(int(x) for x in str(v).split("."))


def extend(start, slug: str, text: str | None = None) -> dict:
    """Extend a landed rover's mission: back to active on the same thread, worktree and branch, with a wake started
    now. The extension is written in main's protocol first (why, what to answer next, the budget, the leader's
    feedback on the last flight), so main's protocol must have a newer version than when the rover set out or was
    last extended. The wake carries, word for word, how main's protocol changed since then (git diff), and the
    leader's optional message. Each extension is kept in the record's `extensions` (when, the commit it had landed
    at, the protocol version, main's commit)."""
    from cape import gitops
    from cape.lab_infra import job_pool
    from cape.lab_infra.clusters.interface import ENDED
    from cape.errors import CapeError

    proj, rec = here(start, slug)
    with state.lock():
        rec = read(proj.name, slug) or rec
        if rec["status"] != "landed":
            gone = (": its worktree is gone; to go on from its work, launch a new rover whose protocol says so"
                    if rec["status"] in ("caught", "salvaged") else "")
            raise CapeError(f"rover {slug} is {rec['status']}: only a landed rover's mission can be extended{gone}")
        if not rec.get("thread_id"):
            raise CapeError(f"rover {slug} has no thread to resume")
        if not Path(rec["worktree"]).exists():
            raise CapeError(f"rover {slug}'s worktree {rec['worktree']} is gone")
        if agent_alive(rec) or thread_busy(proj.name, slug):
            raise CapeError(f"rover {slug}'s last turn is still running: wait for it to end")
        meta = protocol_on_main(proj, slug)
        version, budget = str(meta.get("version")), (meta.get("budget") or {}).get("cost")
        prev = (rec.get("extensions") or [{}])[-1]
        last = prev.get("protocol_version") or rec.get("protocol_version")
        if _version(version) <= _version(last):
            raise CapeError(f"main's rovers/{slug}/protocol.md is version {version}, not newer than {last} (when it "
                            f"{'was last extended' if rec.get('extensions') else 'set out'}): write the extension "
                            "into the protocol first (skill command-rovers), commit and push")
        main = gitops.git(proj.root, "rev-parse", proj.main_branch)
        diff = gitops.git(proj.root, "diff", prev.get("main_commit") or rec["base_commit"], main, "--",
                          f"rovers/{slug}/protocol.md", strip=False)
        rec["extensions"] = (rec.get("extensions") or []) + [
            {"at": state.now(), "landed_commit": rec.get("landed_commit"), "protocol_version": version,
             "main_commit": main}]
        rec["status"] = ACTIVE
        write(rec)
        notes = state.read_json(inbox(proj.name, slug), []) or []
        state.write_json(inbox(proj.name, slug), notes + [
            {"at": state.now(), "text": (text or "").strip(),
             "extend": {"n": len(rec["extensions"]), "from_version": last, "protocol_version": version,
                        "diff": diff}}])
    spent: dict = {}
    for j in job_pool.jobs("WHERE project=? AND rover=?", (proj.name, slug)):
        if j["status"] in ENDED and j["cost_unit"]:
            spent[j["cost_unit"]] = spent.get(j["cost_unit"], 0) + (j["cost"] or 0)
    spawn("_wake", proj.name, slug)
    return dict(rec, protocol_version=version, budget=budget, spent=spent)


# ---------------------------------------------------------------- inspect, catch, salvage
def _inside(path: str, patterns: list) -> bool:
    """Is `path` one of `patterns` (a file, a directory ending in /, or a glob)?"""
    import fnmatch
    for p in patterns or []:
        p = str(p)
        if path == p or fnmatch.fnmatch(path, p) or path.startswith(p.rstrip("/") + "/"):
            return True
    return False


def _diff_base(proj, rec: dict, tip: str) -> str:
    """Where to diff the rover's branch from: its merge-base with main (so merging main into the rover's branch does
    not count main's files as the rover's changes). Once caught, use the base recorded before the merge into main."""
    from cape import gitops
    if rec.get("diff_base"):
        return rec["diff_base"]
    if rec.get("status") == "caught":
        return rec["base_commit"]
    return gitops.git(proj.root, "merge-base", proj.main_branch, tip, check=False) or rec["base_commit"]


def _facts(proj, rec: dict) -> dict:
    """What inspect shows and catch / salvage check: mechanical facts from git, the records and the Pool."""
    from cape import gitops
    from cape.lab_infra import job_pool
    from cape.lab_infra.clusters.interface import ENDED
    from cape.lab_infra.records import model

    slug, wt, branch, main = rec["slug"], Path(rec["worktree"]), rec["branch"], proj.main_branch
    # a caught rover has no branch or worktree left: its last commit is caught_tip/landed_commit, its records are on main
    tip = (branch if gitops.ok(proj.root, "rev-parse", "--verify", "-q", branch)
           else rec.get("caught_tip") or rec.get("landed_commit") or branch)
    diff_base = _diff_base(proj, rec, tip)
    where = wt if wt.exists() else proj.root
    meta = protocol_on_main(proj, slug)
    mine = [e for e in model.all_experiments(where) if model.rover_of(e) == slug]
    own_dirs = [e["_dir"].relative_to(where).as_posix() + "/" for e in mine]
    own = own_dirs + [f"rovers/{slug}/", "exps/INDEX.md"]
    changed = [f for f in gitops.git(proj.root, "diff", "--name-only", diff_base, tip).splitlines() if f]
    code = [f for f in changed if not _inside(f, own) or f == f"rovers/{slug}/protocol.md"]   # main's copy rules
    scope = meta.get("scope") or {}
    outside = [f for f in code if not _inside(f, scope.get("allow") or []) or _inside(f, scope.get("deny") or [])]
    on_main = {e.get("exp_id") for e in model.all_experiments(proj.root)}
    jobs = job_pool.jobs("WHERE project=? AND rover=?", (proj.name, slug))
    spent: dict = {}
    for j in jobs:
        if j["status"] in ENDED and j["cost_unit"]:
            spent[j["cost_unit"]] = spent.get(j["cost_unit"], 0) + (j["cost"] or 0)
    counts: dict = {}
    for j in jobs:
        counts[j["status"]] = counts.get(j["status"], 0) + 1
    return {
        "slug": slug, "project": proj.name, "status": rec["status"], "branch": branch, "worktree": str(wt), "diff_base": diff_base,
        "agent": rec.get("agent") or {}, "research_loop": rec.get("research_loop") or {},
        "protocol_version": rec.get("protocol_version"), "budget": (meta.get("budget") or {}).get("cost"),
        "extensions": rec.get("extensions") or [],
        "spent": spent, "jobs": counts,
        "ahead": int(gitops.git(proj.root, "rev-list", "--count", f"{main}..{tip}")),
        "main_moved": int(gitops.git(proj.root, "rev-list", "--count", f"{rec['base_commit']}..{main}")),
        "experiments": [{"exp_id": e.get("exp_id"), "status": e.get("status"), "summary": e.get("summary") or "",
                         "dir": e["_dir"].relative_to(where).as_posix(), "on_main": e.get("exp_id") in on_main}
                        for e in mine],
        "code_stat": gitops.git(proj.root, "diff", "--stat", diff_base, tip, "--", *code,
                                strip=False).rstrip() if code else "",
        "code": code, "outside_scope": outside, "scope": scope,
        "dirty": gitops.git(wt, "status", "--porcelain", "--untracked-files=all") if wt.exists() else "",
        "ignored": ignored_files(wt),
    }


def inspect(start, slug: str) -> dict:
    """Read-only: the facts of a rover (any status), for deciding catch or salvage. Judges nothing."""
    proj, rec = here(start, slug)
    return _facts(proj, rec)


def _ready_main(proj) -> None:
    from cape import gitops
    from cape.errors import CapeError
    if gitops.current_branch(proj.root) != proj.main_branch:
        raise CapeError(f"{proj.root} is not on {proj.main_branch}: check it out first")
    if gitops.tracked_changes(proj.root):
        raise CapeError(f"{proj.root} has uncommitted changes to tracked files: commit or stash them first")


def _finish(proj, rec: dict, status: str, delete_branch: bool) -> list[str]:
    """After main has the rover's work and is pushed: index, push, remove the worktree (and the merged branch).
    Returns what could not be cleaned up."""
    from cape import gitops
    from cape.lab_infra.records import model
    model.write_index(proj.root)
    if gitops.git(proj.root, "status", "--porcelain", "--", "exps/INDEX.md"):
        gitops.git(proj.root, "add", "exps/INDEX.md")
        gitops.git(proj.root, "commit", "-q", "-m", f"{status} rover {rec['slug']}: rebuild INDEX")
    gitops.git(proj.root, "push", "-q", "origin", proj.main_branch)
    rec.update(status=status, **{f"{status}_at": state.now(), f"{status}_commit": gitops.head(proj.root)})
    write(rec)
    left = []
    wt = Path(rec["worktree"])
    if wt.exists() and not gitops.ok(proj.root, "worktree", "remove", str(wt)):
        left.append(f"worktree {wt} (git worktree remove refused)")
    if delete_branch:
        tip = gitops.git(proj.root, "rev-parse", rec["branch"], check=False)
        if not tip or not gitops.ok(proj.root, "merge-base", "--is-ancestor", tip, proj.main_branch):
            left.append(f"branch {rec['branch']} (its last commit is not on {proj.main_branch})")
            return left
        if gitops.remote_branch_exists(proj.root, rec["branch"]) and not gitops.ok(
                proj.root, "push", "-q", "origin", "--delete", rec["branch"]):
            left.append(f"branch {rec['branch']} on origin")
        if not gitops.ok(proj.root, "branch", "-d", rec["branch"]):
            left.append(f"local branch {rec['branch']}")
    return left


def catch(start, slug: str, allow_outside: list[str] | None = None) -> dict:
    """Merge a landed rover's code and all its records into main, push, then remove its worktree and its branch, here
    and on origin (everything on it is in main's history by then).
    Every file outside the protocol's scope must be named in `allow_outside` (you confirmed it), or nothing happens."""
    from cape import gitops
    from cape.errors import CapeError

    proj, rec = here(start, slug)
    if rec["status"] != "landed":
        raise CapeError(f"rover {rec['slug']} is {rec['status']}: only a landed rover is caught "
                        "(an aborted one can be salvaged)")
    _ready_main(proj)
    f = _facts(proj, rec)
    clash = [e["exp_id"] for e in f["experiments"] if e["on_main"]]
    if clash:
        raise CapeError(f"main already has experiments with these ids: {', '.join(clash)}")
    if f["dirty"]:
        raise CapeError(f"the worktree {f['worktree']} has uncommitted files: commit or remove them there first")
    unconfirmed = [p for p in f["outside_scope"] if p not in (allow_outside or [])]
    if unconfirmed:
        raise CapeError("files outside the protocol's scope, not confirmed (name each with --allow-outside <path> "
                        "once the leader agrees; to leave one out, revert it on the rover's branch first, or salvage "
                        "instead):\n  " + "\n  ".join(unconfirmed))
    msg = f"catch rover {rec['slug']}"
    caught_tip = gitops.git(proj.root, "rev-parse", rec["branch"])
    if not gitops.ok(proj.root, "merge", "--no-ff", "-q", "-m", msg, rec["branch"]):
        conflicts = gitops.git(proj.root, "diff", "--name-only", "--diff-filter=U").splitlines()
        if conflicts == ["exps/INDEX.md"]:                   # derived: rebuilt below
            from cape.lab_infra.records import model
            model.write_index(proj.root)
            gitops.git(proj.root, "add", "exps/INDEX.md")
            gitops.git(proj.root, "commit", "-q", "--no-edit")
        else:
            gitops.git(proj.root, "merge", "--abort", check=False)
            raise CapeError("the merge conflicts in: " + ", ".join(conflicts) + ". Nothing was merged. Merge "
                            f"{proj.main_branch} into {rec['branch']} in the rover's worktree, resolve, commit, push, "
                            "then catch again")
    rec.update(diff_base=f["diff_base"], caught_tip=caught_tip)
    left = _finish(proj, rec, "caught", delete_branch=True)
    return {**rec, "left": left, "merged_outside": f["outside_scope"]}


def salvage(start, slug: str) -> dict:
    """Bring only a landed or aborted rover's records into main: its experiment directories and rovers/<slug>/
    (journal, research, report). No code. Push, then remove its worktree; its branch stays (the code is only there)."""
    from cape import gitops
    from cape.errors import CapeError

    proj, rec = here(start, slug)
    if rec["status"] not in ("landed", "aborted"):
        raise CapeError(f"rover {rec['slug']} is {rec['status']}: land or abort it first")
    _ready_main(proj)
    # wait for any running turn (e.g. after abort) to finish committing its records before salvaging
    with thread_lock(proj.name, rec["slug"], blocking=True):
        cur = read(proj.name, rec["slug"]) or rec
        if agent_alive(cur):
            raise CapeError(f"rover {rec['slug']}'s agent process (pid {cur['turn']['pid']}) is still running; "
                            "wait for it to exit before salvaging")
        f = _facts(proj, rec)
        clash = [e["exp_id"] for e in f["experiments"] if e["on_main"]]
        if clash:
            raise CapeError(f"main already has experiments with these ids: {', '.join(clash)}")
        if f["dirty"]:
            raise CapeError(f"the worktree {f['worktree']} has uncommitted files: commit them there first "
                            "(salvage takes what is committed on the branch)")
        paths = [e["dir"] for e in f["experiments"]] + [f"rovers/{rec['slug']}"]
        gitops.git(proj.root, "checkout", rec["branch"], "--", *paths)
        gitops.git(proj.root, "checkout", "HEAD", "--", f"rovers/{rec['slug']}/protocol.md")   # main's copy stays
        from cape.lab_infra.records import model
        model.write_index(proj.root)
        gitops.git(proj.root, "add", "exps/INDEX.md")
        gitops.git(proj.root, "commit", "-q", "-m", f"salvage rover {rec['slug']}: records and rover files, no code")
        left = _finish(proj, rec, "salvaged", delete_branch=False)
    return {**rec, "left": left}
