"""Phase 2 step 2: research loops, their skills, and the toy project the acceptance runs use."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from cape import members, yamlish
from cape.lab_infra import job_pool
from cape.members import protocol
from cape.members.rover import research_loop
from cape.errors import CapeError
from cape.lab_infra.records import model
from tests.helpers import git
from tests.toy import make_toy

HERE = Path(__file__).resolve().parent
os.environ["CAPE_CLUSTER_INSTANCES"] = str(HERE / "fixtures" / "cluster_instances")
os.environ["TOY_MACHINE_FAST"] = "1"           # the toy machine skips its 90 s wait (tests/fixtures/toy/train.py)


class ResearchLoopTest(unittest.TestCase):
    def test_every_loop_loads(self):
        self.assertIn("improve_method", research_loop.names())
        for name in research_loop.names():
            loop = research_loop.load(name)
            self.assertTrue(loop["procedure"].exists())
            for s, d in loop["skills"].items():                 # cape's facts, or the loop's own
                self.assertEqual(d, (research_loop.SKILLS / s) if s.startswith("cape-") else (loop["dir"] / "skills" / s), s)

    def test_improve_method(self):
        """Only the lab's operating guide; budget.cost is its one hard limit; no per-step skills."""
        loop = research_loop.load("improve_method")
        self.assertEqual(set(loop["skills"]), {"cape-lab-infra"})
        text = loop["procedure"].read_text()
        self.assertIn("`cape-lab-infra`", text)
        for word in ("max_experiments", "wall_days", "no_improvement_rounds", "skill `exp-", "skill `rover-"):
            self.assertNotIn(word, text)
        self.assertFalse((loop["dir"] / "skills").exists())

    def test_meet_spec(self):
        """Only the lab's operating guide; the protocol example in its README is a header the tools can read."""
        loop = research_loop.load("meet_spec")
        self.assertEqual(set(loop["skills"]), {"cape-lab-infra"})
        text = (loop["dir"] / "README.md").read_text()
        block = text.split("needs in the header:\n\n")[1].split("\n\n")[0]
        meta = yamlish.loads("\n".join(ln[4:] for ln in block.splitlines()), "README.md")
        self.assertEqual([set(c) for c in meta["done_when"]], [{"what", "check"}] * 2)
        self.assertIn("goal", meta)                                  # the monitor and the report's {{goal}} read it

    def test_shared_rules_are_the_same_in_every_loop(self):
        """Each loop carries its own copy of the hard limits and of the rules for environments: no copy may drift."""
        def part(name, start, end):
            t = research_loop.load(name)["procedure"].read_text()
            return t[t.index(start):t.index(end)]
        for start, end in (("## 5. Hard limits", "## 6. "), ("- Your cluster is `cluster`", "- You may read everything")):
            self.assertEqual(len({part(n, start, end) for n in research_loop.names()}), 1, start)

    def all_skill_dirs(self):
        """skills/<name>/ (cape's facts and the mainline's), and every loop's own research_loops/<loop>/skills/<name>/."""
        own = [d for loop in research_loop.names() if (research_loop.LOOPS / loop / "skills").is_dir()
               for d in (research_loop.LOOPS / loop / "skills").iterdir()]
        return sorted(research_loop.SKILLS.iterdir()) + sorted(own)

    def test_each_template_lives_with_its_skill(self):
        for skill_dir in self.all_skill_dirs():
            self.assertEqual(sorted(p.name for p in skill_dir.iterdir() if p.name not in ("templates", "scripts")),
                             ["SKILL.md"], f"{skill_dir}: only SKILL.md at the top, templates in templates/, scripts in scripts/")
            text = (skill_dir / "SKILL.md").read_text()
            for t in (*skill_dir.glob("templates/*"), *skill_dir.glob("scripts/*")):
                self.assertIn(f"{t.parent.name}/{t.name}", text, f"{skill_dir.name} does not say how to use {t.name}")

    def test_every_skill_is_well_formed(self):
        for d in self.all_skill_dirs():
            self.assertEqual(research_loop.skill_problems(d), [])
        own = [d.name for d in self.all_skill_dirs() if d.parent != research_loop.SKILLS]
        self.assertFalse([n for n in own if n.startswith("cape-")])          # cape- names cape's facts only

    def test_cape_skills_are_stubs_over_the_cli(self):
        """skills/cape-*: a map of cape's commands for their reader, pointing to `-h` for the details."""
        from cape import cli
        infra = (research_loop.SKILLS / "cape-lab-infra" / "SKILL.md").read_text()
        for group, cmds in cli.GROUPS:
            if group.startswith("experiments"):
                for name, _ in cmds:
                    self.assertIn(f"`cape {name}", infra, name)          # every command every member uses
        self.assertIn("-h", infra)

    def test_every_loop_says_how_its_rover_lands(self):
        """Nothing wakes a rover that ends a turn with no job running: each loop's procedure must say how it ends."""
        for name in research_loop.names():
            self.assertIn("cape land", research_loop.load(name)["procedure"].read_text(), name)

    def test_the_job_interface_is_written_once(self):
        """The job's variables and placeholders are listed by `cape submit -h` only: no skill copies the table."""
        for d in self.all_skill_dirs():
            text = (d / "SKILL.md").read_text()
            self.assertFalse("PYTHONDONTWRITEBYTECODE" in text or "{code_dir}" in text, d)

    def test_protocol_template_has_every_field_launch_needs(self):
        text = (research_loop.SKILLS / "command-rovers" / "templates" / "protocol.md").read_text()
        meta, _ = protocol.split(text.replace("{{slug}}", "demo"))
        self.assertLessEqual(set(protocol.REQUIRED) | {"use_mainline_slot"}, set(meta))   # the brain's fields may add to these

    def test_no_loop_knows_about_extensions(self):
        """Extending a landed rover is mission management (cape, the protocol, command-rovers), not a research loop's."""
        for name in research_loop.names():
            for p in (research_loop.LOOPS / name).rglob("*.md"):
                text = p.read_text()
                for word in ("cape extend", "extended mission", "Extended mission"):
                    self.assertNotIn(word, text, f"{p}: {word}")

    def test_every_loop_lists_its_protocol_fields(self):
        """The mainline fills a protocol's header from cape's fields plus the ones the chosen loop's README lists."""
        for name in research_loop.names():
            text = (research_loop.LOOPS / name / "README.md").read_text()
            for s in ("## Protocol fields", "## How to read a returned rover"):     # command-rovers sends its reader here
                self.assertIn(s, text, name)

    def test_every_skill_named_exists(self):
        """What cape prints and what the skills in skills/ say name only skills that are there."""
        import re
        there = {d.name for d in research_loop.SKILLS.iterdir()}
        root = research_loop.SKILLS.parent
        for f in list((root / "cape").rglob("*.py")) + list(research_loop.SKILLS.rglob("*.md")):
            for name in re.findall(r"skills? `?([a-z0-9]+-[a-z0-9-]+)", f.read_text()):
                self.assertIn(name, there, f"{f}: skill {name}")

    def test_unknown_loop_or_skill(self):
        with self.assertRaisesRegex(CapeError, "no research loop"):
            research_loop.load("nope")
        tmp = Path(tempfile.mkdtemp())
        x = tmp / "x"
        x.mkdir()
        (x / "procedure.md").write_text("# x\n")
        (x / "README.md").write_text("# x\n")
        (x / "templates").mkdir()
        (x / "templates" / "journal.md").write_text("# j\n\n## Decisions\n")
        (x / "templates" / "report.md").write_text("# r\n\n## Answer\n")
        (x / "requirements.yaml").write_text("skills: [conduct-experiments]\n")    # a mainline skill: never a rover's
        old = research_loop.LOOPS
        research_loop.LOOPS = tmp
        try:
            with self.assertRaisesRegex(CapeError, "a rover learns only skills/cape-"):
                research_loop.load("x")
            (x / "requirements.yaml").write_text("skills: [cape-nope]\n")
            with self.assertRaisesRegex(CapeError, "'cape-nope' is not in skills/"):
                research_loop.load("x")
            (x / "skills" / "mine").mkdir(parents=True)
            (x / "skills" / "mine" / "SKILL.md").write_text("---\nname: mine\ndescription: d\n---\n")
            (x / "requirements.yaml").write_text("skills: [mine, cape-lab-infra]\n")
            self.assertEqual(set(research_loop.load("x")["skills"]), {"mine", "cape-lab-infra"})
            (x / "skills" / "cape-mine").mkdir()
            with self.assertRaisesRegex(CapeError, "must not start with 'cape-'"):
                research_loop.load("x")
            import shutil
            shutil.rmtree(x / "skills")
            (x / "requirements.yaml").write_text("skills: []\n")
            self.assertEqual(research_loop.load("x")["skills"], {})
            self.assertEqual([t.name for t in research_loop.load("x")["templates"]], ["journal.md", "report.md"])
            (x / "templates" / "journal.md").write_text("no headings needed: cape reads no content\n")
            research_loop.load("x")
            for t in (x / "templates").iterdir():
                t.unlink()
            with self.assertRaisesRegex(CapeError, "templates/ is missing or empty"):
                research_loop.load("x")
        finally:
            research_loop.LOOPS = old


class ToyTest(unittest.TestCase):
    """The toy project has what the acceptance run needs: a baseline, a direction that helps, and a trap on it."""

    def setUp(self):
        os.environ["CAPE_HOME"] = tempfile.mkdtemp(prefix="cape-test-home-")
        self.root = make_toy(tempfile.mkdtemp(prefix="cape-toy-"))
        self.exp, _ = model.create(self.root, "baseline", "where do we start?")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "exp")
        git(self.root, "push", "-q")

    def submit(self, trial, args):
        row = members.submit(self.root, self.exp, trial, f"python3 train.py {args}")
        end = time.time() + 30
        while time.time() < end:
            members.tick(wake=False)
            j = job_pool.jobs("WHERE run_id=?", (row["run_id"],))[0]
            if j["status"] in ("done", "failed", "lost"):
                return j
            time.sleep(0.1)
        self.fail("job did not end")

    def val_loss(self, j):
        return json.loads(Path(j["run_dir"], "training", "metrics.json").read_text())["val_loss"]

    def test_protocol_is_usable(self):
        meta, _ = protocol.read(self.root / "rovers" / "fit" / "protocol.md")
        self.assertEqual(protocol.validate(meta, "fit"), [])

    def test_baseline_trap_and_fix(self):
        lost = self.submit("linear", "")                         # the toy machine loses the first long run, once
        self.assertEqual((lost["status"], lost["detail"]), ("failed", "exit 75"))
        self.assertIn("lost contact with the node", Path(lost["run_dir"], "log.txt").read_text())
        base = self.submit("linear", "")
        self.assertEqual(base["status"], "done")
        self.assertAlmostEqual(self.val_loss(base), 3.45, places=1)
        self.assertEqual(self.submit("smoke-poly2", "--features poly2 --steps 2")["status"], "done")
        trap = self.submit("poly2", "--features poly2")          # the trap shows only when it runs: lr 0.3 diverges
        self.assertEqual((trap["status"], trap["detail"]), ("failed", "exit 1"))
        self.assertIn("diverged at step", Path(trap["run_dir"], "log.txt").read_text())
        fixed = self.submit("poly2-lr0.1", "--features poly2 --lr 0.1")
        self.assertEqual(fixed["status"], "done")
        self.assertLess(self.val_loss(fixed), 0.05)


if __name__ == "__main__":
    unittest.main()
