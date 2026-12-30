"""The lab, read-only: the Job Pool that all projects share, each project (a lab of its own: its mainline and its
rovers), and one experiment.

What is read, and nothing is written:
  - NEEDS YOU: cape.notify.needs(peek=True), the same facts as `cape tower` and notifications, read without a lock;
  - the Job Pool (pool.db, read-only): every job, by cluster and lane;
  - each cluster's cluster.yaml (slots, free lane, cost unit); no cluster is contacted;
  - when `cape job-pool tick` last ran (~/.cape/logs/last_scheduled_tick), and which sender notify.json names (only
    that: its secrets are not read);
  - the registered projects (~/.cape/projects.json, and any other project a job or a rover names), each one's exps/project.yaml and the experiment records in its
    main checkout (as `cape exps list` does), and the rover records.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from cape.lab_infra import job_pool
from cape.members.mainline import notify
from cape.members import rover
from cape import state, yamlish
from cape.lab_infra.clusters import interface
from cape.config import Project
from cape.lab_infra.records.init import registered
from cape.lab_infra.records import model

from . import trajectory

ACTIVE = ("queued", "running")          # cape.cluster.interface.ACTIVE: on the cluster
PENDING = "pending"                     # in the Pool, waiting for a slot
ENDED = ("done", "failed", "cancelled", "lost")
RECENT_H = 24                           # ended jobs shown, and spending counted, over this many hours
DOC_NAMES = ("INDEX.md", "LESSONS.md", "ENV.md")


def now() -> dt.datetime:
    return dt.datetime.now().astimezone()


def when(iso: str | None) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(iso) if iso else None
    except ValueError:
        return None


def recent(iso: str | None, hours: float = RECENT_H, at: dt.datetime | None = None) -> bool:
    t = when(iso)
    return bool(t) and ((at or now()) - t).total_seconds() <= hours * 3600


def lane(job: dict) -> str:
    """'free' or 'paid', as the Pool counts it (cape.job_pool._lane)."""
    try:
        return "free" if json.loads(job["spec"]).get("resources", {}).get("free") else "paid"
    except (ValueError, AttributeError):
        return "paid"


def who(job: dict) -> str:
    return job["rover"] or "mainline"


# ---------------------------------------------------------------- the Job Pool
def _tick() -> str | None:
    f = job_pool.last_tick_file()
    return f.read_text().strip() or None if f.exists() else None


def _sender() -> str | None:
    """The sender notify.json names, or None when notifications are off. The rest of the file is not read out."""
    f = state.home() / "notify.json"
    try:
        cfg = json.loads(f.read_text()) if f.exists() else None
    except ValueError:
        return None
    return str(cfg["sender"]) if isinstance(cfg, dict) and cfg.get("sender") else None


def known_projects(jobs: list[dict] | None = None) -> list[dict]:
    """The registered projects, then any other project a job or a rover names (one that `cape init --apply` never
    registered, or whose registration was removed): {name, root, registered}."""
    out = [dict(p, registered=True) for p in registered()]
    seen = {p["name"] for p in out}
    others = [(j["project"], j["root"]) for j in (job_pool.jobs(readonly=True) if jobs is None else jobs)]
    others += [(r["project"], r.get("root")) for r in rover.all_rovers() if r and r.get("project")]
    for name, root in others:
        if name not in seen and root:
            seen.add(name)
            out.append({"name": name, "root": root, "registered": False})
    return out


def _project(name: str) -> dict | None:
    return next((x for x in known_projects() if x["name"] == name), None)


def configured_clusters() -> list[dict]:
    """Every cluster registered under interface.cluster_dirs() (<dir>/<name>/cluster.yaml), in search priority order."""
    out: list[dict] = []
    seen: set[str] = set()
    home_dir = state.home() / "cluster_instances"
    for d in interface.cluster_dirs():
        if not d.exists():
            continue
        for y in sorted(d.glob("*/cluster.yaml")):
            name = y.parent.name
            if name in seen:
                continue
            seen.add(name)
            if d == home_dir:
                src = "~/.cape/cluster_instances"
            else:
                src = str(d)
            try:
                cfg = yamlish.load(y)
                drv = interface.driver(name)
                cap = drv.capacity()
                raw_gpus = cfg.get("gpus")
                gpus = [str(k) for k in (raw_gpus.keys() if isinstance(raw_gpus, dict) else (raw_gpus or []))]
                out.append({
                    "name": name,
                    "driver": str(cfg.get("driver") or "?"),
                    "slots": cap["slots"],
                    "free_slots": cap["free_slots"],
                    "cost_unit": str(cfg.get("cost_unit") or ""),
                    "gpus": gpus,
                    "has_rules": (y.parent / "RULES.md").is_file(),
                    "source": src,
                    "problem": None,
                })
            except Exception as e:
                out.append({
                    "name": name, "driver": "?", "slots": 0, "free_slots": 0, "cost_unit": "",
                    "gpus": [], "has_rules": (y.parent / "RULES.md").is_file(), "source": src, "problem": str(e),
                })
    return out


def _cluster_names(jobs: list[dict], instances: list[dict] | None = None) -> list[str]:
    """All configured cluster_instances, those the registered projects name, and any with a job now or in RECENT_H."""
    names = {j["cluster"] for j in jobs if j["status"] not in ENDED or recent(j["ended_at"])}
    names |= {c["name"] for c in (configured_clusters() if instances is None else instances)}
    for p in registered():
        try:
            names |= set(Project.load(Path(p["root"])).cfg.get("clusters") or {})
        except Exception:
            continue
    return sorted(names)


def clusters(jobs: list[dict], at: dt.datetime | None = None, instances: list[dict] | None = None) -> list[dict]:
    """Per cluster: each lane's slots and the jobs in them (mainline and rover), what waits in the Pool, and what
    the jobs that ended in the last RECENT_H hours cost. Counted from pool.db; the cluster itself is not asked."""
    inst_map = {c["name"]: c for c in (configured_clusters() if instances is None else instances)}
    out = []
    for name in _cluster_names(jobs, list(inst_map.values())):
        mine = [j for j in jobs if j["cluster"] == name]
        inst = inst_map.get(name)
        try:
            d = interface.driver(name)
            cap, unit, problem = d.capacity(), d.cfg.get("cost_unit"), None
        except Exception as e:                         # a job's cluster whose config is gone: still a fact
            cap, unit, problem = {"slots": 0, "free_slots": 0}, None, str(e)
        lanes = {}
        for ln, slots in (("paid", cap["slots"]), ("free", cap["free_slots"])):
            busy = [j for j in mine if j["status"] in ACTIVE and lane(j) == ln]
            lanes[ln] = {"slots": slots, "used": len(busy),
                         "mainline": sum(1 for j in busy if not j["rover"]),
                         "rover": sum(1 for j in busy if j["rover"])}
        spent = [j for j in mine if j["status"] in ENDED and recent(j["ended_at"], at=at)]
        out.append({"name": name, "lanes": lanes, "pending": sum(1 for j in mine if j["status"] == PENDING),
                    "spent_recent": sum(j["cost"] or 0 for j in spent),
                    "unit": unit or next((j["cost_unit"] for j in spent if j["cost_unit"]), None),
                    "driver": inst["driver"] if inst else "?",
                    "gpus": inst["gpus"] if inst else [],
                    "source": inst["source"] if inst else "",
                    "has_rules": inst["has_rules"] if inst else False,
                    "problem": problem})
    return out


def pool(at: dt.datetime | None = None, jobs: list[dict] | None = None) -> dict:
    """The JOB POOL block: tick and notifications, NEEDS YOU, clusters, cluster_instances, and jobs."""
    jobs = job_pool.jobs(readonly=True) if jobs is None else jobs
    insts = configured_clusters()
    tick = _tick()
    t = when(tick)
    return {
        "tick": tick, "tick_age_s": ((at or now()) - t).total_seconds() if t else None,
        "sender": _sender(),
        "needs": [n["text"] for n in notify.needs(peek=True)],
        "cluster_instances": insts,
        "clusters": clusters(jobs, at, instances=insts),
        "active": [j for j in jobs if j["status"] in ACTIVE + (PENDING,)],
        "ended": [j for j in jobs if j["status"] in ENDED and recent(j["ended_at"], at=at)],
    }


# ---------------------------------------------------------------- projects
def _mainline(root: Path) -> list[dict]:
    """The mainline experiments in the project's main checkout (not a rover's), as `cape exps list` reads them."""
    try:
        return [e for e in model.all_experiments(root) if not model.rover_of(e)]
    except Exception:
        return []


def _counts(values) -> dict:
    out: dict = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return out


def _last(*isos) -> str | None:
    ts = [(when(x), x) for x in isos if when(x)]
    return max(ts)[1] if ts else None


def projects(jobs: list[dict] | None = None) -> list[dict]:
    """The PROJECTS block: one line per registered project, and per other project with a job or a rover to look after."""
    jobs = job_pool.jobs(readonly=True) if jobs is None else jobs
    rovers = [r for r in rover.all_rovers() if r and r.get("project")]
    out = []
    for p in known_projects(jobs):
        name, root = p["name"], Path(p["root"])
        mine = [j for j in jobs if j["project"] == name]
        rs = [r for r in rovers if r["project"] == name]
        if not p["registered"] and not (any(j["status"] in ACTIVE + (PENDING,) for j in mine)
                                        or any(r.get("status") in (rover.ACTIVE, "landed") for r in rs)):
            continue                                   # taken out (`cape init --remove`): its pages still open by link
        out.append({
            "name": name, "root": str(root), "exists": root.exists(), "registered": p["registered"],
            "mainline": _counts(e.get("status") or "?" for e in _mainline(root)),
            "rovers": _counts(r.get("status") or "?" for r in rs),
            "jobs_active": sum(1 for j in mine if j["status"] in ACTIVE + (PENDING,)),
            "last": _last(*(x for j in mine for x in (j["submitted_at"], j["ended_at"])),
                          *(x for r in rs for x in (r.get("launched_at"), r.get("last_woken_at"), r.get("landed_at"),
                                                    r.get("caught_at")))),
        })
    return out


def project(name: str) -> dict | None:
    """One project's page: its settings, its mainline experiments with their jobs, its rovers. None if unknown."""
    p = _project(name)
    if not p:
        return None
    root = Path(p["root"])
    try:
        cfg = Project.load(root).cfg
    except Exception as e:
        cfg = {"problem": str(e)}
    jobs = [j for j in job_pool.jobs(readonly=True) if j["project"] == name]
    exps = []
    for e in _mainline(root):
        js = [j for j in jobs if j["exp_id"] == e.get("exp_id") and not j["rover"]]
        concl = e["_dir"] / "conclusion.md"
        exps.append({
            "exp_id": e.get("exp_id"), "status": e.get("status"),
            "question": e.get("question") or "",
            "summary": e.get("summary") or "",
            "abandoned_reason": e.get("abandoned_reason") or "",
            "archived_at": e.get("archived_at") or "",
            "conclusion_doc": str(concl.relative_to(root)) if concl.is_file() else None,
            "jobs": len(js), "ended": sum(1 for j in js if j["status"] in ENDED),
            "cost": sum(j["cost"] or 0 for j in js),
            "unit": next((j["cost_unit"] for j in js if j["cost_unit"]), None),
        })
    rs = [r for r in rover.all_rovers() if r and r.get("project") == name]
    rs.sort(key=lambda r: r.get("launched_at") or "", reverse=True)
    rs.sort(key=lambda r: r.get("status") != rover.ACTIVE)
    return {"name": name, "root": str(root), "registered": p["registered"], "main_branch": cfg.get("main_branch"),
            "default_cluster": cfg.get("default_cluster"), "problem": cfg.get("problem"),
            "docs": [f"exps/{n}" for n in DOC_NAMES if (root / "exps" / n).is_file()],
            "experiments": exps, "rovers": [dict(r, activity=trajectory.activity(r)) for r in rs]}


# ---------------------------------------------------------------- one experiment
def _where(name: str, exp_id: str) -> tuple[dict, Path] | None:
    """The experiment and the checkout it is in: the main checkout, else a flying rover's worktree."""
    p = _project(name)
    if not p:
        return None
    places = [Path(p["root"])] + [Path(r["worktree"]) for r in rover.all_rovers()
                                  if r and r.get("project") == name and r.get("worktree")
                                  and Path(r["worktree"]).exists()]
    for place in places:
        try:
            return model.find_exp(place, exp_id), place
        except Exception:
            continue
    return None


def experiment(name: str, exp_id: str) -> dict | None:
    """One experiment's page: its experiment.yaml, the documents it has, and every job of it. None if not found."""
    got = _where(name, exp_id)
    if not got:
        return None
    e, checkout = got
    d = e["_dir"]
    docs = sorted(str(f.relative_to(checkout)) for f in d.rglob("*.md") if f.is_file())
    jobs = [j for j in job_pool.jobs(readonly=True) if j["project"] == name and j["exp_id"] == exp_id]
    jobs.sort(key=lambda j: (j["trial"], j["run_id"]))
    return {"project": name, "exp_id": exp_id, "checkout": str(checkout), "dir": str(d.relative_to(checkout)),
            "fields": {k: v for k, v in e.items() if not k.startswith("_")}, "rover": model.rover_of(e),
            "docs": docs, "jobs": jobs}


def read_doc(name: str, rel: str) -> tuple[str, str] | None:
    """A project's experiment records, read-only: a file under exps/ of its main checkout or of a flying rover's
    worktree. (path shown, text), or None if outside exps/ or missing."""
    p = _project(name)
    clean = rel.strip().replace("\\", "/")
    if not p or not clean.startswith("exps/") or ".." in Path(clean).parts:
        return None
    places = [Path(p["root"])] + [Path(r["worktree"]) for r in rover.all_rovers()
                                  if r and r.get("project") == name and r.get("worktree")]
    for place in places:
        base = (place / "exps").resolve()
        f = (place / clean).resolve()
        if (f == base or base in f.parents) and f.is_file():
            return str(f), f.read_text(errors="replace")
    return None
