"""The cluster interface: what the core asks of any cluster, whatever runs it .

Eight operations (a driver implements them for one kind of scheduler):

    prepare(project, commit)      make the commit available on the cluster (a read-only snapshot), return its path
    start(spec)                   put one run on the cluster; returns the driver's job id and the run directory
    jobs(ids)                     {job id: JobState} for many jobs at once
    cancel(ids)
    fetch(spec, dest, globs)      copy a run's small records into dest
    clean(project, runs, commits, apply)
                                  delete run artifacts ({run_dir: keep globs, or None to keep only the records}) and
                                  the snapshots of `commits`; without `apply` only report what would go
    capacity()                    {"slots": n, "free_slots": m}: how many jobs may be active at once, in the paid
                                  lane and in the free lane (each lane has its own limit on the cluster)
    cost(spec, state=None)        (amount, unit) a finished job cost; without a state, the most it can cost
                                  (it runs to its time limit): what a budget counts while it waits or runs

Statuses are the same for every driver: queued, running, done, failed, cancelled, lost; `detail` says more
(an exit code, OOM, WROTE_TO_SNAPSHOT, ...).

prepare and clean are done by cape-run on the cluster (`cape-run prepare` / `clean`), the same code for every driver.

Clusters are found by name: <dir>/<name>/cluster.yaml, searched in $CAPE_CLUSTER_INSTANCES (a path list, for
tests), then ~/.cape/cluster_instances/. Never in this repository: a cluster's configuration is its user's own.
"""
from __future__ import annotations

import importlib
import os
import re
import shlex
from dataclasses import asdict, dataclass, field
from pathlib import Path

from cape import state, yamlish
from cape.errors import CapeError

STATUSES = ("queued", "running", "done", "failed", "cancelled", "lost")
ACTIVE = ("queued", "running")
ENDED = ("done", "failed", "cancelled", "lost")
RUNNER = Path(__file__).resolve().parent / "runner" / "cape_run.py"     # cape-run: what runs a job, on any driver
RUNNER_VERSION = re.search(r'^VERSION = "(.+?)"', RUNNER.read_text(), re.M).group(1)


@dataclass
class ProjectRef:
    """What a driver needs to know of a project: its name, where its code comes from, its binding to the cluster."""
    name: str
    origin: str
    binding: dict


@dataclass
class RunSpec:
    project: ProjectRef
    exp_id: str
    trial: str
    run_id: str
    commit: str
    command: str
    env: dict = field(default_factory=dict)          # the project's `env:`; placeholders filled by the driver
    resources: dict = field(default_factory=dict)    # gpus, gpu, cpus, time: each driver takes what it knows
    activation: dict = field(default_factory=dict)   # the exps/ENV.md environment: {name, conda/venv/modules/...}
    snapshot: str | None = None                      # set from prepare()
    run_dir: str | None = None                       # set from start()

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, d: dict) -> "RunSpec":
        d = dict(d)
        d["project"] = ProjectRef(**d["project"])
        return cls(**d)


@dataclass
class JobState:
    status: str
    detail: str = ""
    seconds: float = 0.0          # how long it ran, when the driver knows (for cost)


def setup(activation: dict, env_init: list | None = None, data_root: str = "") -> list[str]:
    """The shell lines cape-run runs before the command: the cluster's `env_init`, then the environment's activation
    (from exps/ENV.md, read here, never on the cluster)."""
    lines = [str(x).replace("{data_root}", data_root) for x in env_init or []]
    if activation.get("container"):
        raise CapeError(f"environment {activation.get('name')}: container environments are not supported yet")
    if activation.get("modules"):
        lines += ["module purge", "module load " + " ".join(shlex.quote(m) for m in activation["modules"])]
    if activation.get("conda"):
        lines.append("source activate " + shlex.quote(activation["conda"]))
    if activation.get("venv"):
        lines.append("source " + shlex.quote(activation["venv"].rstrip("/") + "/bin/activate"))
    return lines


# The job's side of the training contract, as `cape submit -h` prints it (a test keeps it equal to manifest and
# placeholders below): the variables every job gets, and the placeholders a command and `env:` may use.
JOB_VARIABLES = {
    "EXP_ID": "this run's experiment; with TRIAL_ID and RUN_ID, read them, do not build them yourself",
    "TRIAL_ID": "this run's trial",
    "RUN_ID": "this run",
    "RUN_DIR": "the run's directory; the files at its top (run_manifest.json, log.txt, ...) are cape's: do not touch",
    "TRAINING_DIR": "$RUN_DIR/training: write the evidence here (config, metrics, logs); `cape collect` brings it back",
    "CHECKPOINT_DIR": "$RUN_DIR/checkpoints: checkpoints and models; they stay on the cluster, never collected",
    "DATA_ROOT": "the project's data root on that machine: input data in $DATA_ROOT/data/, runs in $DATA_ROOT/runs/",
    "PYTHONDONTWRITEBYTECODE": "1: no __pycache__ (the snapshot is read-only)",
}
PLACEHOLDERS = {
    "run_dir": "$RUN_DIR", "training_dir": "$TRAINING_DIR", "checkpoint_dir": "$CHECKPOINT_DIR",
    "run_id": "$RUN_ID", "exp_id": "$EXP_ID", "trial_id": "$TRIAL_ID", "data_root": "$DATA_ROOT",
    "code_dir": "the snapshot of the commit (the job's working directory)",
}


def job_interface_help() -> str:
    """The job interface, for `cape submit -h`."""
    w = max(map(len, JOB_VARIABLES))
    return ("The job runs in a read-only snapshot of the commit (its working directory). It gets these variables, "
            "and those of the project's `env:` (exps/project.yaml):\n"
            + "".join(f"  {k:<{w}}  {v}\n" for k, v in JOB_VARIABLES.items())
            + "In the command and in `env:` values these placeholders are filled in at submit:\n"
            + "".join(f"  {{{k}}}".ljust(w + 4) + f"{v}\n" for k, v in PLACEHOLDERS.items()))


def placeholders(spec: "RunSpec", run_dir: str, data_root: str) -> dict:
    """What `{name}` in a command or in the project's `env:` becomes (PLACEHOLDERS says it for people)."""
    return {"run_dir": run_dir, "training_dir": f"{run_dir}/training", "checkpoint_dir": f"{run_dir}/checkpoints",
            "run_id": spec.run_id, "exp_id": spec.exp_id, "trial_id": spec.trial, "data_root": data_root,
            "code_dir": spec.snapshot}


def manifest(spec: "RunSpec", cluster: str, run_dir: str, data_root: str, setup: list | None = None) -> dict:
    """The run_manifest.json a driver writes for cape-run: the training contract's variables (JOB_VARIABLES), the
    project's `env:` and the command with their placeholders filled. The same for every driver."""
    ctx = placeholders(spec, run_dir, data_root)

    def fill(text: str) -> str:
        for k, v in ctx.items():
            text = text.replace("{" + k + "}", str(v))
        return text

    env = {k: fill(str(v)) for k, v in (spec.env or {}).items()}
    env.update(EXP_ID=spec.exp_id, TRIAL_ID=spec.trial, RUN_ID=spec.run_id, DATA_ROOT=data_root, RUN_DIR=run_dir,
               TRAINING_DIR=ctx["training_dir"], CHECKPOINT_DIR=ctx["checkpoint_dir"], PYTHONDONTWRITEBYTECODE="1")
    return {"run_id": spec.run_id, "exp_id": spec.exp_id, "trial": spec.trial, "project": spec.project.name,
            "cluster": cluster, "commit": spec.commit, "cwd": spec.snapshot, "command": fill(spec.command),
            "environment": spec.activation.get("name"), "env": env, "setup": list(setup or []),
            "submitted_at": state.now(), "attempts": []}


class Driver:
    """Base class: a driver for one cluster, built from its cluster.yaml."""

    def __init__(self, name: str, cfg: dict):
        self.name, self.cfg = name, cfg

    def prepare(self, project: ProjectRef, commit: str) -> str:
        raise NotImplementedError

    def start(self, spec: RunSpec) -> tuple[str, str]:
        raise NotImplementedError

    def jobs(self, ids: list[str]) -> dict[str, JobState]:
        raise NotImplementedError

    def cancel(self, ids: list[str]) -> None:
        raise NotImplementedError

    def fetch(self, spec: RunSpec, dest: Path, globs: list[str]) -> list[str]:
        raise NotImplementedError

    def clean(self, project: ProjectRef, runs: dict, commits: list[str], apply: bool, whole: bool = False) -> dict:
        raise NotImplementedError

    def capacity(self) -> dict:
        return {"slots": int(self.cfg.get("slots") or 1),
                "free_slots": int(self.cfg.get("free_slots") or 1) if self.free_lane() is not None else 0}

    def cost(self, spec: RunSpec, st: JobState | None = None) -> tuple[float, str]:
        raise NotImplementedError

    def free_lane(self) -> list | None:
        """The cluster's free lane (cluster.yaml `free_lane`: the extra submit options of a free, preemptible queue;
        an empty list for a driver that needs none), or None when it has none. A job asks for it with resources
        {"free": True}; it costs nothing, and when preempted the scheduler runs it again from the start."""
        v = self.cfg.get("free_lane")
        return [str(o) for o in v] if isinstance(v, list) else None

    def cost_unit(self) -> str:
        """What the cluster charges in (cluster.yaml `cost_unit`); a rover's budget must be in the same unit."""
        if not self.cfg.get("cost_unit"):
            raise CapeError(f"cluster {self.name}: cluster.yaml has no cost_unit")
        return str(self.cfg["cost_unit"])

    def time_limit(self, spec: RunSpec) -> str:
        """The run's time limit: its `--time`, else the cluster's default_time, else one hour."""
        return str(spec.resources.get("time") or self.cfg.get("default_time") or "01:00:00")


TIME_RE = re.compile(r"^(?:(\d+)-)?(\d+):(\d{2})(?::(\d{2}))?$")


def seconds(t: str) -> int:
    """'D-HH:MM:SS', 'HH:MM:SS' or 'MM:SS' in seconds."""
    m = TIME_RE.match(str(t))
    if not m:
        raise CapeError(f"time {t!r}: use D-HH:MM:SS, HH:MM:SS or MM:SS")
    d, a, b, c = m.groups()
    h, mi, s = (int(a), int(b), int(c)) if c is not None else (0, int(a), int(b))
    return int(d or 0) * 86400 + h * 3600 + mi * 60 + s


def runner_spec(project: ProjectRef, **kw) -> dict:
    """The JSON `cape-run prepare` / `clean` read: where the project's code is on the cluster, and where the cluster
    gets it from (the binding's `origin`, when the cluster reaches the repository by another URL than this machine)."""
    b = project.binding
    return {"code_dir": str(b["code_dir"]), "origin": str(b.get("origin") or project.origin), **kw}


def cluster_dirs() -> list[Path]:
    dirs = [Path(p) for p in os.environ.get("CAPE_CLUSTER_INSTANCES", "").split(os.pathsep) if p]
    return dirs + [state.home() / "cluster_instances"]


def cluster_config(name: str) -> dict:
    for d in cluster_dirs():
        f = d / name / "cluster.yaml"
        if f.exists():
            return yamlish.load(f)
    raise CapeError(f"no cluster named {name!r} (looked for <dir>/{name}/cluster.yaml in "
                    + ", ".join(str(d) for d in cluster_dirs()) + ")")


def cluster_rules(name: str) -> Path | None:
    """The cluster's `RULES.md` (beside its cluster.yaml): the rules for runs sent there with cape. None without one."""
    for d in cluster_dirs():
        if (d / name / "cluster.yaml").exists():
            f = d / name / "RULES.md"
            return f if f.exists() else None
    return None


def driver(name: str) -> Driver:
    cfg = cluster_config(name)
    kind = cfg.get("driver")
    try:
        mod = importlib.import_module(f"{__package__}.drivers.{kind}")
    except ImportError:
        raise CapeError(f"cluster {name}: unknown driver {kind!r}") from None
    return mod.DRIVER(name, cfg)
