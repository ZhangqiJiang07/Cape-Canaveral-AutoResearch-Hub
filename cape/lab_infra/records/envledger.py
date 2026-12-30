"""The project's environment ledger, exps/ENV.md: the one place an environment is defined.

After ARIS shared-references/compute-env-contract.md: reuse the environment the project already uses, prove it with
one tiny real task (the "witness"), and keep what is known about it in one place. `exps/project.yaml` only names an
environment (`default_env`; `cape submit --env` picks another for one run), a protocol names the one its rover uses (`env`), and when a run is submitted the
activation fields below are what the job runner cape-run starts.

    ### env: <name>
    where: <cluster name> | local
    conda: <path>                  activation: any of conda / venv / modules / container; none of them means
                                   the job runs with what the node has (e.g. its system python)
    venv: <path>
    modules: [a, b]                (or a comma-separated list)
    container: <image path>
    how: <prose for people>
    versions: python 3.x, torch 2.x+cuXXX, ...
    witness: <one shell line>
    expect: <regular expression the witness output must match>
    validated: <date> (<job id or how>)
    gotcha: <a pitfall met in this environment and its fix>      (any number of these)

"""
from __future__ import annotations

import re
from pathlib import Path

LEDGER = "exps/ENV.md"
REQUIRED = ("where", "versions", "witness", "expect", "validated")
ACTIVATION = ("conda", "venv", "modules", "container")
WHERE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
HEAD_RE = re.compile(r"^###\s+env:\s*(\S+)\s*$")
LINE_RE = re.compile(r"^(\w+):\s*(.*?)\s*$")


def load(checkout: Path) -> list[dict]:
    """Every `### env:` block; values are the raw strings (an `expect` regex is not YAML). Fenced examples are skipped."""
    p = Path(checkout) / LEDGER
    return parse(p.read_text()) if p.exists() else []


def parse(text: str) -> list[dict]:
    envs, cur, fence = [], None, False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        m = HEAD_RE.match(line)
        if m:
            cur = {"name": m.group(1), "gotcha": []}
            envs.append(cur)
            continue
        m = LINE_RE.match(line)
        if cur is not None and m:
            k, v = m.group(1), m.group(2)
            if k == "gotcha":
                cur["gotcha"].append(v)
            else:
                cur[k] = v
        elif line.startswith("#"):
            cur = None
    return envs


def find(envs: list[dict], name: str) -> dict | None:
    return next((e for e in envs if e["name"] == name), None)


def module_list(value: str) -> list[str]:
    v = (value or "").strip()
    if v.startswith("[") and v.endswith("]"):
        v = v[1:-1]
    return [x.strip().strip("\"'") for x in v.split(",") if x.strip().strip("\"'")]


def activation(env: dict) -> dict:
    """What the job runner cape-run needs to start this environment (only the fields that are set)."""
    out = {}
    for k in ACTIVATION:
        v = (env.get(k) or "").strip()
        if v:
            out[k] = module_list(v) if k == "modules" else v
    return out


def problems(env: dict) -> list[str]:
    where = f"{LEDGER} env {env.get('name')}"
    todo = [k for k, v in env.items() if isinstance(v, str) and v.strip().startswith("FILL:")]
    probs = [f"{where}: fill in {k} (it still says FILL:)" for k in todo]
    probs += [f"{where}: missing {k}" for k in REQUIRED if not (env.get(k) or "").strip()]
    w = (env.get("where") or "").strip()
    if w and not WHERE_RE.match(w):
        probs.append(f"{where}: where must be a cluster name or local, got {w!r}")
    try:
        re.compile(env.get("expect") or "")
    except re.error as e:
        probs.append(f"{where}: expect is not a regular expression ({e})")
    if "<" in (env.get("validated") or "") or not re.search(r"\d{4}-\d{2}-\d{2}", env.get("validated") or ""):
        probs.append(f"{where}: validated must give the date of a witness run (YYYY-MM-DD)")
    return probs


def usable_problems(checkout: Path | None, name: str, cluster: str, envs: list | None = None) -> list[str]:
    """Why environment `name` cannot be used on `cluster` (empty: it can): from the ledger in `checkout`, or from
    `envs` already parsed (launch reads main's committed copy)."""
    envs = load(checkout) if envs is None else envs
    if not envs:
        return [f"{LEDGER} is missing: record the environment and validate it with one witness run first"]
    env = find(envs, name)
    if env is None:
        return [f"{LEDGER} has no environment {name!r} (has: {', '.join(e['name'] for e in envs)})"]
    probs = problems(env)
    if env.get("where") != cluster:
        probs.append(f"{LEDGER} env {name}: where is {env.get('where')!r}, not {cluster!r}")
    return probs
