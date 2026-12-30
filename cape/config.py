"""A project's configuration, exps/project.yaml, and the names and paths derived from it.

Format:

    main_branch: main
    default_cluster: <name>
    collect: [...]                 # and the other experiment-record keys, unchanged
    retention_keep: [...]
    clusters:
      <name>: {code_dir: ..., data_root: ..., default_env: ..., default_gpu: ...,
               origin: <the URL the cluster clones from, if not the same as this checkout's origin>}
    default_agent: {agent: ..., model: ...}
    env: {NAME: value}             # every job's extra environment variables ({run_dir}, {data_root} ... filled in)
    rover_env: {NAME: value}       # a rover's jobs only, over env:; read from main (job_pool._job_env)

Each `clusters.<name>` block is the project's binding to that cluster. The core passes it, whole and unread, to
the cluster's driver.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from cape import gitops, yamlish
from cape.errors import CapeError

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
ROVER_BRANCH_PREFIX = "rover/"

FILL = "FILL:"          # a value `cape init` left for you to fill in (templates in cape/lab_infra/records/templates/)


def unfilled(value, where: str = "") -> list[str]:
    """The keys (dotted) whose value is still a "FILL: ..." placeholder."""
    if isinstance(value, dict):
        return [k for key, v in value.items() for k in unfilled(v, f"{where}.{key}" if where else str(key))]
    if isinstance(value, list):
        return [k for i, v in enumerate(value) for k in unfilled(v, f"{where}[{i}]")]
    return [where] if isinstance(value, str) and value.strip().startswith(FILL) else []


def check_slug(slug: str) -> str:
    if not SLUG_RE.match(slug or ""):
        raise CapeError(f"bad rover slug {slug!r}: lowercase letters, digits and '-', 2-41 characters")
    return slug


def validate(cfg: dict, where: str) -> dict:
    cfg = dict(cfg)
    cfg["main_branch"] = cfg.get("main_branch") or "main"
    clusters = cfg.get("clusters") or {}
    if not isinstance(clusters, dict) or not all(isinstance(v, dict) for v in clusters.values()):
        raise CapeError(f"{where}: `clusters` must map each cluster name to a {{...}} block")
    cfg["clusters"] = {k: dict(v) for k, v in clusters.items()}
    dc = cfg.get("default_cluster")
    if not dc and len(clusters) == 1:
        dc = next(iter(clusters))
    if dc and dc not in clusters:
        raise CapeError(f"{where}: default_cluster {dc!r} has no block under `clusters`")
    cfg["default_cluster"] = dc
    if cfg.get("default_agent") is not None and not isinstance(cfg["default_agent"], dict):
        raise CapeError(f"{where}: default_agent must be {{agent: ..., model: ...}}")
    return cfg


@dataclass
class Project:
    """A project's main checkout and its configuration."""
    root: Path
    cfg: dict

    @classmethod
    def load(cls, start) -> "Project":
        root = gitops.main_checkout(Path(start))
        py = root / "exps" / "project.yaml"
        if not py.exists():
            raise CapeError(f"{py} not found: this project is not on the experiment workflow")
        raw = yamlish.load(py)
        if "clusters" not in raw:
            raise CapeError(f"{py} has no `clusters:` block: say where the project lives on each cluster "
                            "(format: cape/lab_infra/records/templates/project.yaml)")
        return cls(root=root, cfg=validate(raw, str(py)))

    # ---- configuration
    @property
    def name(self) -> str:
        area, project = self.cfg.get("area"), self.cfg.get("project")
        return f"{area}/{project}" if area and project else self.root.name

    @property
    def main_branch(self) -> str:
        return self.cfg["main_branch"]

    @property
    def default_cluster(self) -> str | None:
        return self.cfg["default_cluster"]

    @property
    def clusters(self) -> dict:
        return self.cfg["clusters"]

    def binding(self, cluster: str | None = None) -> dict:
        """This project's block for a cluster (default: default_cluster), for that cluster's driver."""
        name = cluster or self.default_cluster
        if not name:
            raise CapeError(f"{self.name}: no cluster given and no default_cluster")
        if name not in self.clusters:
            raise CapeError(f"{self.name}: exps/project.yaml has no block for cluster {name!r}")
        todo = unfilled(self.clusters[name], f"clusters.{name}")
        if todo:
            raise CapeError(f"exps/project.yaml: fill in {', '.join(todo)} first (they still say FILL:)")
        return self.clusters[name]

    @property
    def default_agent(self) -> dict:
        return dict(self.cfg.get("default_agent") or {})

    # ---- rovers: names and paths
    @property
    def rovers_dir(self) -> Path:
        """Where rover worktrees live: next to the project, <project>.rovers/."""
        return self.root.parent / f"{self.root.name}.rovers"

    def rover_worktree(self, slug: str) -> Path:
        return self.rovers_dir / check_slug(slug)

    @staticmethod
    def rover_branch(slug: str) -> str:
        return ROVER_BRANCH_PREFIX + check_slug(slug)

    @staticmethod
    def rover_files(checkout: Path, slug: str) -> Path:
        """A rover's own files (protocol, journal, report) inside a checkout: rovers/<slug>/."""
        return Path(checkout) / "rovers" / check_slug(slug)
