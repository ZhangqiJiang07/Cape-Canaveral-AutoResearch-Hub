"""The architecture test: nothing outside the cluster layer knows how a specific cluster works, and cape's layers depend
only downward.

Red lines:
  1. Outside cape/lab_infra/clusters/, the scanned files (cape/, skills/, research_loops/, monitor/, examples/, docs/) name no
     scheduler command, no ssh, no QOS and no GPU model.
     The skills that set up a cluster or a project on it (SETUP_SKILLS) may use the commands, but name no GPU model.
  2. Inside cape/lab_infra/clusters/ (interface, drivers, job runner), no GPU model is named.
  3. The repository has no cluster_instances/ of its own: a cluster's configuration is its user's, in ~/.cape/.
  4. cape/lab_infra/ never imports cape.members; cape/members/rover/ never imports cape.members.mainline
     (layering(): every `import cape...` / `from cape... import` line, lazy ones inside functions included).

Words match whole, with ASCII letters, digits and '_' as word characters, so a word next to Chinese text still does.

Not scanned: the two READMEs (they show users how to set up a real cluster), AGENTS.md (it states these rules), tests/
(this file names the words; driver tests must).
"""
from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SCAN = ["cape", "skills", "research_loops", "monitor", "examples", "docs"]
CLUSTER_LAYER = "cape/lab_infra/clusters"
SETUP_SKILLS = ("skills/register-clusters/", "skills/onboard-projects/")
# Scheduler commands and words that only make sense on a specific kind of cluster.
STATIC_WORDS = ["ssh", "sbatch", "srun", "salloc", "squeue", "sacct", "scancel", "sinfo", "slurm", "qos"]


GPU_MODELS = ["(?:gtx|rtx) ?[0-9]{3,4}", "a10g?", "a30", "a40", "a100", "a[2456]000", "6000ada", "pro6000", "h20", "h100",
              "h200", "l40s?", "p100", "v100", "t4", "mi[0-9]{3}x?"]


def _pattern(words) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9_])(" + "|".join(words) + r")(?![A-Za-z0-9_])", re.I)


def _files(root: Path):
    for entry in SCAN:
        p = root / entry
        for f in ([p] if p.is_file() else sorted(p.rglob("*")) if p.is_dir() else []):
            rel = f.relative_to(root).as_posix()
            if not f.is_file() or "__pycache__" in rel:
                continue
            try:
                yield rel, f.read_text()
            except UnicodeDecodeError:
                continue


def violations(root: Path) -> list[str]:
    outside, inside = _pattern(STATIC_WORDS + GPU_MODELS), _pattern(GPU_MODELS)
    out = []
    for rel, text in _files(root):
        pat = inside if rel == CLUSTER_LAYER or rel.startswith((CLUSTER_LAYER + "/", *SETUP_SKILLS)) else outside
        for n, line in enumerate(text.splitlines(), 1):
            for m in pat.finditer(line):
                out.append(f"{rel}:{n}: {m.group(1)!r}")
    if (root / "cluster_instances").exists():
        out.append("cluster_instances/: belongs in ~/.cape/, not in the repository")
    return out


# (the files under this directory, a module they must never import)
LAYERS = [("cape/lab_infra", "cape.members"), ("cape/members/rover", "cape.members.mainline")]
IMPORT_RE = re.compile(r"^\s*(?:from\s+(cape[\w.]*)\s+import\s+([\w\s,()]+)|import\s+(cape[\w.]*))", re.M)


def layering(root: Path) -> list[str]:
    out = []
    for below, banned in LAYERS:
        for f in sorted((root / below).rglob("*.py")):
            for m in IMPORT_RE.finditer(f.read_text()):
                mod = m.group(1) or m.group(3)
                names = [n.strip().split(" as ")[0] for n in (m.group(2) or "").strip("() \n").split(",") if n.strip()]
                targets = [mod] + [f"{mod}.{n}" for n in names]
                if any(x == banned or x.startswith(banned + ".") for x in targets):
                    line = f.read_text()[:m.start()].count("\n") + 1
                    out.append(f"{f.relative_to(root).as_posix()}:{line}: imports {banned}")
    return out


class ArchitectureTest(unittest.TestCase):
    def test_this_repo(self):
        self.assertEqual(violations(ROOT), [])

    def test_layers_depend_only_downward(self):
        self.assertEqual(layering(ROOT), [])

    def test_layering_catches_an_upward_import(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)
            for rel, text in (("cape/lab_infra/job_pool/x.py", "def f():\n    from cape.members import rover\n"),
                              ("cape/lab_infra/records/y.py", "from cape import members\n"),
                              ("cape/members/rover/z.py", "from cape.members.mainline import rovers\n"),
                              ("cape/members/rover/ok.py", "from cape.members import protocol\n"),
                              ("cape/members/mainline/ok.py", "from cape.members import rover\n")):
                (r / rel).parent.mkdir(parents=True, exist_ok=True)
                (r / rel).write_text(text)
            self.assertEqual(layering(r), ["cape/lab_infra/job_pool/x.py:2: imports cape.members",
                                           "cape/lab_infra/records/y.py:1: imports cape.members",
                                           "cape/members/rover/z.py:1: imports cape.members.mainline"])

    def test_catches_each_red_line(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)

            def w(rel, text):
                (r / rel).parent.mkdir(parents=True, exist_ok=True)
                (r / rel).write_text(text)

            w("cluster_instances/mine/cluster.yaml", "driver: x\n")
            w("cape/core.py", "# sshd\nrun('sbatch job.sh')\n")
            w("cape/other.py", "x = 1  # 先用ssh登录\n")
            w("skills/s/SKILL.md", "Ask for an H100.\n")
            w("skills/register-clusters/SKILL.md", "ssh in, run sinfo.\nAsk for an a100.\n")
            w("docs/guide.md", "Use QOS long.\n")
            w("cape/lab_infra/clusters/drivers/d.py", "cmd = ['sbatch']  # fine here\n")
            w("cape/lab_infra/clusters/drivers/e.py", "if model == 'rtx4090':\n")
            w("tests/test_x.py", "sbatch a100\n")
            w("README.md", "ssh, qos, a100: a README may name them\n")
            w("AGENTS.md", "no ssh, sbatch\n")
            got = violations(r)
        self.assertEqual(got, [
            "cape/core.py:2: 'sbatch'",
            "cape/lab_infra/clusters/drivers/e.py:1: 'rtx4090'",
            "cape/other.py:1: 'ssh'",
            "skills/register-clusters/SKILL.md:2: 'a100'",
            "skills/s/SKILL.md:1: 'H100'",          # in scan order: cape, skills, research_loops, monitor, docs
            "docs/guide.md:1: 'QOS'",
            "cluster_instances/: belongs in ~/.cape/, not in the repository",
        ])


if __name__ == "__main__":
    unittest.main()
