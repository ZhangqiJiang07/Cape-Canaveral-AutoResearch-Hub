"""cape: the lab's infrastructure. You hold the mainline; rovers go out to explore a question and are caught when they
come back.
"""
from __future__ import annotations

import argparse
import os
import shlex
import shutil
import sys
from pathlib import Path

from cape import __version__
from cape.errors import CapeError

# Every command, by who uses it. `cape -h` lists them this way.
GROUPS = [
    ("experiments: every member (cape.lab_infra)", [
        ("exps", "the experiment records: new, set, list, check, index; archive and clean are the mainline's (`cape exps -h`)"),
        ("submit", "put a run of an experiment in the Job Pool (from main, or from a rover's worktree: that rover's)"),
        ("collect", "copy an experiment's ended runs' records into exps/"),
        ("cancel", "withdraw a waiting run or cancel a job"),
        ("jobs", "the Job Pool: slots in use on each cluster, jobs waiting, running and ended in the last 24 h"),
        ("cluster", "the clusters cape knows: slots, prices, free lane (`cape cluster show`)"),
    ]),
    ("a rover's own (cape.members.rover)", [
        ("land", "the rover is done: check its report, code, jobs and runs are in, and mark it landed"),
    ]),
    ("views for you, read-only (cape.members.mainline)", [
        ("tower", "one screen: what needs you, what runs, the rovers"),
        ("inspect", "a rover's facts before catch or salvage: spend, experiments, code changed, files outside its scope"),
    ]),
    ("the mainline's: refused inside a rover's worktree (cape.members.mainline)", [
        ("init", "bring a project in: write or check exps/project.yaml and exps/ENV.md; or take it out (--remove)"),
        ("launch", "send a rover out from main's rovers/<slug>/protocol.md"),
        ("tell", "leave a message for an active rover (it goes with its next wake)"),
        ("abort", "stop a rover"),
        ("extend", "extend a landed rover's mission: back to work on its thread, with your message"),
        ("catch", "merge a landed rover's code and records into main"),
        ("salvage", "bring only a rover's records into main, no code"),
        ("job-pool", "run one round of the Job Pool (`cape job-pool tick`; launchd runs it every 60 s)"),
    ]),
]
MAINLINE_ONLY = {name for group, cmds in GROUPS if group.startswith("the mainline's") for name, _ in cmds}
MAINLINE_ONLY_EXPS = {"clean", "archive", "unarchive"}     # `cape exps <these>` change records that are not the rover's
ROVER_ENV = "CAPE_ROVER"                                   # set in a rover agent's environment (cape.members.rover.agents)


def _help() -> str:
    lines = [__doc__.strip(), "", "usage: cape <command> [options]   (cape <command> -h for its options)"]
    for group, cmds in GROUPS:
        lines += ["", group + ":"] + [f"  {name:<9} {text}" for name, text in cmds]
    return "\n".join(lines)


def _rover_here(argv) -> str | None:
    """The rover this command runs for, if any: a rover's agent (its environment says so), or a checkout (-C, else
    the current directory) on a rover/<slug> branch."""
    if os.environ.get(ROVER_ENV):
        return os.environ[ROVER_ENV]
    from cape import gitops
    from cape.config import ROVER_BRANCH_PREFIX
    where = argv[argv.index("-C") + 1] if "-C" in argv[:-1] else "."
    try:
        b = gitops.current_branch(gitops.toplevel(Path(where)))
    except (CapeError, OSError):
        return None
    return b[len(ROVER_BRANCH_PREFIX):] if b and b.startswith(ROVER_BRANCH_PREFIX) else None


def _exps_op(rest: list) -> str | None:
    """The subcommand of `cape exps ...` (-C <dir> may come before it)."""
    i = 0
    while i < len(rest):
        if rest[i] == "-C":
            i += 2
        elif rest[i].startswith("-"):
            i += 1
        else:
            return rest[i]
    return None


def _refused_in_rover(cmd: str, rest: list) -> str | None:
    op = _exps_op(rest) if cmd == "exps" else None
    if cmd in MAINLINE_ONLY or op in MAINLINE_ONLY_EXPS:
        slug = _rover_here(rest)
        if slug:
            what = f"exps {op}" if cmd == "exps" else cmd
            return (f"`cape {what}` is the mainline's: refused for rover {slug} "
                    "(it changes what is not the rover's own; the leader does it)")
    return None


def _exps(argv) -> int:
    from cape.lab_infra.records import commands
    return commands.main(argv)


def _init(argv) -> int:
    from cape.lab_infra.records import init
    ap = argparse.ArgumentParser(prog="cape init", description=init.__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-C", dest="cwd", default=".", help="project checkout (default: current dir)")
    ap.add_argument("--cluster", help="a new project: the cluster it runs on")
    ap.add_argument("--env", help="a new project: the name of its first exps/ENV.md environment "
                    "(default 'default')")
    ap.add_argument("--apply", action="store_true", help="write the changes and register the project")
    ap.add_argument("--remove", metavar="AREA/PROJECT", help="delete this project's registration; its files stay")
    a = ap.parse_args(argv)
    if a.remove:
        from cape.members import rover
        reg = init.remove(a.remove, [r["slug"] for r in rover.all_rovers() if r and r.get("project") == a.remove
                                     and r.get("status") in (rover.ACTIVE, "landed")])
        print(f"removed {a.remove} from {reg}. Its files, its data on the clusters and its job history are untouched.")
        return 0
    p = init.plan(a.cwd, a.cluster, a.env)
    print(p.diff() or f"{p.name}: nothing to change")
    for n in p.notes:
        print("note:", n)
    if not a.apply:
        if p.changes:
            print("dry run: nothing written. Re-run with --apply to write these files"
                  + (" and register the project." if p.complete else "."))
        return 0
    reg = init.apply(p)
    if reg is None:
        print(f"wrote {len(p.changes)} file(s); not registered yet: fill in every FILL: value, then run "
              "`cape init --apply` again. Review and commit the files yourself.")
    else:
        print(f"wrote {len(p.changes)} file(s); registered {p.name} in {reg}. Review and commit them yourself.")
    return 0


def _submit(argv) -> int:
    from cape import members
    from cape.lab_infra.clusters.interface import job_interface_help
    ap = argparse.ArgumentParser(prog="cape submit", usage="cape submit --exp <exp_id> --trial <trial> [options] -- <command ...>",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=job_interface_help(),
                                 description="Put one run of an experiment trial in the Job "
                                 "Pool. Run it in the checkout whose commit should run: main (mainline) or a rover's "
                                 "worktree (the run is that rover's). The commit must be pushed. To submit many runs, call it "
                                 "once per run, one after another (a shell loop is fine): the Job Pool takes a lock "
                                 "while it writes, so calls never clash.")
    ap.add_argument("-C", dest="cwd", default=".")
    ap.add_argument("--exp", required=True)
    ap.add_argument("--trial", required=True)
    ap.add_argument("--cluster", help="default: the project's default_cluster")
    ap.add_argument("--env", help="the environment to run in, by its name in exps/ENV.md; it must be one on this cluster "
                    "(default: the cluster's default_env in exps/project.yaml; for a rover, its protocol's env). "
                    "A rover may use any environment on main, as main defines it, and its own, made in "
                    "<data_root>/envs/<slug>/ and recorded in exps/ENV.md on its branch")
    ap.add_argument("--gpus", type=int)
    ap.add_argument("--gpu", help="GPU model")
    ap.add_argument("--cpus", type=int, help="CPUs, for a job without GPUs (--gpus 0)")
    ap.add_argument("--time", help="time limit")
    ap.add_argument("--commit", help="the commit to run, as the plan's implementation record gives it (default: HEAD); "
                    "it must be pushed and in this checkout's history. Runs of one commit share one code snapshot")
    ap.add_argument("--free", action="store_true", help="the cluster's free lane: costs nothing, but the job may be "
                    "killed for others and then runs again from the start")
    if "--" not in argv:
        if {"-h", "--help"} & set(argv):
            ap.print_help()
            return 0
        raise CapeError("usage: cape submit --exp <exp_id> --trial <trial> [options] -- <command ...> (cape submit -h)")
    i = argv.index("--")
    a = ap.parse_args(argv[:i])
    command = " ".join(shlex.quote(x) for x in argv[i + 1:]) if len(argv) > i + 2 else " ".join(argv[i + 1:])
    res = {k: v for k, v in (("gpus", a.gpus), ("gpu", a.gpu), ("cpus", a.cpus), ("time", a.time)) if v is not None}
    if a.free:
        res["free"] = True
    row = members.submit(a.cwd, a.exp, a.trial, command, a.cluster, res, a.commit, a.env)
    print(f"in the pool: {row['run_id']} on {row['cluster']}" + (f" (rover {row['rover']})" if row["rover"] else ""))
    for line in (row.get("budget"), row.get("note")):
        if line:
            print(line)
    t = members.tick()
    if t and row["run_id"] in t["started"]:
        print(f"dispatched to the cluster's queue: {row['run_id']}")
    return 0


def _collect(argv) -> int:
    from cape import members
    from cape.lab_infra import job_pool
    ap = argparse.ArgumentParser(prog="cape collect", description="Copy the small records of an experiment's "
                                 "ended runs into exps/<...>/<exp_id>/trials/<trial>/<run_id>/ (not committed): "
                                 "run_manifest.json (command, commit, variables, each attempt's start, end, node and "
                                 "exit code), log.txt, run_state.json (cape's final status, detail, cost), and the "
                                 "files the project's `collect:` rules match (by default the small files under "
                                 "training/). Large files and checkpoints stay in the run directory. Each run is "
                                 "collected once (--run to collect it again); files the project's git ignores are "
                                 "dropped and listed, since they could not be committed.")
    ap.add_argument("-C", dest="cwd", default=".")
    ap.add_argument("--exp", required=True)
    ap.add_argument("--run", help="collect this run again")
    a = ap.parse_args(argv)
    members.tick(wake=False)
    got = job_pool.collect(a.cwd, a.exp, a.run)
    for run_id, dest, files, ignored in got:
        print(f"{run_id}: {len(files)} file(s) → {dest}")
        if ignored:
            print(f"  left out, the project's git ignores them: {', '.join(ignored)}")
    if not got:
        print("nothing new to collect (runs still in the pool or running are collected once they end)")
    return 0


def _tower(argv) -> int:
    from cape import members
    from cape.members.mainline import tower
    argparse.ArgumentParser(prog="cape tower", description="One screen: what needs you, jobs, rovers.").parse_args(argv)
    members.tick()
    print(tower.render(shutil.get_terminal_size().columns if sys.stdout.isatty() else None))
    return 0


def _jobs(argv) -> int:
    from cape import members
    from cape.lab_infra import job_pool
    ap = argparse.ArgumentParser(prog="cape jobs", description="The Job Pool, read-only: each cluster's slots in use, "
                                 "then the jobs waiting or running and those that ended in the last 24 h. Inside a "
                                 "rover's worktree, only that rover's jobs (the slots count everyone's). A job is "
                                 "pending (in the Pool, waiting for a slot), queued or running (on the cluster), "
                                 "then done, failed, cancelled or lost (the cluster no longer knows it).")
    ap.add_argument("-C", dest="cwd", default=".")
    a = ap.parse_args(argv)
    members.tick()
    slug = _rover_here(["-C", a.cwd])
    project = None
    if slug:
        from cape.config import Project
        try:
            project = Project.load(Path(a.cwd)).name
        except CapeError:
            project = None
    print(job_pool.view(slug, project))
    return 0


def _job_pool(argv) -> int:
    from cape import members
    from cape.lab_infra import job_pool
    ap = argparse.ArgumentParser(prog="cape job-pool", description="The Job Pool's round (`cape jobs` shows it).")
    sub = ap.add_subparsers(dest="op", required=True)
    sub.add_parser("tick", help="one round: poll clusters, start runs into free slots, wake rovers (launchd runs it)")
    a = ap.parse_args(argv)
    if a.op == "tick":
        job_pool.mark_scheduled_tick()
        t = members.tick()
        if t is None:
            print("another tick holds the lock: skipped")
        else:
            # tick's "started" is when a job was handed to the cluster's queue, not when it began to run
            for k, label in (("started", "dispatched"), ("changed", "changed"), ("woken", "woken")):
                if t[k]:
                    print(f"{label}: {t[k]}")
            for c, e in t["unreachable"].items():
                print(f"unreachable: {c}: {e}")
        _notify()
    return 0


def _launch(argv) -> int:
    from cape.members.mainline import rovers
    from cape.members import rover
    ap = argparse.ArgumentParser(prog="cape launch", description="Send a rover out from main's "
                                 "rovers/<slug>/protocol.md: branch rover/<slug>, worktree <project>.rovers/<slug>/, "
                                 "the research loop's files, then the agent's first turn in the background.")
    ap.add_argument("slug")
    ap.add_argument("-C", dest="cwd", default=".")
    ap.add_argument("--research-loop", help="default: the project's default_research_loop, else improve_method")
    ap.add_argument("--agent", help="default: default_agent in exps/project.yaml")
    ap.add_argument("--model")
    ap.add_argument("--effort")
    a = ap.parse_args(argv)
    rec = rovers.launch(a.cwd, a.slug, a.research_loop, a.agent, a.model, a.effort)
    print(f"launched rover {rec['slug']} (research loop {rec['research_loop']['name']}, "
          f"{'/'.join(v for v in rec['agent'].values() if v)})\n  worktree: {rec['worktree']}\n"
          f"  its first turn runs in the background; log: {rover.wake_log(rec['project'], rec['slug'])}")
    return 0


def _cancel(argv) -> int:
    from cape.lab_infra import job_pool
    ap = argparse.ArgumentParser(prog="cape cancel", description="Withdraw runs still in the pool and cancel jobs "
                                 "already on a cluster. Inside a rover's worktree, only that rover's runs.")
    ap.add_argument("run_ids", nargs="+", metavar="run_id")
    ap.add_argument("-C", dest="cwd", default=".")
    a = ap.parse_args(argv)
    print("cancelled: " + ", ".join(job_pool.cancel(a.cwd, a.run_ids)))
    return 0


def _cluster(argv) -> int:
    from cape.lab_infra import job_pool
    from cape.lab_infra.clusters import interface
    ap = argparse.ArgumentParser(prog="cape cluster", description="The clusters cape knows: where each is "
                                 "configured, its slots and prices, the pool's runs on it, and its rules for runs "
                                 "sent there (its RULES.md): read them before writing a `cape submit` for it. "
                                 "Reads no cluster.")
    ap.add_argument("action", choices=["show"])
    ap.add_argument("name", nargs="?", help="default: every cluster found")
    a = ap.parse_args(argv)
    names = [a.name] if a.name else sorted({f.parent.name for d in interface.cluster_dirs() if d.is_dir()
                                            for f in d.glob("*/cluster.yaml")})
    for name in names:
        cfg, d = interface.cluster_config(name), interface.driver(name)
        where = next(d_ / name / "cluster.yaml" for d_ in interface.cluster_dirs()
                     if (d_ / name / "cluster.yaml").exists())
        counts = {}
        for r in job_pool.jobs("WHERE cluster=?", (name,)):
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        print(f"{name}: driver {cfg.get('driver')}, {d.capacity()['slots']} slots ({where})")
        if cfg.get("max_time"):
            print(f"  longest job: {cfg['max_time']}" + (f" (default {cfg['default_time']})" if cfg.get("default_time") else ""))
        if cfg.get("gpus"):
            print(f"  per GPU-hour ({cfg.get('cost_unit')}): "
                  + ", ".join(f"{m} {v}" for m, v in cfg["gpus"].items()))
        lane = d.free_lane()
        print("  free lane: " + ("none" if lane is None else (" ".join(lane) or "yes")
                                 + f", {d.capacity()['free_slots']} slots (costs nothing; a killed job runs again "
                                   "from the start)"))
        print("  pool: " + (", ".join(f"{n} {s}" for s, n in sorted(counts.items())) or "no runs"))
        rules = interface.cluster_rules(name)
        if rules:
            print(f"  rules for runs sent here ({rules}):\n")
            print("\n".join(("    " + l).rstrip() for l in rules.read_text().splitlines()) + "\n")
        else:
            print("  rules: none written (no RULES.md beside its cluster.yaml)")
    return 0


def _land(argv) -> int:
    from cape.members import rover
    ap = argparse.ArgumentParser(prog="cape land", description="The rover is done: check that its report, code, "
                                 "jobs and runs are all in, then mark it landed (it is not woken any more).")
    ap.add_argument("slug", nargs="?", help="default: the rover whose worktree this is")
    ap.add_argument("-C", dest="cwd", default=".")
    a = ap.parse_args(argv)
    rec = rover.land(a.cwd, a.slug)
    print(f"rover {rec['slug']} landed at {rec['landed_commit'][:12]}")
    _ignored(rec["ignored"])
    return 0


def _ignored(ig: dict, show: int = 10) -> None:
    """Files git ignores in the rover's worktree (never committed): a fact for the catch, not a refusal."""
    for key, title in (("code", "IGNORED BY GIT, NOT COMMITTED: source, tests, configs (should they have been committed?)"),
                       ("other", "IGNORED BY GIT, NOT COMMITTED: other files (data belongs under $DATA_ROOT/data/, not in the repo)")):
        if ig[key]:
            print(f"{title}: {len(ig[key])}")
            print("\n".join(f"  {p}" for p in ig[key][:show]) + (f"\n  ... {len(ig[key]) - show} more" if len(ig[key]) > show else ""))


def _abort(argv) -> int:
    from cape.members.mainline import rovers
    ap = argparse.ArgumentParser(prog="cape abort", description="Stop a rover: cancel its jobs, never wake it "
                                 "again. Its worktree and branch stay.")
    ap.add_argument("slug")
    ap.add_argument("-C", dest="cwd", default=".")
    ap.add_argument("--reason", required=True)
    a = ap.parse_args(argv)
    rec = rovers.abort(a.cwd, a.slug, a.reason)
    print(f"rover {rec['slug']} aborted; cancelled: {', '.join(rec['cancelled']) or 'nothing'}")
    if rec.get("busy"):
        print("note: its current turn is still running (it cannot submit jobs any more; salvage waits for it to end)")
    return 0


def _extend(argv) -> int:
    from cape.members.mainline import rovers
    ap = argparse.ArgumentParser(prog="cape extend", description="Extend a landed rover's mission: it goes back to "
                                 "work on the same thread, worktree and branch, with a wake started now that carries how "
                                 "main's protocol changed. Write the extension there first (why, what to answer next, the "
                                 "budget in its header, your feedback on the last flight), raise its version, commit and push: cape refuses "
                                 "a protocol not newer than when the rover set out or was last extended. Only a landed "
                                 "rover: a caught or salvaged one has no worktree left.")
    ap.add_argument("slug")
    ap.add_argument("message", nargs="?", help="optional: your words, sent with the wake as they are")
    ap.add_argument("-C", dest="cwd", default=".")
    a = ap.parse_args(argv)
    rec = rovers.extend(a.cwd, a.slug, a.message)
    spent = ", ".join(f"{v:g} {u}" for u, v in rec["spent"].items()) or "0"
    print(f"rover {rec['slug']}'s mission extended (extension {len(rec['extensions'])}): its thread is waking now, "
          f"with how main's protocol changed (now version {rec['protocol_version']}); budget {rec['budget']}, spent {spent}")
    return 0


def _tell(argv) -> int:
    from cape.members.mainline import rovers
    ap = argparse.ArgumentParser(prog="cape tell", description="Leave a message for an active rover: it goes, word "
                                 "for word, with its next wake (now, if its thread is free).")
    ap.add_argument("slug")
    ap.add_argument("message")
    ap.add_argument("-C", dest="cwd", default=".")
    a = ap.parse_args(argv)
    now = rovers.tell(a.cwd, a.slug, a.message)
    print(f"message for rover {a.slug} " + ("sent: its thread is waking now" if now else
                                            "left: its thread is busy; it goes with the next wake"))
    return 0


def _inspect(argv) -> int:
    from cape.members.mainline import rovers
    ap = argparse.ArgumentParser(prog="cape inspect", description="Read-only facts of a rover, to decide catch or "
                                 "salvage: spend, experiments, code changed since it set out, files outside its scope.")
    ap.add_argument("slug")
    ap.add_argument("-C", dest="cwd", default=".")
    a = ap.parse_args(argv)
    f = rovers.inspect(a.cwd, a.slug)
    ag, rl = f["agent"], f["research_loop"]
    print(f"rover {f['slug']}: {f['status']}  (branch {f['branch']}, worktree {f['worktree']})")
    print(f"  agent {ag.get('agent')} / {ag.get('model') or '-'} / {ag.get('effort') or '-'}; research loop "
          f"{rl.get('name')} at {str(rl.get('commit') or '')[:12]}; protocol {f['protocol_version']}")
    spent = ", ".join(f"{v:g} {u}" for u, v in f["spent"].items()) or "0"
    print(f"  spent {spent} of {f['budget']}; jobs: " + (", ".join(f"{n} {s}" for s, n in f["jobs"].items()) or "none"))
    print(f"  {f['ahead']} commits not on main; main has moved {f['main_moved']} commits since it set out")
    for i, x in enumerate(f["extensions"], 1):
        print(f"  extension {i}: {x.get('at')}, after landing at {str(x.get('landed_commit') or '')[:12]}; "
              f"protocol {x.get('protocol_version')}")
    from cape.members.rover.research_loop import REPO
    print(f"  read: git -C {REPO} show {rl.get('commit')}:research_loops/{rl.get('name')}/README.md"
          "   (the loop as it was when the rover set out; see its section on reading a rover back)")
    print(f"EXPERIMENTS ({len(f['experiments'])})")
    for e in f["experiments"]:
        clash = "  ALREADY ON MAIN" if e["on_main"] and f["status"] not in ("caught", "salvaged") else ""
        print(f"  {e['status'] or '?':<11} {e['exp_id']}{clash}  {e['summary'].splitlines()[0] if e['summary'] else ''}")
    print("CODE (outside exps/ and rovers/<slug>/)")
    print("\n".join("  " + l for l in f["code_stat"].splitlines()) if f["code_stat"] else "  (no change)")
    print(f"OUTSIDE SCOPE (allow {f['scope'].get('allow')}, deny {f['scope'].get('deny') or []})")
    print("\n".join(f"  {p}" for p in f["outside_scope"]) or "  (none)")
    if f["dirty"]:
        print("UNCOMMITTED IN THE WORKTREE\n" + "\n".join("  " + l for l in f["dirty"].splitlines()))
    _ignored(f["ignored"])
    return 0


def _catch(argv) -> int:
    from cape.members.mainline import rovers
    ap = argparse.ArgumentParser(prog="cape catch", description="Merge a landed rover's code and records into main "
                                 "and push; then remove its worktree and its branch (here and on origin: it is all in main by "
                                 "then). Run `cape inspect` first.")
    ap.add_argument("slug")
    ap.add_argument("-C", dest="cwd", default=".")
    ap.add_argument("--allow-outside", action="append", default=[], metavar="PATH",
                    help="a file outside the protocol's scope that the leader agreed to merge (once per file)")
    a = ap.parse_args(argv)
    rec = rovers.catch(a.cwd, a.slug, a.allow_outside)
    print(f"rover {rec['slug']} caught: main is at {rec['caught_commit'][:12]} (pushed)")
    _left(rec)
    return 0


def _salvage(argv) -> int:
    from cape.members.mainline import rovers
    ap = argparse.ArgumentParser(prog="cape salvage", description="Bring only a landed or aborted rover's records "
                                 "(its experiments and rovers/<slug>/) into main, no code, and push; then remove its "
                                 "worktree. Its branch stays: the code is only there.")
    ap.add_argument("slug")
    ap.add_argument("-C", dest="cwd", default=".")
    a = ap.parse_args(argv)
    rec = rovers.salvage(a.cwd, a.slug)
    print(f"rover {rec['slug']} salvaged: main is at {rec['salvaged_commit'][:12]} (pushed); "
          f"its code stays on branch {rec['branch']}")
    _left(rec)
    return 0


def _left(rec) -> None:
    for x in rec["left"]:
        print(f"  not removed: {x}")
    print("next (skill command-rovers): approve or archive each of its experiments, write LESSONS.md, then "
          "`cape exps clean --exp <exp_id>` for each of them, to list run artifacts to delete")


def _start(argv) -> int:
    from cape.members.rover import wake
    return wake.start(argv[0], argv[1])


def _wake(argv) -> int:
    from cape.members.rover import wake
    return wake.run(argv[0], argv[1])


def _notify() -> None:
    """Send what newly needs the user (cape/members/mainline/notify); a failure here never fails the command."""
    from cape.members.mainline import notify
    try:
        for key in notify.run():
            print(f"notified: {key}")
    except Exception as e:
        print(f"cape: notifications: {type(e).__name__}: {e}", file=sys.stderr)


def _notify_if_pool_late() -> None:
    """When the Job Pool's own tick is late, no tick tells the user: any cape command does."""
    from cape.members.mainline import notify
    try:
        if notify.pool_late() and notify.config():
            notify.run()
    except Exception as e:
        print(f"cape: notifications: {type(e).__name__}: {e}", file=sys.stderr)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    built = {"exps": _exps, "init": _init, "submit": _submit, "collect": _collect, "tower": _tower, "jobs": _jobs,
             "job-pool": _job_pool, "cancel": _cancel, "cluster": _cluster, "launch": _launch, "land": _land, "abort": _abort,
             "inspect": _inspect, "catch": _catch, "salvage": _salvage, "tell": _tell, "extend": _extend, "_wake": _wake, "_start": _start}
    if not argv or argv[0] in ("-h", "--help"):
        print(_help())
        return 0
    if argv[0] == "--version":
        print(f"cape {__version__}")
        return 0
    if argv[0] not in built:
        print(f"cape: no command {argv[0]!r} (cape -h lists them)", file=sys.stderr)
        return 2
    try:
        refused = _refused_in_rover(argv[0], argv[1:])
        if refused:
            raise CapeError(refused)
        if argv[0] not in ("job-pool", "_wake", "_start"):
            _notify_if_pool_late()
        return built[argv[0]](argv[1:])
    except CapeError as e:
        print(f"cape: {e}", file=sys.stderr)
        return 1
