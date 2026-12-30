#!/usr/bin/env python3
"""A fake ssh and Slurm for the slurm driver's tests, run under the name it is called by.

ssh <opts> <host> bash -s   prints a login banner, then runs the script here (host `down`: exit 255, as ssh does)
sbatch --parsable <file>    runs the job script in the background, with its #SBATCH --chdir and --output
squeue / sacct / scancel    answer from the jobs' state in $FAKE_SLURM (one directory per test)

Nothing here reaches a real machine.
"""
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

STATE = Path(os.environ.get("FAKE_SLURM", "/nonexistent"))


def log(*words):
    with open(STATE / "calls.log", "a") as f:
        f.write(" ".join(words) + "\n")


def ssh(argv):
    i = 0
    while argv[i] == "-o":
        i += 2
    host, cmd = argv[i], argv[i + 1:]
    log("ssh", host, *cmd)
    if host == "down":
        print("ssh: connect to host down port 22: Operation timed out", file=sys.stderr)
        return 255
    print("EEE/ROSE Cluster 02 -- Relevant Guides: https://example.invalid")      # a banner on stdout
    sys.stdout.flush()
    return subprocess.run(cmd).returncode


def job(i):
    return STATE / "jobs" / str(i)


def sbatch(argv):
    script = Path(argv[-1])
    opts = dict(re.findall(r"^#SBATCH --([\w-]+)=(.*)$", script.read_text(), re.M))
    (STATE / "jobs").mkdir(parents=True, exist_ok=True)
    n = 1000 + len(list((STATE / "jobs").iterdir()))
    d = job(n)
    d.mkdir()
    (d / "workdir").write_text(opts["chdir"])
    (d / "started").write_text(str(time.time()))
    out = opts["output"].replace("%j", str(n))
    env = dict(os.environ, SLURM_JOB_ID=str(n))
    p = subprocess.Popen(["/bin/sh", "-c", f'bash "$1" > "$2" 2>&1; echo $? > "$3"', "sh", str(script), out,
                         str(d / "exit")], cwd=opts["chdir"], env=env, start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    (d / "pid").write_text(str(p.pid))
    log("sbatch", *argv)
    print(f"{n};fake")
    return 0


def ids(argv):
    return argv[argv.index("-j") + 1].split(",")


def state(i):
    d = job(i)
    if (d / "cancelled").exists():
        return "CANCELLED by 501", "0:15"
    if (d / "exit").exists():
        code = int((d / "exit").read_text())
        return ("COMPLETED" if code == 0 else "FAILED"), f"{code}:0"
    return "RUNNING", "0:0"


def squeue(argv):
    for i in ids(argv):
        if job(i).exists() and state(i)[0] == "RUNNING":
            print(f"{i}|RUNNING|None")
    return 0


def sacct(argv):
    for i in ids(argv):
        if job(i).exists():
            st, code = state(i)
            elapsed = int(time.time() - float((job(i) / "started").read_text())) + 3600      # an hour, for cost
            print(f"{i}|{st}|{code}|{elapsed}|{(job(i) / 'workdir').read_text()}")
    return 0


def scancel(argv):
    for i in argv:
        log("scancel", i)
        if job(i).exists():
            (job(i) / "cancelled").write_text("")
            try:
                os.killpg(int((job(i) / "pid").read_text()), signal.SIGTERM)
            except ProcessLookupError:
                pass
    return 0


if __name__ == "__main__":
    name = Path(sys.argv[0]).name
    sys.exit({"ssh": ssh, "sbatch": sbatch, "squeue": squeue, "sacct": sacct, "scancel": scancel}[name](sys.argv[1:]))
