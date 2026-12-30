"""Research loops: research_loops/<name>/.

A research loop is text for the rover's agent: README.md (the idea, and how to read a rover's files when catching or
salvaging it), procedure.md (the loop itself; launch turns it into the rover's PROCEDURE.md), requirements.yaml (what
the loop needs to run; for now `skills: [...]`), templates/ (its working files; launch copies every one of them into
rovers/<slug>/) and, optionally, skills/ (skills only this loop uses: its own process).

A rover learns only two kinds of skill: cape's facts, the `cape-*` skills in skills/ (the rest of skills/ is the
mainline's), and its loop's own skills in research_loops/<name>/skills/, which never start with `cape-`. cape knows this structure and nothing of the files' content: what the files mean is the loop's own
business, written in its README for the mainline agent that catches the rover.
"""
from __future__ import annotations

import re
from pathlib import Path

from cape import yamlish
from cape.errors import CapeError

REPO = Path(__file__).resolve().parents[3]
LOOPS = REPO / "research_loops"
SKILLS = REPO / "skills"
CAPE_SKILL = "cape-"                             # skills/cape-*: cape's facts, the only skills/ a rover may learn
FILES = ("README.md", "procedure.md", "requirements.yaml")
FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def names() -> list[str]:
    return sorted(d.name for d in LOOPS.iterdir() if d.is_dir()) if LOOPS.exists() else []


def skill_problems(d: Path) -> list[str]:
    f = d / "SKILL.md"
    if not f.exists():
        return [f"{d}: no SKILL.md"]
    m = FRONT.match(f.read_text())
    if not m:
        return [f"{f}: no front matter (---\\nname: ...\\ndescription: ...\\n---)"]
    meta = dict(re.findall(r"^(\w+):\s*(.*?)\s*$", m.group(1), re.M))
    probs = []
    if meta.get("name") != d.name:
        probs.append(f"{f}: name is {meta.get('name')!r}, expected {d.name!r}")
    if not meta.get("description"):
        probs.append(f"{f}: no description")
    return probs


def load(name: str) -> dict:
    """{name, dir, procedure: Path, templates: [Path], skills: {skill name: dir}}; raises if anything is missing."""
    d = LOOPS / name
    if not d.is_dir():
        raise CapeError(f"no research loop {name!r} (have: {', '.join(names()) or 'none'})")
    probs = [f"{d}/{f} is missing" for f in FILES if not (d / f).exists()]
    if probs:
        raise CapeError("; ".join(probs))
    templates = sorted(p for p in (d / "templates").glob("*") if p.is_file()) if (d / "templates").is_dir() else []
    if not templates:
        raise CapeError(f"{d}/templates/ is missing or empty: a research loop needs at least one working file")
    if any(t.name == "PROCEDURE.md" for t in templates):
        raise CapeError(f"{d}/templates/PROCEDURE.md: that name is taken by the rover's copy of procedure.md")
    listed = yamlish.load(d / "requirements.yaml").get("skills") or []
    skills = {}
    own = d / "skills"
    probs += [f"{own / s.name}: a loop's own skill must not start with {CAPE_SKILL!r} (that names cape's facts)"
              for s in (sorted(own.iterdir()) if own.is_dir() else []) if s.name.startswith(CAPE_SKILL)]
    for s in listed:
        s = str(s)
        where = (SKILLS / s) if s.startswith(CAPE_SKILL) else (own / s)
        if not where.is_dir():
            probs.append(f"{d}/requirements.yaml: skill {s!r} is not in "
                         + (f"skills/" if s.startswith(CAPE_SKILL) else f"{own}/ (a rover learns only skills/{CAPE_SKILL}* "
                            "and its loop's own skills; the other skills in skills/ are the mainline's)"))
        else:
            probs += skill_problems(where)
            skills[s] = where
    if probs:
        raise CapeError("; ".join(probs))
    return {"name": name, "dir": d, "procedure": d / "procedure.md", "templates": templates, "skills": skills}
