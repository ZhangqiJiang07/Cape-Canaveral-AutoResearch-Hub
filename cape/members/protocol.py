"""protocol.md: where a rover sets out from.

The front-matter between the two `---` lines is read by the tools. cape checks only the fields it uses (REQUIRED,
plus use_mainline_slot): who the rover is, where its runs go and the hard budget, and the scope catch checks.
Everything else in it (goal, metric, success, baseline, stop, deliverables, budget.max_experiments, ...) is for the
rover's brain: the research loop's README says what it needs, the command-rovers skill fills them in from it. The tools only ever read main's copy (`rovers/<slug>/protocol.md`
on the main branch); the copy on the rover's branch is for its agent to read. The markdown body is prose for the
agent: background, the known pitfalls the leader chose to pass on, possible routes, what not to try.

Version `M.m`: a change to the front-matter bumps M, a change to the body bumps m.
"""
from __future__ import annotations

import re
from pathlib import Path

from cape import yamlish
from cape.lab_infra.job_pool import amount   # budgets are the Job Pool's arithmetic
from cape.config import SLUG_RE
from cape.errors import CapeError

REQUIRED = ["slug", "version", "scope", "cluster", "env", "budget"]   # and budget.cost; use_mainline_slot optional
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def split(text: str, where: str = "protocol.md") -> tuple[dict, str]:
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise CapeError(f"{where}: must start with a `---` front-matter block")
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            try:
                meta = yamlish.loads("".join(lines[1:i]), where)
            except yamlish.YamlError as e:
                raise CapeError(str(e)) from None
            return meta, "".join(lines[i + 1:])
    raise CapeError(f"{where}: front-matter is not closed with `---`")


def read(path: Path) -> tuple[dict, str]:
    if not Path(path).exists():
        raise CapeError(f"{path} not found")
    return split(Path(path).read_text(), str(path))


def validate(meta: dict, slug: str) -> list[str]:
    """What makes the header unusable to the tools (empty: usable). Checks against the cluster (is the budget in its
    unit, is the environment validated there) are launch's.

    budget.cost is the one limit the tools enforce (at submit). use_mainline_slot (optional, default false): the Job
    Pool lets this rover's runs also take the slot it keeps for the mainline. scope: the paths catch checks the rover's
    changes against. cape reads no other field."""
    errs = [f"missing {k!r}" for k in REQUIRED if meta.get(k) in (None, "", [], {})]
    if meta.get("slug") not in (None, slug):
        errs.append(f"slug is {meta.get('slug')!r}, expected {slug!r}")
    if not SLUG_RE.match(slug or ""):
        errs.append(f"rover slug {slug!r}: lowercase letters, digits and '-', 2-41 characters")
    v = str(meta.get("version") or "")
    a, _, b = v.partition(".")
    if v and not (a.isdigit() and b.isdigit()):
        errs.append(f"version {v!r} must look like 1.0")
    sc = meta.get("scope")
    if sc is not None and not (isinstance(sc, dict) and isinstance(sc.get("allow"), list) and sc["allow"]
                               and isinstance(sc.get("deny", []), list)):
        errs.append("scope must be {allow: [paths/globs], deny: [...]}, allow non-empty")
    c = meta.get("cluster")
    if c is not None and not NAME_RE.match(str(c)):
        errs.append(f"cluster {c!r} is not a cluster name")
    bud = meta.get("budget")
    if bud is not None:
        cost = amount(bud.get("cost")) if isinstance(bud, dict) else None
        if not cost or cost[0] <= 0:
            errs.append("budget.cost must be a positive amount with its unit, e.g. budget: {cost: \"20000 SU\"}")
    u = meta.get("use_mainline_slot")
    if u is not None and not isinstance(u, bool):
        errs.append("use_mainline_slot must be true or false (leave it out for false)")
    return errs
