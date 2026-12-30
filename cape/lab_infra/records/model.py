"""Experiment records: the exps/ library of a checkout (the mainline's, or a rover's worktree).

This module holds the record model as plain functions (no printing, no argv), `commands.py` the `cape exps` commands.

A checkout's records:
    exps/project.yaml                      the project's configuration (cape/config.py); the record keys below
    exps/INDEX.md                          derived view of every experiment.yaml (never edited by hand)
    exps/LESSONS.md                        one-line lessons, each citing an exp_id
    exps/ENV.md                            the environment ledger (envledger.py)
    exps/[<stage>/]<YYYY_MM>/<exp_id>/     experiment.yaml, plan.md, conclusion.md, trials/<trial>/<run>/...

cape owns only the machine part of a record: experiment.yaml, and the names of the files. What goes in plan.md,
conclusion.md and a run's analysis.md is the business of the skill that writes them; each skill keeps its own
template next to its SKILL.md.

Status: cape knows only the two terminal ones (TERMINAL). `concluded` needs conclusion.md and a one-line summary,
`abandoned` an abandoned_reason; only these can be archived or cleaned. Every other value (planning, approved, running, ...) is the brain's that writes it (a
mainline skill, a research loop): any lowercase word, which cape does not check.

Record keys read from project.yaml: area, project, stages, id_prefix, collect, retention_keep, smoke_trials.

An experiment's rover is `rover:`; `cluster:` and `env:` say where it ran; inside a rover's worktree new exp_ids
carry the rover's slug. Collecting runs and cleaning their artifacts touch a cluster: they are in job_pool.
"""
from __future__ import annotations

import datetime as dt
import difflib
import json
import re
from pathlib import Path

from cape import gitops, yamlish
from cape.config import ROVER_BRANCH_PREFIX, SLUG_RE
from cape.errors import CapeError
from cape.lab_infra.records import envledger

TERMINAL = ("concluded", "abandoned")
STATUS_RE = re.compile(r"^[a-z][a-z_-]*$")          # any other status is the brain's: a lowercase word
FIELD_ORDER = ["exp_id", "date", "stage", "question", "status", "code_change", "trials", "cluster", "env", "related",
               "summary", "approved_at", "concluded_at", "abandoned_reason",
               "archived_at", "archived_reason", "superseded_by",
               "rover", "protocol_version", "endorsement"]
SETTABLE = [k for k in FIELD_ORDER if k not in ("exp_id", "archived_at", "archived_reason", "superseded_by")]
ENDORSEMENTS = ("agent", "human")   # rover experiments: concluded by the rover's agent, or endorsed by the user
ARCHIVABLE = TERMINAL     # archiving is orthogonal to status: unarchive restores exactly
EXP_RE = re.compile(r"^(?:([a-z]+)-)?(\d{8})-(\d{3})-([a-z0-9][a-z0-9-]*)$")  # optional stage prefix (id_prefix)
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")   # cluster names
# Small run records worth collecting from any run (the job runner's own files are added by cape/lab_infra/clusters/).
DEFAULT_COLLECT = ["*.json",
                   "training/**/*", "eval/**/*.json", "checkpoint-*/trainer_state.json",
                   "final/config.json", "final/generation_config.json",
                   "checkpoints/**/trainer_state.json"]


# ---------------------------------------------------------------- the checkout and its project
def checkout_of(start) -> Path:
    """The checkout whose records to use: the one `start` is in (a rover works on its own worktree's exps/)."""
    root = gitops.toplevel(Path(start))
    if not (root / "exps" / "project.yaml").exists():
        raise CapeError(f"{root}/exps/project.yaml not found: not a project on the experiment workflow")
    return root


def rover_here(checkout: Path) -> str | None:
    """The rover whose worktree this is (its branch is rover/<slug>), else None (the mainline)."""
    branch = gitops.current_branch(checkout)
    return branch[len(ROVER_BRANCH_PREFIX):] if branch.startswith(ROVER_BRANCH_PREFIX) else None


def load_yaml(path: Path) -> dict:
    try:
        return yamlish.load(path)
    except yamlish.YamlError as e:
        raise CapeError(str(e)) from None


def project(checkout: Path) -> dict:
    return load_yaml(checkout / "exps" / "project.yaml")


def project_name(p: dict, checkout: Path) -> str:
    return f"{p['area']}/{p['project']}" if p.get("area") and p.get("project") else checkout.name


# ---------------------------------------------------------------- experiment.yaml
def dump_value(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    s = str(v)
    if re.fullmatch(r"[A-Za-z0-9._/-]+", s) and s not in ("true", "false", "null"):
        return s
    return json.dumps(s, ensure_ascii=False)


def write_experiment(path: Path, e: dict) -> None:
    e = {k: v for k, v in e.items() if k != "_dir"}
    keys = [k for k in FIELD_ORDER if k in e] + [k for k in e if k not in FIELD_ORDER]
    Path(path).write_text("".join(f"{k}: {dump_value(e[k])}\n" for k in keys))


def all_experiments(checkout: Path) -> list[dict]:
    exps = []
    for ey in sorted((checkout / "exps").glob("**/experiment.yaml")):
        e = load_yaml(ey)
        e["_dir"] = ey.parent
        exps.append(e)
    return sorted(exps, key=lambda e: e.get("exp_id", ""))


def find_exp(checkout: Path, exp_id: str) -> dict:
    for e in all_experiments(checkout):
        if e.get("exp_id") == exp_id:
            return e
    raise CapeError(f"experiment {exp_id} not found under {checkout}/exps")


def rover_of(e: dict) -> str | None:
    """The rover an experiment belongs to."""
    return e.get("rover")


# ---------------------------------------------------------------- new
def new_exp_id(existing: list[dict], date: dt.date, slug: str, prefix: str | None = None,
               rover: str | None = None) -> str:
    """[prefix-]YYYYMMDD-NNN-slug; NNN = 1 + the highest used that day with that prefix. Inside a rover's worktree
    the slug starts with the rover's, so ids from parallel rovers and the mainline never collide."""
    if rover and not (slug == rover or slug.startswith(rover + "-")):
        slug = f"{rover}-{slug}"
    ymd = date.strftime("%Y%m%d")
    used = []
    for e in existing:
        m = EXP_RE.match(e.get("exp_id") or "")
        if m and m.group(2) == ymd and m.group(1) == prefix:
            used.append(int(m.group(3)))
    return (f"{prefix}-" if prefix else "") + f"{ymd}-{max(used, default=0) + 1:03d}-{slug}"


def create(checkout: Path, slug: str, question: str, date: dt.date | None = None, stage: str | None = None,
           related: list[str] | None = None) -> tuple[str, Path]:
    p = project(checkout)
    if not SLUG_RE.match(slug or ""):
        raise CapeError("--slug must be lowercase letters, digits and '-', 2-41 characters")
    stages = p.get("stages") or []
    if stages and stage not in stages:
        raise CapeError(f"this project needs --stage, one of {stages}")
    if not stages and stage:
        raise CapeError("this project has no stages; drop --stage")
    date = date or dt.date.today()
    prefix = (p.get("id_prefix") or {}).get(stage) if stage else None
    rover = rover_here(checkout)
    exp_id = new_exp_id(all_experiments(checkout), date, slug, prefix, rover)
    d = checkout / "exps" / (stage or "") / date.strftime("%Y_%m") / exp_id
    d.mkdir(parents=True)
    e = {"exp_id": exp_id, "date": date.isoformat()}
    if stage:
        e["stage"] = stage
    e.update(question=question, status="planning", code_change=None, trials=[], related=related or [], summary="")
    if rover:
        e["rover"] = rover
    write_experiment(d / "experiment.yaml", e)
    write_index(checkout)
    return exp_id, d


# ---------------------------------------------------------------- set
def assign(e: dict, assignments: list[str], stages: list[str], today: dt.date | None = None) -> dict:
    """Apply `key=value` assignments to an experiment (a new dict); raises on anything not allowed. `stages`: the
    project's (project.yaml), [] if it has none."""
    e = dict(e)
    today = today or dt.date.today()
    for kv in assignments:
        k, sep, v = kv.partition("=")
        if not sep:
            raise CapeError(f"expected key=value, got {kv!r}")
        if k in ("trials", "related"):
            val = [x.strip() for x in v.split(",") if x.strip()]
        elif k == "code_change":
            if v not in ("true", "false"):
                raise CapeError("code_change must be true or false")
            val = v == "true"
        elif k == "status":
            if not STATUS_RE.match(v):
                raise CapeError("status must be a lowercase word (cape knows concluded and abandoned; "
                                "the others are your skill's or research loop's)")
            val = v
            if v == "concluded" and not e.get("concluded_at"):
                e["concluded_at"] = today.isoformat()
        elif k == "stage":
            if v not in stages:
                raise CapeError((f"stage must be one of {', '.join(stages)}" if stages else "this project has no stages")
                                + f", got {v!r}. How far an experiment has come is its status: status=<word>, such as "
                                "status=concluded")
            val = v
        elif k == "exp_id":
            raise CapeError("exp_id cannot be changed")
        elif k in ("archived_at", "archived_reason", "superseded_by"):
            raise CapeError("use `exps archive` / `exps unarchive`")
        elif k == "endorsement":
            if v not in ENDORSEMENTS:
                raise CapeError(f"endorsement must be one of {ENDORSEMENTS}")
            val = v
        elif k == "rover":
            if not SLUG_RE.match(v):
                raise CapeError("rover must be a slug (lowercase letters, digits and '-')")
            val = v
        elif k == "cluster":
            if not NAME_RE.match(v):
                raise CapeError("cluster must be a cluster name (lowercase letters, digits, '-' and '_')")
            val = v
        elif k == "env":
            if not v or any(c.isspace() for c in v):
                raise CapeError("env must be an environment name from exps/ENV.md")
            val = v
        elif k == "protocol_version":
            if not re.fullmatch(r"\d+(\.\d+)?", v):
                raise CapeError("protocol_version must look like 3 or 3.1")
            val = v
        elif k in SETTABLE:
            val = v
        else:
            near = difflib.get_close_matches(k, SETTABLE, n=1)
            raise CapeError(f"no field {k!r}" + (f"; did you mean {near[0]}?" if near else "")
                            + f" The fields you can set: {', '.join(SETTABLE)}")
        e[k] = val
    if e.get("status") == "abandoned" and not e.get("abandoned_reason"):
        raise CapeError('abandoning needs abandoned_reason="..."')
    return e


def update(checkout: Path, exp_id: str, assignments: list[str]) -> Path:
    e = find_exp(checkout, exp_id)
    d = e["_dir"]
    write_experiment(d / "experiment.yaml", assign(e, assignments, project(checkout).get("stages") or []))
    write_index(checkout)
    return d / "experiment.yaml"


# ---------------------------------------------------------------- INDEX.md
def first_line(text, limit: int = 160) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def render_index(checkout: Path, p: dict | None = None) -> str:
    p = project(checkout) if p is None else p
    every = sorted(all_experiments(checkout), key=lambda e: e.get("exp_id", ""), reverse=True)
    exps = [e for e in every if not e.get("archived_at")]
    archived = [e for e in every if e.get("archived_at")]
    order = sorted({e.get("status") or "?" for e in exps}, key=lambda s: (s in TERMINAL, TERMINAL.index(s) if s in TERMINAL else 0, s))
    counts = {s: sum(1 for e in exps if (e.get("status") or "?") == s) for s in order}
    lines = [
        f"# Experiments: {p.get('area')}/{p.get('project')}",
        "",
        "> Generated by `cape exps index` from each experiment's `experiment.yaml`. Do not edit by hand.",
        "> Read this table and [LESSONS.md](LESSONS.md) before you plan a new experiment.",
        "",
        "Experiments: {}".format(len(exps)) + "".join(f" · {s} {n}" for s, n in counts.items() if n)
        + (f" (and {len(archived)} archived, at the end)" if archived else ""),
        "",
        "| experiment | date | question | status | conclusion | related |",
        "|---|---|---|---|---|---|",
    ]
    for e in exps:
        rel = e["_dir"].relative_to(checkout / "exps").as_posix()
        docs = " · ".join(f"[{n.split('.')[0]}]({rel}/{n})" for n in ("plan.md", "conclusion.md")
                          if (e["_dir"] / n).exists())
        summary = first_line(e.get("summary")) or ("—" if e.get("status") != "abandoned"
                                                    else "abandoned: " + first_line(e.get("abandoned_reason")))
        related = ", ".join(e.get("related") or [])
        status = e.get("status") + (f" · rover `{rover_of(e)}`" if rover_of(e) else "")
        if e.get("endorsement") == "agent" and e.get("summary"):
            summary = "[agent's conclusion, not endorsed] " + summary
        lines.append(f"| [{e.get('exp_id')}]({rel}/) {docs} | {e.get('date') or ''} | {first_line(e.get('question'))} "
                     f"| {status} | {summary} | {related} |")
    if archived:
        lines += ["", "## Archived (out of date or overturned: not current evidence)", "",
                  "| experiment | archived | its conclusion | why archived | superseded by |", "|---|---|---|---|---|"]
        for e in archived:
            rel = e["_dir"].relative_to(checkout / "exps").as_posix()
            lines.append(f"| [{e.get('exp_id')}]({rel}/) | {e.get('archived_at')} | {first_line(e.get('summary')) or '—'} "
                         f"| {first_line(e.get('archived_reason'))} | {e.get('superseded_by') or ''} |")
    return "\n".join(lines) + "\n"


def write_index(checkout: Path) -> Path:
    path = checkout / "exps" / "INDEX.md"
    path.write_text(render_index(checkout))
    return path


# ---------------------------------------------------------------- check
def check(checkout: Path) -> tuple[list[str], list[str]]:
    """(errors, warnings) over every record, the INDEX and the environment ledger."""
    from cape.config import unfilled
    errs, warns = [], []
    errs += [f"exps/project.yaml: fill in {k} (it still says FILL:)" for k in unfilled(project(checkout))]
    every = all_experiments(checkout)
    all_ids = [x.get("exp_id") for x in every]
    envs = envledger.load(checkout)
    seen = set()
    for e in every:
        d, eid = e["_dir"], e.get("exp_id")
        where = d.relative_to(checkout)
        if not eid or not EXP_RE.match(eid) or eid != d.name:
            errs.append(f"{where}: exp_id {eid!r} must match the directory name and [prefix-]YYYYMMDD-NNN-slug")
        if eid in seen:
            errs.append(f"{where}: duplicate exp_id {eid}")
        seen.add(eid)
        st = e.get("status")
        if not isinstance(st, str) or not STATUS_RE.match(st):
            errs.append(f"{where}: bad status {st!r} (a lowercase word)")
            continue
        if not e.get("question"):
            errs.append(f"{where}: question is empty")
        if st == "concluded":
            if not (d / "conclusion.md").exists():
                errs.append(f"{where}: concluded but conclusion.md missing")
            if not e.get("summary"):
                errs.append(f"{where}: concluded but summary (one-line conclusion) is empty")
        if st not in TERMINAL and (d / "conclusion.md").exists():
            warns.append(f"{where}: has a conclusion.md, but its status is {st}. If it is finished: cape exps set "
                         f"--exp {eid} status=concluded summary=\"<one line>\"")
        if st == "abandoned" and not e.get("abandoned_reason"):
            errs.append(f"{where}: abandoned without abandoned_reason")
        if e.get("archived_at"):
            if not e.get("archived_reason"):
                errs.append(f"{where}: archived without archived_reason")
            if st not in ARCHIVABLE:
                errs.append(f"{where}: archived but status is {st} (only {'/'.join(ARCHIVABLE)} can be archived)")
            sb = e.get("superseded_by")
            if sb and sb not in all_ids:
                errs.append(f"{where}: superseded_by {sb} not found")
            lessons = checkout / "exps" / "LESSONS.md"
            if lessons.exists() and eid in lessons.read_text():
                warns.append(f"{where}: archived, but LESSONS.md still cites {eid}: review that lesson")
        if e.get("rover") is not None and not SLUG_RE.match(str(e.get("rover"))):
            errs.append(f"{where}: rover {e.get('rover')!r} is not a valid slug")
        if e.get("endorsement") is not None:
            if e.get("endorsement") not in ENDORSEMENTS:
                errs.append(f"{where}: endorsement must be one of {ENDORSEMENTS}, got {e.get('endorsement')!r}")
            if not rover_of(e):
                errs.append(f"{where}: endorsement is only used for rover experiments (rover is not set)")
        if e.get("cluster") is not None and not NAME_RE.match(str(e.get("cluster"))):
            errs.append(f"{where}: cluster {e.get('cluster')!r} is not a cluster name")
        if e.get("env") and envs and not envledger.find(envs, str(e.get("env"))):
            warns.append(f"{where}: env {e.get('env')} is not in exps/ENV.md")
        for r in e.get("related") or []:
            if r not in all_ids:
                warns.append(f"{where}: related {r} not found")
    idx = checkout / "exps" / "INDEX.md"
    if not idx.exists() or idx.read_text() != render_index(checkout):
        errs.append("exps/INDEX.md is missing or stale: run `cape exps index`")
    if not (checkout / "exps" / "LESSONS.md").exists():
        warns.append("exps/LESSONS.md missing")
    for env in envs:
        warns += envledger.problems(env)
    return errs, warns


# ---------------------------------------------------------------- archive
def _require_clean(checkout: Path, paths: list[Path]) -> None:
    rel = [str(Path(p).relative_to(checkout)) for p in paths]
    out = gitops.git(checkout, "status", "--porcelain", "--", *rel, strip=False)
    if out.strip():
        raise CapeError("these files have uncommitted changes; commit or stash them first:\n" + out.rstrip())


def _commit(checkout: Path, paths: list[Path], message: str) -> str:
    sha = gitops.commit(checkout, [str(Path(p).relative_to(checkout)) for p in paths], message)
    if sha is None:
        raise CapeError("nothing to commit")
    return sha


def archive(checkout: Path, exp_id: str, reason: str, superseded_by: str | None = None,
            commit: bool = False, today: dt.date | None = None) -> str | None:
    """Mark a concluded/abandoned experiment as no longer current (reversible). Returns the commit sha if committed."""
    e = find_exp(checkout, exp_id)
    if e.get("archived_at"):
        raise CapeError(f"{exp_id} is already archived ({e['archived_at']}: {e.get('archived_reason')})")
    if e.get("status") not in ARCHIVABLE:
        raise CapeError(f"only {'/'.join(ARCHIVABLE)} experiments can be archived ({exp_id} is {e.get('status')})")
    reason = " ".join((reason or "").split())
    if not reason:
        raise CapeError("--reason is required (why the conclusion no longer holds)")
    if superseded_by:
        if superseded_by == exp_id:
            raise CapeError("an experiment cannot supersede itself")
        find_exp(checkout, superseded_by)
    paths = [e["_dir"] / "experiment.yaml", checkout / "exps" / "INDEX.md"]
    if commit:
        _require_clean(checkout, paths)
    e.update(archived_at=(today or dt.date.today()).isoformat(), archived_reason=reason)
    if superseded_by:
        e["superseded_by"] = superseded_by
    write_experiment(e["_dir"] / "experiment.yaml", e)
    write_index(checkout)
    if commit:
        msg = f"exps: archive {exp_id}" + (f" (superseded by {superseded_by})" if superseded_by else "") + f"\n\n{reason}"
        return _commit(checkout, paths, msg)
    return None


def unarchive(checkout: Path, exp_id: str, commit: bool = False) -> str | None:
    e = find_exp(checkout, exp_id)
    if not e.get("archived_at"):
        raise CapeError(f"{exp_id} is not archived")
    paths = [e["_dir"] / "experiment.yaml", checkout / "exps" / "INDEX.md"]
    if commit:
        _require_clean(checkout, paths)
    was = e.get("archived_reason")
    for k in ("archived_at", "archived_reason", "superseded_by"):
        e.pop(k, None)
    write_experiment(e["_dir"] / "experiment.yaml", e)
    write_index(checkout)
    return _commit(checkout, paths, f"exps: unarchive {exp_id}\n\n(was archived: {was})") if commit else None


# ---------------------------------------------------------------- collect / retention rules (used in Phase 2)
def collect_rules(project_cfg: dict, exp: dict) -> list[str]:
    """What to fetch from a run: the project's globs (or the defaults) plus the experiment's own, in that order."""
    out = []
    for g in list(project_cfg.get("collect") or DEFAULT_COLLECT) + list(exp.get("collect") or []):
        if g not in out:
            out.append(g)
    return out


def retention_rules(project_cfg: dict, exp: dict) -> list[str]:
    """What to keep when a run's artifacts are cleaned: the experiment's list replaces the project's whole. It must be
    declared; an empty list is a declaration too (keep only the run's records)."""
    keep = exp.get("retention_keep") if exp.get("retention_keep") is not None else project_cfg.get("retention_keep")
    if not isinstance(keep, list):
        raise CapeError("no retention_keep list in exps/project.yaml or experiment.yaml: declare what to keep first")
    return keep
