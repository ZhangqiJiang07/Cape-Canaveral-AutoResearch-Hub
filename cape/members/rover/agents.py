"""Agent adapters: how to start an agent's thread without a terminal, and how to resume it with a message.

One small table. Adding a kind of agent means adding a row here, or in ~/.cape/agents.json (same shape), which
overrides this table by name. Rovers run with full access (the user's decision, 2026-12-17): every adapter starts
and resumes its agent without sandbox or approval prompts, since nobody is there to approve. In each argument list, {prompt}, {thread}, {model} and {effort} are filled in;
an argument whose placeholder has no value is dropped together with the option before it (e.g. `-m {model}`).
`thread_id` says where the start command prints the new thread's id: a JSON line with a key ("jsonl:<key>")
or one JSON object ("json:<key>").

Isolation: each rover's agent gets its own home (`home_env` points at it), holding links to the login files named
in `home_links` and, under `skills_dir`, only the skills its research loop lists. So it sees neither the global
skills nor the global instructions of that agent, and its sessions are kept with the rover.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from cape import state
from cape.errors import CapeError

ADAPTERS = {
    "codex": {
        "start": ["codex", "exec", "--json", "--dangerously-bypass-approvals-and-sandbox", "-m", "{model}", "-c", "model_reasoning_effort={effort}", "{prompt}"],
        "resume": ["codex", "exec", "resume", "--json", "--dangerously-bypass-approvals-and-sandbox", "-m", "{model}", "-c", "model_reasoning_effort={effort}",
                   "{thread}", "{prompt}"],
        "thread_id": "jsonl:thread_id",
        "home_env": "CODEX_HOME",
        "home_links": ["auth.json"],
        "skills_dir": "skills",
    },
    "claude": {
        "start": ["claude", "-p", "--output-format", "json", "--dangerously-skip-permissions", "--model", "{model}", "--effort", "{effort}", "{prompt}"],
        "resume": ["claude", "-p", "--output-format", "json", "--dangerously-skip-permissions", "--resume", "{thread}", "--model", "{model}",
                   "--effort", "{effort}", "{prompt}"],
        "thread_id": "json:session_id",
        "home_env": "CLAUDE_CONFIG_DIR",          # not yet tried with a real Claude rover
        "home_links": [".credentials.json"],
        "skills_dir": "skills",
    },
}
BIN = Path(__file__).resolve().parents[3] / "bin"
PH = re.compile(r"\{(prompt|thread|model|effort)\}")


def adapter(name: str) -> dict:
    table = dict(ADAPTERS)
    table.update(state.read_json(state.home() / "agents.json", {}) or {})
    if name not in table:
        raise CapeError(f"unknown agent {name!r}: known are {', '.join(sorted(table))}")
    return table[name]


def command(name: str, which: str, **values) -> list[str]:
    """The argument list of an adapter's `start` or `resume`, with the values filled in."""
    args, out = adapter(name)[which], []
    for i, a in enumerate(args):
        if any(values.get(k) in (None, "") for k in PH.findall(a)):
            prev = args[i - 1] if i else ""
            if prev.startswith("-") and not PH.search(prev) and out and out[-1] == prev:
                out.pop()                              # drop the option that would have taken this value
            continue
        out.append(PH.sub(lambda m: str(values[m.group(1)]), a))
    return out


def thread_id(name: str, output: str) -> str | None:
    """The thread id from the output of an adapter's `start` command."""
    how = adapter(name).get("thread_id", "")
    kind, _, key = how.partition(":")
    if kind == "jsonl":
        for line in output.splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get(key):
                return str(d[key])
    elif kind == "json":
        try:
            d = json.loads(output)
            return str(d[key]) if d.get(key) else None
        except (ValueError, AttributeError):
            return None
    return None


def real_home(name: str) -> Path:
    """The agent's usual home, where its login files are (e.g. ~/.codex)."""
    env = adapter(name).get("home_env")
    default = {"CODEX_HOME": "~/.codex", "CLAUDE_CONFIG_DIR": "~/.claude"}.get(env or "", "")
    return Path(os.path.expanduser(os.environ.get(env or "", "") or default)) if env else Path()


def make_home(name: str, home: Path, skills: dict) -> None:
    """A rover's own agent home: links to the login files, and copies of its research loop's skills."""
    ad = adapter(name)
    home.mkdir(parents=True, exist_ok=True)
    for f in ad.get("home_links") or []:
        src, dst = real_home(name) / f, home / f
        if src.exists() and not dst.exists():
            dst.symlink_to(src)
    if ad.get("skills_dir"):
        sd = home / ad["skills_dir"]
        if sd.exists():
            shutil.rmtree(sd)
        sd.mkdir(parents=True)
        for s, d in skills.items():
            shutil.copytree(d, sd / s)


def environment(rec: dict) -> dict:
    """The environment a rover's agent runs in: its own home, and this repository's bin/ (cape) first on PATH."""
    env = dict(os.environ)
    ad = adapter(rec["agent"]["agent"])
    if ad.get("home_env") and rec.get("agent_home"):
        env[ad["home_env"]] = rec["agent_home"]
    env["PATH"] = os.pathsep.join([str(BIN), env.get("PATH", "")])
    env["CAPE_ROVER"] = rec["slug"]          # cape refuses the mainline's commands to this agent (cape/cli.py)
    return env
