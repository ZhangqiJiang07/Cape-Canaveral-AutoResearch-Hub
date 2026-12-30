import contextlib
import io
import json
import unittest
from pathlib import Path

from cape import __version__, gitops, state
from cape.cli import GROUPS, main
from cape.errors import CapeError
from tests.helpers import git, make_repo


class GitopsTest(unittest.TestCase):
    def test_commit_only_the_given_paths(self):
        root = make_repo({"a.txt": "1", "b.txt": "1"})
        (root / "a.txt").write_text("2")
        (root / "b.txt").write_text("2")
        sha = gitops.commit(root, ["a.txt"], "a")
        self.assertEqual(sha, gitops.head(root))
        self.assertIsNone(gitops.commit(root, ["a.txt"], "nothing"))
        self.assertEqual(gitops.tracked_changes(root), [" M b.txt"])

    def test_branches_and_checkouts(self):
        root = make_repo({"a.txt": "1"})
        self.assertEqual(gitops.current_branch(root), "main")
        self.assertTrue(gitops.branch_exists(root, "main"))
        self.assertFalse(gitops.branch_exists(root, "rover/x"))
        wt = root.parent / "proj.rovers" / "x"
        git(root, "worktree", "add", "-q", "-b", "rover/x", str(wt))
        self.assertEqual(gitops.main_checkout(wt), root)
        self.assertEqual(gitops.toplevel(wt), wt.resolve())
        with self.assertRaises(CapeError):
            gitops.main_checkout(Path("/"))


    def test_outside_a_repository_says_where_to_run(self):
        """Not git's own message: where to run cape instead (main checkout or a rover's worktree)."""
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            for find in (gitops.toplevel, gitops.main_checkout):
                with self.assertRaises(CapeError) as cm:
                    find(Path(d))
                self.assertIn("run cape inside the project's repository", str(cm.exception))
                self.assertNotIn("fatal", str(cm.exception))


class StateTest(unittest.TestCase):
    def test_home_is_the_test_home(self):
        self.assertNotEqual(state.home(), Path.home() / ".cape")

    def test_atomic_json(self):
        p = state.home() / "t" / "x.json"
        state.write_json(p, {"a": "中文"})
        self.assertEqual(state.read_json(p), {"a": "中文"})
        self.assertEqual(state.read_json(p.with_name("none.json"), []), [])
        self.assertEqual([f.name for f in p.parent.iterdir()], ["x.json"])   # no temporary file left behind
        with self.assertRaises(TypeError):
            state.write_json(p, {"bad": object()})
        self.assertEqual(json.loads(p.read_text()), {"a": "中文"})          # a failed write leaves the old file
        self.assertEqual([f.name for f in p.parent.iterdir()], ["x.json"])


class CliTest(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(list(argv))
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def test_help_lists_every_command_by_group(self):
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0)
        for group, cmds in GROUPS:
            self.assertIn(group, out)
            for name, _ in cmds:
                self.assertIn(f"  {name} ", out)

    def test_version(self):
        code, out, _ = self.run_cli("--version")
        self.assertEqual((code, out.strip()), (0, f"cape {__version__}"))

    def test_exps_gets_its_options(self):
        code, out, _ = self.run_cli("exps", "-h")
        self.assertEqual(code, 0)
        self.assertIn("-C", out)

    def test_an_error_is_one_line_and_exit_1(self):
        code, _, err = self.run_cli("catch", "x")
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("cape: "), err)


if __name__ == "__main__":
    unittest.main()
