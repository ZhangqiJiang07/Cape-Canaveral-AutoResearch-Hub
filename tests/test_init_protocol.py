"""cape init and the protocol header."""
import contextlib
import io
import os
import re
import unittest
from pathlib import Path

from cape.lab_infra.records import init
from cape.members import protocol
from cape import yamlish
from cape.cli import main
from cape.config import Project
from cape.errors import CapeError
from cape.lab_infra.records import envledger, model
from tests.helpers import make_repo

ROOT = Path(__file__).resolve().parents[1]
os.environ["CAPE_CLUSTER_INSTANCES"] = str(ROOT / "tests" / "fixtures" / "cluster_instances")

def run_cli(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = main(list(argv))
    return code, out.getvalue()


class InitTest(unittest.TestCase):
    def test_project_yaml_without_clusters_is_refused(self):
        root = make_repo({"exps/project.yaml": "area: demo\nproject: proj\ncode_dir: ~/demo/proj\n"})
        with self.assertRaisesRegex(CapeError, "no `clusters:` block"):
            init.plan(root)


class NewProjectTest(unittest.TestCase):
    """A project with no exps/: cape init writes the files from cape/templates/ for the leader to fill in."""
    def setUp(self):
        self.root = make_repo({"README.md": "x\n"})

    def fill(self):
        y = self.root / "exps" / "project.yaml"
        t = y.read_text().replace('"FILL: the project\'s field or group, one word, such as vision"', "demo")
        t = re.sub(r'code_dir: "FILL:[^"]*"', "code_dir: ~/proj", t)
        y.write_text(re.sub(r'data_root: "FILL:[^"]*"', "data_root: /data/proj", t))
        e = self.root / "exps" / "ENV.md"
        t = re.sub(r"^conda: FILL:.*\n", "", e.read_text(), flags=re.M)
        for k, v in {"how": "the node's python", "versions": "python 3", "witness": "echo W", "expect": "^W",
                     "validated": "2026-12-19 (job 1)"}.items():
            t = re.sub(rf"^{k}: FILL:.*$", f"{k}: {v}", t, flags=re.M)
        e.write_text(t)

    def test_needs_a_known_cluster(self):
        with self.assertRaisesRegex(CapeError, "new project.*--cluster"):
            init.plan(self.root)
        with self.assertRaisesRegex(CapeError, "no cluster named"):
            init.plan(self.root, "nosuch")

    def test_writes_the_templates_with_what_is_known(self):
        p = init.plan(self.root, "local", env="gpu")
        exps = self.root / "exps"
        self.assertEqual(sorted(x.name for x in p.changes), ["ENV.md", "INDEX.md", "LESSONS.md", "project.yaml"])
        self.assertFalse(exps.exists())                                              # a dry run writes nothing
        cfg = yamlish.loads(p.changes[exps / "project.yaml"][1])
        self.assertEqual((cfg["project"], cfg["main_branch"], cfg["default_cluster"]), ("proj", "main", "local"))
        self.assertEqual(cfg["clusters"]["local"]["default_env"], "gpu")
        self.assertEqual(cfg["retention_keep"], [])
        self.assertIn("### env: gpu\nwhere: local\n", p.changes[exps / "ENV.md"][1])
        notes = " ".join(p.notes)
        for k in ("area", "clusters.local.code_dir", "clusters.local.data_root", "env gpu: fill in witness"):
            self.assertIn(k, notes)
        self.assertNotIn("{{", "".join(new for _, new in p.changes.values()))

    def test_unfilled_values_block_submit_and_registration(self):
        self.assertIsNone(init.apply(init.plan(self.root, "local")))
        self.assertFalse(any(e["root"] == str(self.root) for e in init.registered()))
        with self.assertRaisesRegex(CapeError, "fill in clusters.local.code_dir"):
            Project.load(self.root).binding()
        errs, warns = model.check(self.root)
        self.assertIn("exps/project.yaml: fill in area (it still says FILL:)", errs)
        self.assertTrue(any("fill in validated" in w for w in warns))
        self.assertTrue(envledger.usable_problems(self.root, "default", "local"))   # launch refuses it

    def test_filled_in_then_registered(self):
        init.apply(init.plan(self.root, "local"))
        self.fill()
        p = init.plan(self.root)
        self.assertTrue(p.complete)
        self.assertEqual(p.notes, [])
        self.assertEqual(list(p.changes), [self.root / "exps" / "INDEX.md"])           # its title now has the area
        self.assertIsNotNone(init.apply(p))
        self.assertTrue(any(e["root"] == str(self.root) and e["name"] == "demo/proj" for e in init.registered()))
        self.assertEqual(model.check(self.root), ([], []))
        self.assertEqual(Project.load(self.root).binding()["code_dir"], "~/proj")

    def test_taken_out_again(self):
        from unittest import mock
        from cape.members import rover
        init.apply(init.plan(self.root, "local"))
        self.fill()
        init.apply(init.plan(self.root))
        for bad in ({"status": "running"}, {"status": "pending"}):
            with mock.patch("cape.lab_infra.job_pool.jobs", return_value=[dict(bad, run_id="run1")]):
                code, out = run_cli("init", "--remove", "demo/proj")
            self.assertNotEqual(code, 0)
            self.assertIn("waiting or running: run1", out)
        with mock.patch.object(rover, "all_rovers", return_value=[{"project": "demo/proj", "slug": "r1", "status": "landed"}]):
            self.assertIn("active or landed: r1", run_cli("init", "--remove", "demo/proj")[1])
        self.assertTrue(any(e["name"] == "demo/proj" for e in init.registered()))
        self.assertEqual(run_cli("init", "--remove", "demo/proj")[0], 0)
        self.assertFalse(any(e["name"] == "demo/proj" for e in init.registered()))
        self.assertTrue((self.root / "exps" / "project.yaml").exists())
        self.assertIn("no project 'demo/proj' is registered", run_cli("init", "--remove", "demo/proj")[1])

    def test_an_existing_file_is_not_overwritten(self):
        (self.root / "exps").mkdir()
        (self.root / "exps" / "ENV.md").write_text("# mine\n")
        with self.assertRaisesRegex(CapeError, "already exists"):
            init.plan(self.root, "local")


class ProtocolTest(unittest.TestCase):
    def good(self, **over):
        meta = {"slug": "demo", "version": "1.0", "goal": "g", "metric": {"name": "AP", "direction": "max"},
                "success": "s", "baseline": {"commit": "abc123", "exp": "20261201-001-x", "value": 0.5},
                "scope": {"allow": ["src/loss.py"], "deny": ["data/"]}, "cluster": "alpha",
                "gpu": {"model": "gx100", "count": 1}, "env": "gpu-env",
                "budget": {"cost": "20000 SU", "max_experiments": 3, "wall_days": 5},
                "stop": {"no_improvement_rounds": 2}, "deliverables": "d"}
        meta.update(over)
        return meta

    def test_valid(self):
        self.assertEqual(protocol.validate(self.good(), "demo"), [])
        self.assertEqual(protocol.validate(self.good(use_mainline_slot=True), "demo"), [])
        minimal = {k: self.good()[k] for k in ("slug", "version", "scope", "cluster", "env")}
        self.assertEqual(protocol.validate(dict(minimal, budget={"cost": "1 SU"}), "demo"), [])   # the brain's fields are its own
        self.assertEqual(protocol.validate(self.good(metric="free text", stop=None, gpu="any", baseline=None), "demo"), [])
        self.assertEqual(protocol.amount("20000 SU"), (20000.0, "SU"))
        self.assertIsNone(protocol.amount(20000))

    def test_invalid(self):
        cases = {
            "slug": self.good(slug="other"),
            "budget.cost must be a positive amount with its unit": self.good(budget={**self.good()["budget"], "cost": 20000}),
            "budget.cost must be a positive": self.good(budget="20000 SU"),
            "scope": self.good(scope={"allow": []}),
            "missing 'scope'": self.good(scope=None),
            "missing 'env'": self.good(env=None),
            "use_mainline_slot must be true or false": self.good(use_mainline_slot="yes"),
        }
        for want, meta in cases.items():
            with self.subTest(want=want):
                self.assertIn(want, " ".join(protocol.validate(meta, "demo")))

    def test_split_errors(self):
        for text in ("no front matter", "---\nslug: x\n"):
            with self.assertRaises(CapeError):
                protocol.split(text)


class RoverTemplatesTest(unittest.TestCase):
    LOOPS = sorted(p for p in (ROOT / "research_loops").iterdir() if p.is_dir())

    def test_journal_has_the_assumptions_section_first(self):
        for loop in self.LOOPS:
            text = (loop / "templates" / "journal.md").read_text()
            self.assertLess(text.index("## Decisions made for the leader"), text.index("## Log"), loop.name)

    def test_report_sections(self):
        for loop in self.LOOPS:
            text = (loop / "templates" / "report.md").read_text()
            for s in ("## Answer", "## Why come back now", "## Decisions made for the leader"):
                self.assertIn(s, text, loop.name)

    def test_agent_brief_keeps_the_rules(self):
        for loop in self.LOOPS:
            text = (loop / "procedure.md").read_text()
            for s in ("cape-lab-infra", "## Decisions made for the leader", "cape land {{slug}}"):
                self.assertIn(s, text, loop.name)


if __name__ == "__main__":
    unittest.main()
