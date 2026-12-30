#!/usr/bin/env python3
"""cape-run: cape's side on the machine the jobs run on. Executes; understands nothing.

    cape-run <run_dir>        run the job <run_dir>/run_manifest.json describes
    cape-run prepare          make a commit's snapshot (JSON on stdin); prints its path
    cape-run clean            delete run artifacts and snapshots (JSON on stdin); prints a JSON report
    cape-run --version

One file, standard library only, no cape package: on a cluster this file is all that is installed. The driver writes
run_manifest.json before the job starts, with everything already decided (placeholders filled, environment made):

    {"run_id", "exp_id", "trial", "project", "cluster", "commit",
     "cwd": the snapshot to run in, "command": a shell command,
     "env": variables to set, "setup": shell lines to run first (e.g. activate an environment),
     "attempts": []}

Each time the job runs (a scheduler may requeue it), one attempt is appended, never overwritten:
    {"started_at", "host", "restart", "ended_at", "exit_code", "wrote_to_snapshot"}
`restart` is $CAPE_RESTART_COUNT (the driver maps the scheduler's count to it). The command's output goes to
<run_dir>/log.txt. After it ends, `written()` (git status in the snapshot) says whether the job wrote into its code.
The exit code is the command's (setup failing counts as the command failing).

Snapshots. A job runs in <code_dir>.snapshots/<sha12>/, a detached git worktree of <code_dir> (a clone of origin)
made read-only; <sha12>.ready beside it marks it complete, so a directory without the marker is half made and is made
again; a complete one is used as it is (a job may be running in it). A snapshot holds the commit's files and nothing
else: data is read through $DATA_ROOT, never from the snapshot, so anything git reports there is the job's writing.

Cleaning. For each run dir: the files at its top (the runner's) and training/ always stay; a run with a keep list
also keeps the files those globs match (a glob ending in / keeps the whole directory); a run without one keeps nothing
else. With `whole` (cape exps clean --all) each run dir is removed entirely, records and training/ too: their records
were collected first; only a directory named runs/<run_id> is removed, nothing else (never $DATA_ROOT/data/).
A snapshot that was written to is kept and reported, never removed. Nothing is deleted unless `apply` is true.
"""
import datetime as dt
import fnmatch
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile

VERSION = "3"          # the driver checks this against its own before starting a job; change it with the format


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def write(path: str, data: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


class Fail(Exception):
    pass


def git(cwd: str, *args, check: bool = True) -> str:
    p = subprocess.run(["git"] + list(args), cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True)
    if check and p.returncode != 0:
        raise Fail("git " + " ".join(args) + ": " + p.stderr.strip())
    return p.stdout if p.returncode == 0 else ""


def snapshot_of(spec: dict, commit: str):
    code = os.path.expanduser(spec["code_dir"]).rstrip("/")
    snap = os.path.join(code + ".snapshots", commit[:12])
    return code, snap, snap + ".ready"


def writable(top: str, on: bool) -> None:
    """chmod a whole tree, never through a symbolic link."""
    for d, dirs, files in os.walk(top):
        for path in [d] + [os.path.join(d, x) for x in dirs + files]:
            if not os.path.islink(path):
                mode = os.stat(path).st_mode
                os.chmod(path, (mode | 0o200) if on else (mode & ~0o222))


def written(snap: str) -> list:
    """What a job changed in a snapshot: the one check, after a job and before a snapshot is removed."""
    return git(snap, "status", "--porcelain", "--untracked-files=all", "--", ".", check=False).splitlines()


def remove(code: str, snap: str) -> None:
    if os.path.isdir(snap) and not os.path.islink(snap):
        writable(snap, True)
        git(code, "worktree", "remove", "--force", snap, check=False)
        if os.path.lexists(snap):
            shutil.rmtree(snap)
    if os.path.exists(snap + ".ready"):
        os.remove(snap + ".ready")
    git(code, "worktree", "prune", check=False)


def prepare(spec: dict) -> str:
    """{code_dir, origin, commit} → the snapshot's path."""
    commit = spec["commit"]
    code, snap, ready = snapshot_of(spec, commit)
    if os.path.isdir(snap) and os.path.exists(ready):
        return snap
    if not os.path.exists(os.path.join(code, ".git")):
        os.makedirs(os.path.dirname(code), exist_ok=True)
        git(os.path.dirname(code), "clone", "-q", spec["origin"], code)
    git(code, "fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*")
    if not git(code, "cat-file", "-t", commit, check=False).strip() == "commit":
        raise Fail("commit {} is not on origin: push it first".format(commit[:12]))
    if os.path.lexists(snap) or os.path.exists(ready):     # half made: remove it and make it again
        remove(code, snap)
    os.makedirs(os.path.dirname(snap), exist_ok=True)
    git(code, "worktree", "add", "-q", "--detach", snap, commit)
    writable(snap, False)
    with open(ready, "w") as f:
        f.write(commit + "\n")
    return snap


def clean(spec: dict) -> dict:
    """{apply, whole, runs: {run_dir: [keep globs] or null}, code_dir, commits} → what was (or would be) deleted."""
    apply_, whole = bool(spec.get("apply")), bool(spec.get("whole"))
    runs = {}
    for rd, keep in (spec.get("runs") or {}).items():
        if not os.path.isdir(rd):
            runs[rd] = {"missing": True}
            continue
        if whole:
            if os.path.basename(os.path.dirname(os.path.normpath(rd))) != "runs":
                runs[rd] = {"refused": "not a directory runs/<run_id>"}
                continue
            groups = {}
            for d, _, files in os.walk(rd):
                for fn in files:
                    rel = os.path.relpath(os.path.join(d, fn), rd)
                    g = groups.setdefault(rel.split("/")[0] + "/" if "/" in rel else "(records)", [0, 0])
                    g[0] += 1
                    g[1] += os.lstat(os.path.join(d, fn)).st_size
            if apply_:
                shutil.rmtree(rd)
            runs[rd] = {"delete_bytes": sum(g[1] for g in groups.values()), "keep_bytes": 0, "groups": groups}
            continue
        delete, keep_bytes, groups = [], 0, {}
        for d, _, files in os.walk(rd):
            for fn in files:
                full = os.path.join(d, fn)
                rel = os.path.relpath(full, rd)
                size = os.lstat(full).st_size
                kept = "/" not in rel or rel.startswith("training/") or any(
                    fnmatch.fnmatch(rel, g + "*" if g.endswith("/") else g) for g in keep or [])
                if kept:
                    keep_bytes += size
                else:
                    delete.append(full)
                    g = groups.setdefault(rel.split("/")[0] + "/", [0, 0])
                    g[0] += 1
                    g[1] += size
        if apply_:
            for full in delete:
                os.remove(full)
            for d, _, _ in sorted(os.walk(rd), key=lambda w: -len(w[0])):
                if d != rd and not os.listdir(d):
                    os.rmdir(d)
        runs[rd] = {"delete_bytes": sum(g[1] for g in groups.values()), "keep_bytes": keep_bytes, "groups": groups}
    snaps = {}
    for commit in spec.get("commits") or []:
        code, snap, _ = snapshot_of(spec, commit)
        if not os.path.isdir(snap):
            snaps[commit] = {"state": "absent"}
            continue
        changed = written(snap)
        if changed:
            snaps[commit] = {"state": "written", "changes": changed[:20]}
        elif apply_:
            remove(code, snap)
            snaps[commit] = {"state": "removed"}
        else:
            snaps[commit] = {"state": "would remove"}
    return {"applied": apply_, "runs": runs, "snapshots": snaps}


def main(argv) -> int:
    if argv == ["--version"]:
        print(VERSION)
        return 0
    if argv in (["prepare"], ["clean"]):
        try:
            spec = json.loads(sys.stdin.read())
            print(prepare(spec) if argv == ["prepare"] else json.dumps(clean(spec)))
            return 0
        except (Fail, OSError) as e:
            print("cape-run {}: {}".format(argv[0], e), file=sys.stderr)
            return 3
    if len(argv) != 1:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    run_dir = os.path.abspath(argv[0])
    path = os.path.join(run_dir, "run_manifest.json")
    with open(path) as f:
        m = json.load(f)
    attempt = {"started_at": now(), "host": socket.gethostname(),
               "restart": int(os.environ.get("CAPE_RESTART_COUNT") or 0)}
    m.setdefault("attempts", []).append(attempt)
    write(path, m)

    env = dict(os.environ)
    env.update({k: str(v) for k, v in (m.get("env") or {}).items()})
    script = "set -e\n" + "".join(line + "\n" for line in m.get("setup") or []) + "set +e\n" + m["command"] + "\n"
    with open(os.path.join(run_dir, "log.txt"), "ab") as log:
        log.write(f"[cape-run] {attempt['started_at']} on {attempt['host']}: {m['command']}\n".encode())
        log.flush()
        code = subprocess.run(["/bin/bash", "-c", script], cwd=m["cwd"], env=env, stdin=subprocess.DEVNULL,
                              stdout=log, stderr=subprocess.STDOUT).returncode
    wrote = written(m["cwd"])

    with open(path) as f:
        m = json.load(f)                              # re-read: append to what is there now
    m["attempts"][-1].update(ended_at=now(), exit_code=code, wrote_to_snapshot=bool(wrote))
    write(path, m)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
