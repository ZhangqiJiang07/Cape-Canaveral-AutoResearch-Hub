"""The slurm driver: jobs are sbatch jobs on a Slurm cluster, reached over ssh from this machine.

Every operation is one ssh call: `ssh <ssh_host> bash -s` with a script on stdin. The script first prints a marker
line, and only what follows it is read, so a login banner never gets in the way. ssh failing to connect (exit 255)
or a timeout is ClusterUnreachable: the Pool keeps the job and tries again next tick.

What differs between Slurm clusters is in their cluster.yaml, never here:

    driver: slurm
    ssh_host: <ssh alias>
    python: <python3 on the cluster>           runs cape-run (default python3)
    runner: <path of cape_run.py there>        e.g. ~/tools/cape/cape_run.py; its --version must equal ours
    slots: <jobs active at once>
    partition: <name>                          optional
    default_time: "01:00:00"
    max_time: "3-00:00:00"
    cpus_with_gpus: no                         this cluster gives CPUs with the GPUs; --cpus is refused on GPU jobs
    gpus: {<model>: <cost per GPU-hour>, ...}  the models one may ask for; CPU-only jobs cost nothing
    cost_unit: SU
    env_init: [<shell line>, ...]              run before the environment is activated ({data_root} is filled)
    sbatch: [<option>, ...]                    extra #SBATCH options for every job

The project's binding: code_dir, data_root, default_gpu, and optionally qos, account, constraint.
Runs: <data_root>/runs/<run_id>/ with job.sbatch, slurm-<id>.out, and cape-run's run_manifest.json and log.txt.
`sbatch --chdir` is the run dir, so sacct's WorkDir finds it again. sacct is the authority on how a job ended.
"""
from __future__ import annotations

import io
import json
import shlex
import subprocess
import tarfile
from pathlib import Path, PurePosixPath

from cape.errors import CapeError, ClusterUnreachable
from cape.lab_infra.clusters.interface import (RUNNER_VERSION, Driver, JobState, ProjectRef, RunSpec, manifest,
                                               runner_spec, seconds, setup)

MARK = "@@cape@@"
MAX_FETCH = 5 * 1024 * 1024
QUEUED = {"PENDING", "REQUEUED", "REQUEUE_HOLD", "REQUEUE_FED", "RESV_DEL_HOLD", "SPECIAL_EXIT"}
RUNNING = {"RUNNING", "COMPLETING", "CONFIGURING", "SUSPENDED", "RESIZING", "STAGE_OUT", "SIGNALING", "STOPPED"}
FAILED = {"TIMEOUT": "TIMEOUT", "OUT_OF_MEMORY": "OOM", "NODE_FAIL": "NODE_FAIL", "BOOT_FAIL": "NODE_FAIL",
          "PREEMPTED": "PREEMPTED", "DEADLINE": "DEADLINE"}


def rpath(path: str) -> str:
    """Quote a cluster path for the shell, letting a leading ~/ expand to $HOME."""
    path = str(path)
    if path == "~":
        return '"$HOME"'
    if path.startswith("~/"):
        return '"$HOME"/' + shlex.quote(path[2:])
    return shlex.quote(path)


def heredoc(text: str) -> str:
    """`text` as a here-document (stdin of the command written before it), taken literally."""
    end = "CAPE_EOF"
    while end in text:
        end += "_"
    return f"<<'{end}'\n{text}\n{end}\n"


class SlurmDriver(Driver):
    def _ssh(self, script: str, timeout: int = 60) -> bytes:
        cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", str(self.cfg["ssh_host"]), "bash", "-s"]
        try:
            p = subprocess.run(cmd, input=f"printf '\\n{MARK}\\n'\n{script}".encode(), capture_output=True,
                               timeout=timeout)
        except subprocess.TimeoutExpired:
            raise ClusterUnreachable(f"cluster {self.name}: no answer within {timeout}s") from None
        err = p.stderr.decode(errors="replace").strip()
        if p.returncode == 255:
            raise ClusterUnreachable(f"cluster {self.name}: cannot reach {self.cfg['ssh_host']}: {err[-300:]}")
        if p.returncode != 0:
            raise CapeError(f"cluster {self.name}: {err[-500:] or f'exit {p.returncode}'}")
        out = p.stdout
        i = out.find(f"\n{MARK}\n".encode())
        if i < 0:
            raise CapeError(f"cluster {self.name}: unexpected answer: {out[-300:]!r}")
        return out[i + len(MARK) + 2:]

    def _binding(self, project: ProjectRef) -> tuple[str, str]:
        b = project.binding
        if not b.get("code_dir") or not b.get("data_root"):
            raise CapeError(f"{project.name}: the binding to cluster {self.name} needs code_dir and data_root")
        return str(b["code_dir"]).rstrip("/"), str(b["data_root"]).rstrip("/")

    def _runner(self) -> str:
        return f"{self.cfg.get('python') or 'python3'} {rpath(self.cfg['runner'])}"

    # ---------------------------------------------------------------- the job script
    def sbatch(self, spec: RunSpec, run_dir: str) -> str:
        """job.sbatch for one run (also what a dry run shows)."""
        r, b = spec.resources, spec.project.binding
        time = self.time_limit(spec)
        if self.cfg.get("max_time") and seconds(time) > seconds(self.cfg["max_time"]):
            raise CapeError(f"time {time} is over cluster {self.name}'s limit of {self.cfg['max_time']}: "
                            "checkpoint and run it in parts")
        opts = [f"--job-name={spec.run_id}", f"--chdir={run_dir}", f"--output={run_dir}/slurm-%j.out",
                f"--time={time}"]
        if self.cfg.get("partition"):
            opts.append(f"--partition={self.cfg['partition']}")
        gpus, model = self.gpus(spec)
        if gpus:
            opts.append(f"--gres=gpu:{model}:{gpus}")
            if r.get("cpus") and self.cfg.get("cpus_with_gpus") in (False, "no"):
                raise CapeError(f"cluster {self.name} gives CPUs with the GPUs: do not ask for --cpus on a GPU job")
            if b.get("constraint"):
                opts.append(f"--constraint={b['constraint']}")
        else:
            opts.append(f"--cpus-per-task={int(r.get('cpus') or 1)}")
        free = r.get("free")
        if free and self.free_lane() is None:
            raise CapeError(f"cluster {self.name} has no free lane")
        for k in ("qos", "account"):
            if b.get(k) and not (free and k == "qos"):        # the free lane brings its own QoS
                opts.append(f"--{k}={b[k]}")
        opts += self.free_lane() if free else []
        opts += [str(o) for o in self.cfg.get("sbatch") or []]
        return ("#!/bin/bash\n" + "".join(f"#SBATCH {o}\n" for o in opts)
                + "export CAPE_RESTART_COUNT=${SLURM_RESTART_COUNT:-0}\n"
                + f"exec {self._runner()} {shlex.quote(run_dir)}\n")

    def gpus(self, spec: RunSpec) -> tuple[int, str | None]:
        """(count, model) this run asks for; (0, None) for a CPU-only job."""
        r = spec.resources
        model = r.get("gpu") or spec.project.binding.get("default_gpu")
        n = int(r["gpus"]) if r.get("gpus") is not None else (1 if model else 0)
        if not n:
            return 0, None
        known = self.cfg.get("gpus") or {}
        if model not in known:
            raise CapeError(f"cluster {self.name}: GPU model {model!r} is not one of {', '.join(known) or 'none'}")
        return n, model

    # ---------------------------------------------------------------- the eight operations
    def _run(self, op: str, spec: dict, timeout: int) -> str:
        """`cape-run prepare` / `clean` on the cluster, with its JSON on stdin."""
        out = self._ssh(f"{self._runner()} {op} " + heredoc(json.dumps(spec)), timeout=timeout)
        return out.decode(errors="replace").strip()

    def prepare(self, project: ProjectRef, commit: str) -> str:
        self._binding(project)
        return self._run("prepare", runner_spec(project, commit=commit), timeout=600).splitlines()[-1]

    def start(self, spec: RunSpec) -> tuple[str, str]:
        _, data_root = self._binding(spec.project)
        run_dir = f"{data_root}/runs/{spec.run_id}"
        lines = setup(spec.activation, self.cfg.get("env_init"), data_root)
        m = manifest(spec, self.name, run_dir, data_root, lines)
        job = self.sbatch(spec, run_dir)
        rd = shlex.quote(run_dir)
        script = (f'v=$({self._runner()} --version 2>/dev/null || true)\n'
                  f'[ "$v" = {shlex.quote(RUNNER_VERSION)} ] || {{ echo "cape-run at {self.cfg["runner"]} is version '
                  f"'$v', this cape needs {RUNNER_VERSION}: install cape/lab_infra/clusters/runner/cape_run.py there\" >&2; "
                  "exit 3; }\n"
                  f'[ ! -e {rd} ] || {{ echo "{run_dir} already exists (an earlier start may have reached the '
                  'cluster: look in squeue)" >&2; exit 3; }\n'
                  f"set -e\nmkdir -p {rd}/training\n"
                  + f"cat > {rd}/run_manifest.json " + heredoc(json.dumps(m, indent=2, ensure_ascii=False))
                  + f"cat > {rd}/job.sbatch " + heredoc(job.rstrip("\n"))
                  + f"sbatch --parsable {rd}/job.sbatch\n")
        out = self._ssh(script, timeout=60).decode(errors="replace").split()
        job_id = out[-1].split(";")[0] if out else ""
        if not job_id.isdigit():
            raise CapeError(f"cluster {self.name}: sbatch gave no job id: {' '.join(out)[-300:]}")
        return job_id, run_dir

    def jobs(self, ids: list[str]) -> dict[str, JobState]:
        if not ids:
            return {}
        j = ",".join(shlex.quote(str(i)) for i in ids)
        script = (f"squeue -h -j {j} -o '%i|%T|%r' 2>/dev/null || true\necho '@@sacct'\n"
                  f"sacct -X -n -P -j {j} -o JobIDRaw,State,ExitCode,ElapsedRaw,WorkDir | "
                  "while IFS='|' read -r id st ec el wd; do\n"
                  "  w=; grep -qs '\"wrote_to_snapshot\": true' \"$wd/run_manifest.json\" && w=W\n"
                  '  echo "$id|$st|$ec|$el|$w"\ndone\n')
        live, _, acct = self._ssh(script, timeout=60).decode(errors="replace").partition("@@sacct\n")
        out = {}
        for line in acct.splitlines():
            f = line.split("|")
            if len(f) == 5 and f[0] in ids:
                out[f[0]] = from_sacct(f[1], f[2], f[3], f[4] == "W")
        for line in live.splitlines():                # squeue is fresher for jobs still in the queue
            f = line.split("|")
            if len(f) == 3 and f[0] in ids and (f[1] in QUEUED or f[1] in RUNNING):
                out[f[0]] = JobState("queued" if f[1] in QUEUED else "running",
                                     f[2] if f[2] not in ("None", "") else "")
        return out

    def cancel(self, ids: list[str]) -> None:
        if ids:
            self._ssh("scancel " + " ".join(shlex.quote(str(i)) for i in ids), timeout=60)

    def fetch(self, spec: RunSpec, dest: Path, globs: list[str]) -> list[str]:
        """The run's small files matching `globs` (the same pathlib globbing as the local driver), as one tar stream."""
        prog = ("import pathlib, sys, tarfile\n"
                f"src = pathlib.Path({spec.run_dir!r}); got = []\n"
                f"for g in {['run_manifest.json', 'log.txt', 'job.sbatch', 'slurm-*.out'] + list(globs)!r}:\n"
                "    for f in sorted(src.glob(g)):\n"
                "        rel = f.relative_to(src).as_posix()\n"
                "        if f.is_file() and not f.is_symlink() and rel not in got and not rel.startswith('.') "
                f"and f.stat().st_size <= {MAX_FETCH}:\n"
                "            got.append(rel)\n"
                "t = tarfile.open(fileobj=sys.stdout.buffer, mode='w|')\n"
                "for rel in got:\n    t.add(str(src / rel), rel)\nt.close()\n")
        data = self._ssh(f"{self.cfg.get('python') or 'python3'} - " + heredoc(prog), timeout=300)
        got = []
        with tarfile.open(fileobj=io.BytesIO(data), mode="r|") as t:
            for mem in t:
                rel = PurePosixPath(mem.name)
                if not mem.isfile() or rel.is_absolute() or ".." in rel.parts:
                    continue
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                (dest / rel).write_bytes(t.extractfile(mem).read())
                got.append(str(rel))
        return got

    def clean(self, project: ProjectRef, runs: dict, commits: list[str], apply: bool, whole: bool = False) -> dict:
        self._binding(project)
        out = self._run("clean", runner_spec(project, runs=runs, commits=commits, apply=apply, whole=whole),
                        timeout=1800)
        return json.loads(out.splitlines()[-1])

    def cost(self, spec: RunSpec, st: JobState | None = None) -> tuple[float, str]:
        if spec.resources.get("free"):
            return 0.0, self.cost_unit()
        n, model = self.gpus(spec)
        rate = float((self.cfg.get("gpus") or {}).get(model) or 0) if n else 0.0
        secs = st.seconds if st else seconds(self.time_limit(spec))
        return round(rate * n * secs / 3600, 2), self.cost_unit()


def from_sacct(st: str, exit_code: str, elapsed: str, wrote: bool) -> JobState:
    st = st.split()[0] if st else ""                  # "CANCELLED by 123" → CANCELLED
    secs = float(elapsed) if elapsed.isdigit() else 0.0
    if st in QUEUED:
        return JobState("queued", seconds=secs)
    if st in RUNNING:
        return JobState("running", seconds=secs)
    code = exit_code.split(":")[0]
    if st == "COMPLETED":
        return JobState("failed", "WROTE_TO_SNAPSHOT", secs) if wrote else JobState("done", seconds=secs)
    if st == "CANCELLED":
        return JobState("cancelled", seconds=secs)
    detail = FAILED.get(st) or (f"exit {code}" if st == "FAILED" else st or "unknown state")
    return JobState("failed", detail + (", WROTE_TO_SNAPSHOT" if wrote else ""), secs)


DRIVER = SlurmDriver
