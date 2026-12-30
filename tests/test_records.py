"""The experiment-record tool."""
import contextlib
import datetime as dt
import io
import unittest
from pathlib import Path

from cape import yamlish
from cape.errors import CapeError
from cape.lab_infra.records import commands, envledger, model
from tests.helpers import git, make_repo
from tests.test_yamlish import REAL

PROJECT = "area: demo\nproject: proj\nstages: [pretrain, post]\nid_prefix: {pretrain: pre, post: post}\n"
D = dt.date(2026, 12, 17)

ENV_MD = """# 台账

```
### env: <名字>
where: <集群名>
```

### env: gpu-a
where: alpha
conda: /envs/a
modules: [Miniforge3/24.11.3-1, cuda/12.8]
how: for people
versions: python 3.12
witness: python -c "print('W')"
expect: ^W$
validated: 2026-12-13 (job 1)
gotcha: one
gotcha: two

### env: old-style
where: cluster
how: conda /envs/x + module m (exps/project.yaml)
versions: python 3.12
witness: echo W
expect: ^W
validated: 2026-12-13
"""


def run(*argv, cwd):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = commands.main(["-C", str(cwd), *argv])
    return code, out.getvalue()


class NewAndSetTest(unittest.TestCase):
    def setUp(self):
        self.root = make_repo({"exps/project.yaml": PROJECT})

    def test_new_numbers_ids_per_day_and_prefix(self):
        a, d = model.create(self.root, "first", "Q1?", D, "pretrain")
        b, _ = model.create(self.root, "second", "Q2?", D, "pretrain")
        c, _ = model.create(self.root, "third", "Q3?", D, "post")
        self.assertEqual((a, b, c), ("pre-20261217-001-first", "pre-20261217-002-second", "post-20261217-001-third"))
        self.assertEqual(d, self.root / "exps" / "pretrain" / "2026_12" / a)
        e = model.load_yaml(d / "experiment.yaml")
        self.assertEqual((e["status"], e["question"], e["trials"]), ("planning", "Q1?", []))
        self.assertNotIn("rover", e)
        self.assertEqual(sorted(p.name for p in d.iterdir()), ["experiment.yaml"])   # plan.md is the skill's to write
        self.assertFalse((self.root / "exps" / "LESSONS.md").exists())
        self.assertIn(a, (self.root / "exps" / "INDEX.md").read_text())

    def test_new_checks_slug_and_stage(self):
        for slug, stage in (("Bad", "pretrain"), ("ok-slug", None), ("ok-slug", "nope")):
            with self.assertRaises(CapeError):
                model.create(self.root, slug, "Q", D, stage)

    def test_new_inside_a_rover_worktree(self):
        wt = self.root.parent / "proj.rovers" / "focal"
        git(self.root, "worktree", "add", "-q", "-b", "rover/focal", str(wt))
        exp_id, d = model.create(wt, "loss", "Q?", D, "post")
        self.assertEqual(exp_id, "post-20261217-001-focal-loss")      # the rover's slug is in the id
        self.assertEqual(d.parents[2], wt / "exps")                   # records go to the rover's own worktree
        self.assertEqual(model.load_yaml(d / "experiment.yaml")["rover"], "focal")
        self.assertEqual(model.new_exp_id([], D, "focal-x", rover="focal"), "20261217-001-focal-x")   # not doubled
        model.create(self.root, "main-one", "Q?", D, "post")          # the mainline's own record
        _, out = run("list", cwd=wt)
        self.assertIn("focal-loss", out)
        self.assertNotIn("main-one", out)                             # main's record isn't there, and ...
        _, out = run("list", "--all", cwd=wt)
        self.assertNotIn("main-one", out)                             # ... was created after the branch
        _, out = run("list", cwd=self.root)
        self.assertIn("main-one", out)

    def test_set(self):
        exp_id, d = model.create(self.root, "xx", "Q?", D, "post")
        model.update(self.root, exp_id, ["status=approved", "trials=a-s1, b-s1", "code_change=false",
                                         "cluster=alpha", "env=gpu-a", "summary=one line"])
        e = model.load_yaml(d / "experiment.yaml")
        self.assertEqual((e["trials"], e["code_change"], e["cluster"], e["env"]), (["a-s1", "b-s1"], False, "alpha", "gpu-a"))
        self.assertNotIn("approved_at", e)                  # approved is the brain's word: cape stamps nothing
        model.update(self.root, exp_id, ["status=my_own-phase"])   # any lowercase word
        model.update(self.root, exp_id, ["status=concluded"])
        self.assertEqual(model.load_yaml(d / "experiment.yaml")["concluded_at"], dt.date.today().isoformat())
        bad = [["status=Done"], ["status=two words"], ["status="], ["code_change=maybe"], ["exp_id=y"], ["archived_at=2026-01-01"],
               ["rover=Bad"], ["cluster=Has Space"], ["env=a b"], ["protocol_version=v1"], ["endorsement=boss"],
               ["status=abandoned"], ["no-equals"]]
        for assignments in bad:
            with self.subTest(assignments=assignments), self.assertRaises(CapeError):
                model.update(self.root, exp_id, assignments)
        model.update(self.root, exp_id, ["status=abandoned", "abandoned_reason=why"])

    def test_set_refuses_unknown_fields_and_stages(self):
        exp_id, d = model.create(self.root, "xx", "Q?", D, "post")
        before = (d / "experiment.yaml").read_text()
        with self.assertRaisesRegex(CapeError, "did you mean status"):
            model.update(self.root, exp_id, ["statuz=concluded"])
        with self.assertRaisesRegex(CapeError, "one of pretrain, post.*status=concluded"):
            model.update(self.root, exp_id, ["stage=concluded", "summary=s"])
        self.assertEqual((d / "experiment.yaml").read_text(), before)          # nothing is written, summary neither
        model.update(self.root, exp_id, ["stage=pretrain"])
        plain = make_repo({"exps/project.yaml": "area: a\nproject: p\nclusters:\n  local: {}\n"})
        exp_id, _ = model.create(plain, "xx", "Q?", D)
        with self.assertRaisesRegex(CapeError, "no stages.*status=concluded"):
            model.update(plain, exp_id, ["stage=concluded"])

    def test_field_order_and_round_trip(self):
        exp_id, d = model.create(self.root, "xx", "Q: with colon, and comma?", D, "post")
        model.update(self.root, exp_id, ["env=gpu-a", "rover=rv", "cluster=alpha"])
        lines = [l.split(":")[0] for l in (d / "experiment.yaml").read_text().splitlines()]
        self.assertEqual(lines[:9], ["exp_id", "date", "stage", "question", "status", "code_change", "trials",
                                     "cluster", "env"])
        self.assertEqual(model.load_yaml(d / "experiment.yaml")["question"], "Q: with colon, and comma?")


class CheckArchiveTest(unittest.TestCase):
    def setUp(self):
        self.root = make_repo({"exps/project.yaml": PROJECT})
        self.exp_id, self.d = model.create(self.root, "xx", "Q?", D, "post")

    def conclude(self, exp_id=None, d=None):
        exp_id, d = exp_id or self.exp_id, d or self.d
        model.update(self.root, exp_id, ["status=concluded", "trials=a", "code_change=false", "summary=done"])
        (d / "plan.md").write_text("p")
        (d / "conclusion.md").write_text("c")
        model.write_index(self.root)

    def test_clean_records_pass_and_stale_index_fails(self):
        self.assertEqual(model.check(self.root)[0], [])
        (self.root / "exps" / "INDEX.md").write_text("old\n")
        self.assertIn("stale", " ".join(model.check(self.root)[0]))
        code, out = run("check", cwd=self.root)
        self.assertEqual(code, 1)

    def test_check_errors(self):
        model.update(self.root, self.exp_id, ["status=concluded"])
        errs, _ = model.check(self.root)
        text = " ".join(errs)
        for want in ("conclusion.md missing", "summary"):
            self.assertIn(want, text)
        self.assertNotIn("trials", text)                    # trials and code_change are the brain's process

    def test_a_conclusion_with_an_open_status_is_a_warning(self):
        (self.d / "conclusion.md").write_text("c")
        model.write_index(self.root)
        errs, warns = model.check(self.root)
        self.assertEqual(errs, [])
        self.assertIn("its status is planning", " ".join(warns))
        self.conclude()
        self.assertNotIn("its status is", " ".join(model.check(self.root)[1]))

    def test_rover_records(self):
        model.update(self.root, self.exp_id, ["rover=focal", "endorsement=agent", "summary=s"])
        self.assertIn("rover `focal`", (self.root / "exps" / "INDEX.md").read_text())
        self.assertIn("[agent's conclusion, not endorsed]", (self.root / "exps" / "INDEX.md").read_text())
        self.assertEqual(model.check(self.root)[0], [])
        e = model.load_yaml(self.d / "experiment.yaml")
        del e["rover"]
        model.write_experiment(self.d / "experiment.yaml", e)
        model.write_index(self.root)
        self.assertIn("only used for rover experiments", " ".join(model.check(self.root)[0]))

    def test_env_warnings(self):
        (self.root / "exps" / "ENV.md").write_text(ENV_MD)
        model.update(self.root, self.exp_id, ["env=missing-env"])
        errs, warns = model.check(self.root)
        self.assertEqual(errs, [])
        text = " ".join(warns)
        self.assertIn("env missing-env is not in exps/ENV.md", text)
        self.assertNotIn("gpu-a", text)

    def test_archive_and_unarchive_with_commit(self):
        other, od = model.create(self.root, "yy", "Q2?", D, "post")
        with self.assertRaisesRegex(CapeError, "only concluded/abandoned"):
            model.archive(self.root, self.exp_id, "r")
        self.conclude()
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "records")
        with self.assertRaises(CapeError):
            model.archive(self.root, self.exp_id, "r", superseded_by=self.exp_id)
        with self.assertRaises(CapeError):
            model.archive(self.root, self.exp_id, "  ")
        sha = model.archive(self.root, self.exp_id, "flawed  split", superseded_by=other, commit=True)
        self.assertTrue(sha)
        e = model.load_yaml(self.d / "experiment.yaml")
        self.assertEqual((e["archived_reason"], e["superseded_by"]), ("flawed split", other))
        self.assertIn("## Archived", (self.root / "exps" / "INDEX.md").read_text())
        self.assertEqual(git(self.root, "status", "--porcelain"), "")
        self.assertIn(f"exps: archive {self.exp_id}", git(self.root, "log", "-1", "--format=%B"))
        with self.assertRaisesRegex(CapeError, "already archived"):
            model.archive(self.root, self.exp_id, "again")
        (self.d / "experiment.yaml").write_text((self.d / "experiment.yaml").read_text() + "note: dirty\n")
        with self.assertRaisesRegex(CapeError, "uncommitted changes"):
            model.unarchive(self.root, self.exp_id, commit=True)
        git(self.root, "checkout", "--", ".")
        model.unarchive(self.root, self.exp_id, commit=True)
        self.assertNotIn("archived_at", model.load_yaml(self.d / "experiment.yaml"))
        self.assertEqual(model.check(self.root)[0], [])

    def test_only_terminal_statuses_are_checked(self):
        for st in ("planning", "approved", "running", "probing"):        # the brain's words: no file is required
            model.update(self.root, self.exp_id, [f"status={st}"])
            self.assertEqual(model.check(self.root)[0], [], st)
        self.assertIn("probing 1", (self.root / "exps" / "INDEX.md").read_text())
        e = model.load_yaml(self.d / "experiment.yaml")
        e["status"] = "Not A Word"
        model.write_experiment(self.d / "experiment.yaml", e)
        self.assertIn("bad status", " ".join(model.check(self.root)[0]))


class RulesTest(unittest.TestCase):
    def test_collect_is_the_union(self):
        self.assertEqual(model.collect_rules({}, {}), model.DEFAULT_COLLECT)
        self.assertEqual(model.collect_rules({"collect": ["a", "b"]}, {"collect": ["b", "c"]}), ["a", "b", "c"])

    def test_retention_keep_is_replaced_by_the_experiment(self):
        self.assertEqual(model.retention_rules({"retention_keep": ["a/"]}, {}), ["a/"])
        self.assertEqual(model.retention_rules({"retention_keep": ["a/"]}, {"retention_keep": ["b/"]}), ["b/"])
        self.assertEqual(model.retention_rules({"retention_keep": []}, {}), [])          # declared: only records
        with self.assertRaises(CapeError):
            model.retention_rules({}, {})


class EnvLedgerTest(unittest.TestCase):
    def setUp(self):
        self.root = make_repo({"exps/project.yaml": PROJECT, "exps/ENV.md": ENV_MD})

    def test_parse_skips_fenced_example(self):
        envs = envledger.load(self.root)
        self.assertEqual([e["name"] for e in envs], ["gpu-a", "old-style"])
        self.assertEqual(envs[0]["gotcha"], ["one", "two"])
        self.assertEqual(envs[0]["expect"], "^W$")

    def test_activation(self):
        gpu = envledger.find(envledger.load(self.root), "gpu-a")
        self.assertEqual(envledger.activation(gpu), {"conda": "/envs/a", "modules": ["Miniforge3/24.11.3-1", "cuda/12.8"]})
        self.assertEqual(envledger.module_list("a, b"), ["a", "b"])
        self.assertEqual(envledger.problems(gpu), [])

    def test_usable_problems(self):
        self.assertEqual(envledger.usable_problems(self.root, "gpu-a", "alpha"), [])
        self.assertIn("not 'beta'", " ".join(envledger.usable_problems(self.root, "gpu-a", "beta")))
        self.assertIn("no environment", " ".join(envledger.usable_problems(self.root, "nope", "alpha")))
        (self.root / "exps" / "ENV.md").unlink()
        self.assertIn("missing", " ".join(envledger.usable_problems(self.root, "gpu-a", "alpha")))


class RealProjectsTest(unittest.TestCase):
    """Read-only, on this machine's projects: the model reads every record and renders every INDEX."""

    def test_read_and_render(self):
        if not REAL:
            self.skipTest("no project.yaml under ~/ResearchProjects")
        for f in REAL:
            root = Path(f).parents[1]
            with self.subTest(root=str(root)):
                model.render_index(root)
                model.check(root)
                envledger.load(root)


if __name__ == "__main__":
    unittest.main()
