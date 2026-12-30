import unittest

from cape.config import Project, check_slug
from cape.errors import CapeError
from tests.helpers import git, make_repo

NEW = """main_branch: main
default_cluster: alpha
collect: ["*.json"]
clusters:
  alpha: {code_dir: ~/c/proj, data_root: /d/proj, default_env: e1}
  beta: {code_dir: ~/b/proj, data_root: /b/proj}
default_agent: {agent: codex, model: m1}
"""


class ProjectTest(unittest.TestCase):
    def test_new_format(self):
        root = make_repo({"exps/project.yaml": NEW})
        p = Project.load(root)
        self.assertEqual(p.default_cluster, "alpha")
        self.assertEqual(p.binding()["data_root"], "/d/proj")
        self.assertEqual(p.binding("beta")["code_dir"], "~/b/proj")
        self.assertEqual(p.default_agent, {"agent": "codex", "model": "m1"})
        with self.assertRaises(CapeError):
            p.binding("gamma")

    def test_default_cluster_must_have_a_block(self):
        root = make_repo({"exps/project.yaml": NEW.replace("default_cluster: alpha", "default_cluster: gamma")})
        with self.assertRaises(CapeError):
            Project.load(root)

    def test_single_cluster_is_the_default(self):
        root = make_repo({"exps/project.yaml": "clusters:\n  only: {code_dir: ~/x}\n"})
        self.assertEqual(Project.load(root).default_cluster, "only")

    def test_no_clusters_block(self):
        root = make_repo({"exps/project.yaml": "area: demo\nproject: proj\ncode_dir: ~/demo/proj\n"})
        with self.assertRaisesRegex(CapeError, "no `clusters:` block"):
            Project.load(root)

    def test_missing_project_yaml(self):
        with self.assertRaises(CapeError):
            Project.load(make_repo({"README.md": "x"}))

    def test_rover_paths_and_loading_from_a_worktree(self):
        root = make_repo({"exps/project.yaml": NEW})
        p = Project.load(root)
        self.assertEqual(p.rover_worktree("focal-up"), root.parent / "proj.rovers" / "focal-up")
        self.assertEqual(p.rover_branch("focal-up"), "rover/focal-up")
        self.assertEqual(Project.rover_files(root, "focal-up"), root / "rovers" / "focal-up")
        wt = p.rover_worktree("focal-up")
        git(root, "worktree", "add", "-q", "-b", p.rover_branch("focal-up"), str(wt))
        self.assertEqual(Project.load(wt).root, root)              # a rover's worktree finds the main checkout

    def test_slugs(self):
        self.assertEqual(check_slug("a1-b"), "a1-b")
        for bad in ("A", "x", "-x", "x_y", "x" * 42, ""):
            with self.assertRaises(CapeError):
                check_slug(bad)


if __name__ == "__main__":
    unittest.main()
