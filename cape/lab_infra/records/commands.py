"""`cape exps`: the experiment-record commands. Run inside a project checkout (the mainline's or a rover's worktree).

    exps new --slug tooluse-repro --question "..." [--date 2026-11-24] [--stage pretrain] [--related ID ...]
    exps set --exp ID status=approved trials=a-s1,b-s1 code_change=false summary="..."
    exps index                         regenerate exps/INDEX.md
    exps list [--status S] [--all]     one line per experiment (in a rover's worktree: only the rover's, unless --all)
    exps check                         validate all records (structure, required files, INDEX freshness, ENV.md)
    exps archive --exp ID --reason "..." [--superseded-by ID] [--commit]
                                       mark a concluded/abandoned experiment as no longer current (reversible)
    exps unarchive --exp ID [--commit]
    exps clean --exp ID [--apply]      list (default) or delete a finished experiment's large run artifacts
                                       (keeping what retention_keep names) and its snapshots on the cluster

Status: cape knows two terminal ones. `concluded` needs conclusion.md and summary="<one line>"; `abandoned` needs
abandoned_reason="..."; only these can be archived or cleaned. Any other status (a lowercase word) is your skill's
or research loop's: cape does not check it.

Collecting runs from a cluster is `cape collect`.
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from cape.lab_infra.records import model


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="cape exps", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-C", dest="cwd", default=".", help="project checkout (default: current dir)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="start an experiment record")
    n.add_argument("--slug", required=True)
    n.add_argument("--question", required=True)
    n.add_argument("--date")
    n.add_argument("--stage")
    n.add_argument("--related", nargs="*")
    s = sub.add_parser("set", help="set fields of experiment.yaml", formatter_class=argparse.RawDescriptionHelpFormatter,
                       description="Set fields of an experiment's experiment.yaml, as field=value.",
                       epilog="Fields: " + ", ".join(model.SETTABLE) + """

To close an experiment:
  status=concluded summary="<one line>"        once its conclusion.md is written
  status=abandoned abandoned_reason="<why>"
Any other status is a lowercase word of your skill or research loop. trials and related are lists: a,b,c.
stage is a stage the project defines in project.yaml, not how far the experiment has come.""")
    s.add_argument("--exp", required=True)
    s.add_argument("assignments", nargs="+", metavar="field=value")
    sub.add_parser("index", help="regenerate exps/INDEX.md")
    ls = sub.add_parser("list", help="one line per experiment")
    ls.add_argument("--status")
    ls.add_argument("--all", action="store_true", help="in a rover's worktree, also list other experiments")
    sub.add_parser("check", help="validate all records")
    ar = sub.add_parser("archive", help="mark a concluded/abandoned experiment as no longer current")
    ar.add_argument("--exp", required=True)
    ar.add_argument("--reason", required=True)
    ar.add_argument("--superseded-by")
    ar.add_argument("--commit", action="store_true", help="commit experiment.yaml + INDEX.md locally (no push)")
    c = sub.add_parser("clean", help="delete a finished experiment's large run artifacts and its snapshots "
                       "(lists them; deletes only with --apply)")
    c.add_argument("--exp", required=True)
    c.add_argument("--apply", action="store_true", help="delete (after the user has seen the list and agreed)")
    c.add_argument("--all", action="store_true",
                   help="delete every run dir of the experiment entirely, records and training/ included "
                        "(their records are already collected into exps/); the user's choice")
    ua = sub.add_parser("unarchive", help="undo archive")
    ua.add_argument("--exp", required=True)
    ua.add_argument("--commit", action="store_true")
    return ap


def main(argv) -> int:
    a = build_parser().parse_args(argv)
    root = model.checkout_of(a.cwd)
    if a.cmd == "new":
        exp_id, d = model.create(root, a.slug, a.question, dt.date.fromisoformat(a.date) if a.date else None,
                                 a.stage, a.related)
        print(exp_id)
        print(d)
    elif a.cmd == "set":
        print(f"updated {model.update(root, a.exp, a.assignments)}")
    elif a.cmd == "index":
        print(f"wrote {model.write_index(root)}")
    elif a.cmd == "list":
        rover = None if a.all else model.rover_here(root)
        for e in model.all_experiments(root):
            if (a.status and e.get("status") != a.status) or (rover and model.rover_of(e) != rover):
                continue
            print(f"{e.get('exp_id')}  [{e.get('status')}{', archived' if e.get('archived_at') else ''}]  "
                  f"{model.first_line(e.get('question'), 80)}"
                  + (f"  →  {model.first_line(e.get('summary'), 80)}" if e.get("summary") else ""))
        if rover:
            print(f"(rover {rover}: only its own experiments; --all for every record in this checkout)")
    elif a.cmd == "check":
        errs, warns = model.check(root)
        for w in warns:
            print("warning:", w)
        for x in errs:
            print("error:", x)
        print("ok" if not errs else f"{len(errs)} error(s)")
        return 1 if errs else 0
    elif a.cmd == "archive":
        sha = model.archive(root, a.exp, a.reason, a.superseded_by, a.commit)
        print(f"archived {a.exp}" + (f"; committed {sha[:7]} (local only)" if sha else ""))
    elif a.cmd == "clean":
        _clean(root, a.exp, a.apply, a.all)
    elif a.cmd == "unarchive":
        sha = model.unarchive(root, a.exp, a.commit)
        print(f"unarchived {a.exp}" + (f"; committed {sha[:7]} (local only)" if sha else ""))
    return 0



def _clean(root, exp_id: str, apply: bool, whole: bool = False) -> None:
    from cape.lab_infra import job_pool
    out = job_pool.clean(root, exp_id, apply, whole)
    gb = lambda n: f"{n / 1e9:.2f} GB"
    total = 0
    for cluster, rep in out.items():
        if cluster == "skipped":
            continue
        print(f"cluster {cluster}:")
        for run_dir, r in sorted(rep["runs"].items()):
            name = Path(run_dir).name
            if r.get("missing"):
                print(f"  {name}: run dir not found")
                continue
            if r.get("refused"):
                print(f"  {name}: left alone ({r['refused']})")
                continue
            total += r["delete_bytes"]
            what = ", ".join(f"{g} {gb(v[1])} ({v[0]} files)" for g, v in sorted(r["groups"].items()))
            print(f"  {name}: {'deleted' if apply else 'delete'} {gb(r['delete_bytes'])}, "
                  f"keep {gb(r['keep_bytes'])}" + (f": {what}" if what else ""))
        for commit, snap in sorted(rep["snapshots"].items()):
            line = f"  snapshot {commit[:12]}: {snap['state']}"
            if snap["state"] == "written":
                line += " (kept; a job changed it: " + ", ".join(snap["changes"]) + ")"
            print(line)
    for trial, run_id, status in out["skipped"]:
        print(f"skipped trial {trial}: its last run {run_id} is {status}; it may still be resumed")
    if apply:
        print(f"freed {gb(total)}; logged in exps/.../{exp_id}/clean_log.json (commit it)")
    else:
        print(f"DRY RUN: would free {gb(total)}. Nothing deleted; run again with --apply once the user agrees.")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
