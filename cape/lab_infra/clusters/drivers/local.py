"""The local driver: each job is a background process on this machine, run in a detached snapshot of its commit.

For tests and the toy project. The project's binding to a local cluster:
    clusters: {local: {code_dir: <a clone of the project, made from origin if missing>,
                       data_root: <data/ (the job's input data) and runs/ (run dirs) are here>}}

Snapshots are made and cleaned by cape-run (`prepare` / `clean`), as on a cluster. Runs: <data_root>/runs/<run_id>/, run by cape-run (the same runner as on a cluster): its files
run_manifest.json and log.txt, and whatever the job writes. The job id is the run id; ~/.cape/local-jobs/<run_id>.json
keeps the runner's pid, and when the job was cancelled.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

from cape import state
from cape.errors import CapeError
from cape.lab_infra.clusters.interface import (RUNNER, Driver, JobState, ProjectRef, RunSpec, manifest, runner_spec,
                                               seconds, setup)

RUNNER_FILES = ["run_manifest.json", "log.txt"]
MAX_FETCH = 5 * 1024 * 1024          # fetch only small records


def _path(v) -> Path:
    return Path(os.path.expanduser(str(v)))


class LocalDriver(Driver):
    def _registry(self, job_id: str) -> Path:
        return state.home() / "local-jobs" / f"{job_id}.json"

    def _binding(self, project: ProjectRef) -> tuple[Path, Path]:
        b = project.binding
        if not b.get("code_dir") or not b.get("data_root"):
            raise CapeError(f"{project.name}: the binding to cluster {self.name} needs code_dir and data_root")
        return _path(b["code_dir"]), _path(b["data_root"])

    def _runner(self, op: str, spec: dict, timeout: int = 600) -> str:
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        p = subprocess.run([sys.executable, str(RUNNER), op], input=json.dumps(spec), capture_output=True, text=True,
                           env=env, timeout=timeout)
        if p.returncode != 0:
            raise CapeError(p.stderr.strip() or f"cape-run {op}: exit {p.returncode}")
        return p.stdout.strip()

    def prepare(self, project: ProjectRef, commit: str) -> str:
        return self._runner("prepare", runner_spec(project, code_dir=str(self._binding(project)[0]), commit=commit))

    def clean(self, project: ProjectRef, runs: dict, commits: list[str], apply: bool, whole: bool = False) -> dict:
        spec = runner_spec(project, code_dir=str(self._binding(project)[0]), runs=runs, commits=commits, apply=apply,
                           whole=whole)
        return json.loads(self._runner("clean", spec))

    def start(self, spec: RunSpec) -> tuple[str, str]:
        code_dir, data_root = self._binding(spec.project)
        run_dir = data_root / "runs" / spec.run_id
        if run_dir.exists():
            raise CapeError(f"{run_dir} already exists")
        (run_dir / "training").mkdir(parents=True)
        lines = setup(spec.activation, self.cfg.get("env_init"), str(data_root))
        state.write_json(run_dir / "run_manifest.json", manifest(spec, self.name, str(run_dir), str(data_root), lines))
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}       # cape's own path is not the job's
        p = subprocess.Popen([sys.executable, str(RUNNER), str(run_dir)], env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        state.write_json(self._registry(spec.run_id), {"pid": p.pid, "run_dir": str(run_dir)})
        return spec.run_id, str(run_dir)

    def jobs(self, ids: list[str]) -> dict[str, JobState]:
        out = {}
        for job_id in ids:
            reg = state.read_json(self._registry(job_id))
            if not reg:
                out[job_id] = JobState("lost", "no record of this job")
                continue
            last = (state.read_json(Path(reg["run_dir"]) / "run_manifest.json", {}).get("attempts") or [{}])[-1]
            if "exit_code" in last:
                out[job_id] = ended(last)
            elif _alive(reg["pid"]):
                out[job_id] = JobState("running")
            elif reg.get("cancelled_at"):                # killed: its runner wrote no end
                out[job_id] = JobState("cancelled", seconds=_seconds(last.get("started_at"), reg["cancelled_at"]))
            else:
                out[job_id] = JobState("lost", "process gone without an exit code")
        return out

    def cancel(self, ids: list[str]) -> None:
        for job_id in ids:
            reg = state.read_json(self._registry(job_id))
            if reg and _alive(reg["pid"]):
                state.write_json(self._registry(job_id), {**reg, "cancelled_at": state.now()})
                try:
                    os.killpg(reg["pid"], signal.SIGTERM)
                except ProcessLookupError:
                    pass

    def fetch(self, spec: RunSpec, dest: Path, globs: list[str]) -> list[str]:
        src = Path(spec.run_dir)
        got = []
        for g in RUNNER_FILES + list(globs):
            for f in sorted(src.glob(g)):
                rel = f.relative_to(src).as_posix()
                if not f.is_file() or rel in got or rel.startswith(".") or f.stat().st_size > MAX_FETCH:
                    continue
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dest / rel)
                got.append(rel)
        return got

    def cost(self, spec: RunSpec, st: JobState | None = None) -> tuple[float, str]:
        """`rate` (cluster.yaml, default 0) per hour of a job. A local job is not stopped at its time limit; the
        limit only says what a budget counts while it waits or runs."""
        if spec.resources.get("free"):
            return 0.0, self.cost_unit()
        secs = st.seconds if st else seconds(self.time_limit(spec))
        return round(float(self.cfg.get("rate") or 0) * secs / 3600, 2), self.cost_unit()


def _seconds(start: str | None, end: str | None) -> float:
    """From one ISO time to another; 0 when either is missing or unreadable (e.g. it never started)."""
    try:
        return (dt.datetime.fromisoformat(end) - dt.datetime.fromisoformat(start)).total_seconds()
    except (TypeError, ValueError):
        return 0.0


def ended(attempt: dict) -> JobState:
    """A finished attempt of cape-run as a job state."""
    secs = _seconds(attempt.get("started_at"), attempt.get("ended_at"))
    if attempt.get("wrote_to_snapshot"):
        return JobState("failed", "WROTE_TO_SNAPSHOT", secs)
    return JobState("done", seconds=secs) if attempt["exit_code"] == 0 else JobState("failed", f"exit {attempt['exit_code']}", secs)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:                                            # a finished child of this process not yet reaped
        done, _ = os.waitpid(pid, os.WNOHANG)
        return done == 0
    except ChildProcessError:
        return True


DRIVER = LocalDriver
