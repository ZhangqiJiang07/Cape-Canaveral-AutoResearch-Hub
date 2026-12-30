"""`cape init`: bring a project in.

0. A new project (no exps/project.yaml; --cluster required): write exps/project.yaml, exps/ENV.md, exps/LESSONS.md
   and exps/INDEX.md from cape/lab_infra/records/templates/, with what can be known filled in (project name, main branch, cluster,
   environment name) and the rest left as "FILL: ..." values that say what to write. Fill them in, then run
   `cape init` again: it lists what is still unfilled, and registers the project only when project.yaml is complete.
1. Check: exps/project.yaml and exps/ENV.md are complete; INDEX.md is rebuilt if it is stale.
2. Show the changes as a diff; write them only with --apply. Nothing is committed: you review and commit.
3. With --apply, register the project in ~/.cape/projects.json (not while project.yaml has FILL: values).

`cape init --remove <area>/<project>` takes a project out again: it deletes the registration, and nothing else (the
project's files, its data on the clusters and the Job Pool's history stay). Refused while the project has jobs waiting or
running, or a rover that is active or landed. `cape init --apply` in the project registers it again.
"""
from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from pathlib import Path

from cape import gitops, state, yamlish
from cape.config import Project, unfilled, validate
from cape.errors import CapeError
from cape.lab_infra.records import envledger, model

TEMPLATES = Path(__file__).resolve().parent / "templates"
DEFAULT_ENV_NAME = "default"


@dataclass
class Plan:
    root: Path
    name: str
    changes: dict = field(default_factory=dict)     # path -> (old text or None, new text)
    notes: list = field(default_factory=list)
    complete: bool = True                           # project.yaml has no FILL: value: the project can be registered

    def diff(self) -> str:
        out = []
        for path, (old, new) in self.changes.items():
            rel = path.relative_to(self.root).as_posix()
            out += difflib.unified_diff((old or "").splitlines(keepends=True), new.splitlines(keepends=True),
                                        f"a/{rel}", f"b/{rel}")
        return "".join(out)


# ---------------------------------------------------------------- plan / apply
def _fill(text: str, **values) -> str:
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    return text


def new_project(root: Path, cluster: str | None, env: str | None) -> Plan:
    """A project with no exps/project.yaml: its files from the templates (nothing is written here)."""
    from cape.lab_infra.clusters.interface import driver
    if not cluster:
        raise CapeError("exps/project.yaml not found: this is a new project. Say which cluster it runs on, "
                        "`cape init --cluster <name>` (`cape cluster show` lists them), and cape writes "
                        "exps/project.yaml and exps/ENV.md for you to fill in")
    driver(cluster)                                  # an unknown cluster stops here
    values = {"project": root.name, "main_branch": gitops.current_branch(root), "cluster": cluster,
              "env": env or DEFAULT_ENV_NAME}
    exps = root / "exps"
    files = {exps / "project.yaml": _fill((TEMPLATES / "project.yaml").read_text(), **values),
             exps / "ENV.md": _fill((TEMPLATES / "ENV.md").read_text(), **values),
             exps / "LESSONS.md": _fill((TEMPLATES / "LESSONS.md").read_text(), **values)}
    raw = validate(yamlish.loads(files[exps / "project.yaml"], "exps/project.yaml"), "exps/project.yaml")
    files[exps / "INDEX.md"] = model.render_index(root, raw)
    p = Plan(root=root, name=root.name, complete=False)
    for path, text in files.items():
        if path.exists():
            raise CapeError(f"{path} already exists, but exps/project.yaml does not: move it away or write "
                            "exps/project.yaml by hand (template: cape/lab_infra/records/templates/project.yaml)")
        p.changes[path] = (None, text)
    p.notes += [f"exps/project.yaml: fill in {k}" for k in unfilled(raw)]
    p.notes += envledger.usable_problems(None, values["env"], cluster,
                                         envs=envledger.parse(files[exps / "ENV.md"]))
    p.notes.append("next: --apply, fill in every FILL: value (the comments in each file say what to write), "
                   "then run `cape init` again to check and register the project")
    return p


def plan(start, cluster: str | None = None, env: str | None = None) -> Plan:
    root = gitops.main_checkout(Path(start))
    py = root / "exps" / "project.yaml"
    if not py.exists():
        return new_project(root, cluster, env)
    raw = model.load_yaml(py)
    Project.load(root)                               # a project.yaml with no clusters block stops here
    p = Plan(root=root, name=model.project_name(raw, root))
    todo = unfilled(raw)
    p.notes += [f"exps/project.yaml: fill in {k} (it still says FILL:)" for k in todo]
    p.complete = not todo
    for name, b in raw["clusters"].items():
        de = (b or {}).get("default_env")
        if de:
            p.notes += envledger.usable_problems(root, de, name)
        else:
            p.notes.append(f"clusters.{name} has no default_env")
    idx = root / "exps" / "INDEX.md"
    new_idx = model.render_index(root)
    old_idx = idx.read_text() if idx.exists() else None
    if old_idx != new_idx:
        p.changes[idx] = (old_idx, new_idx)
    return p


def apply(p: Plan) -> Path | None:
    """Write the changes; register the project if project.yaml is complete (returns the registry, else None)."""
    for path, (_, new) in p.changes.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(new)
    if not p.complete:
        return None
    reg = state.home() / "projects.json"
    entries = [e for e in state.read_json(reg, []) if e.get("root") != str(p.root)]
    entries.append({"name": p.name, "root": str(p.root), "registered_at": state.now()})
    state.write_json(reg, sorted(entries, key=lambda e: e["name"]))
    return reg


def remove(name: str, rovers: list[str]) -> Path:
    """Delete a project's registration. `rovers`: its rovers that are not finished with (the caller knows them)."""
    from cape.lab_infra import job_pool
    entries = registered()
    if name not in [e["name"] for e in entries]:
        raise CapeError(f"no project {name!r} is registered: known are "
                        f"{', '.join(e['name'] for e in entries) or '(none)'}")
    live = [j["run_id"] for j in job_pool.jobs("WHERE project=?", (name,))
            if j["status"] in (job_pool.PENDING, *job_pool.ACTIVE)]
    if live:
        raise CapeError(f"{name} still has jobs waiting or running: {', '.join(live)}. Let them end, or `cape cancel` them")
    if rovers:
        raise CapeError(f"{name} still has rovers that are active or landed: {', '.join(rovers)}. "
                        "First abort the active ones, then catch or salvage each")
    reg = state.home() / "projects.json"
    state.write_json(reg, [e for e in entries if e["name"] != name])
    return reg


def registered() -> list[dict]:
    return state.read_json(state.home() / "projects.json", [])
