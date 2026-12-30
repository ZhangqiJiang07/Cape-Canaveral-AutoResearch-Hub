import glob
import os
import unittest

from cape import yamlish


class YamlishTest(unittest.TestCase):

    def test_flow_values(self):
        d = yamlish.loads('a: {name: "x, y: z", n: [1, 2.5, true, null], s: \'it\'\'s\'}  # c\n'
                          'b: /p/q   # comment\nc: "{data_root}/runs"\n')
        self.assertEqual(d["a"], {"name": "x, y: z", "n": [1, 2.5, True, None], "s": "it's"})
        self.assertEqual(d["b"], "/p/q")
        self.assertEqual(d["c"], "{data_root}/runs")

    def test_roundtrip(self):
        d = {"a": {"k": ["x y", 1, None]}, "b": "plain", "c": "1.0", "d": "{data_root}/x"}
        self.assertEqual(yamlish.loads(yamlish.dumps(d)), d)

    def test_one_level_block_style(self):
        d = yamlish.loads('env:\n  A: "1"   # c\n  B: "{x}/y"\nkeep:\n  - a\n  - [b, c]\nz: 1\n')
        self.assertEqual(d, {"env": {"A": "1", "B": "{x}/y"}, "keep": ["a", ["b", "c"]], "z": 1})
        with self.assertRaises(yamlish.YamlError):
            yamlish.loads("a:\n  b:\n    c: 1\n")
        with self.assertRaises(yamlish.YamlError):
            yamlish.loads("  x: 1\n")

    def test_flow_collection_over_several_lines(self):
        d = yamlish.loads('keep: ["a", "b#c",   # first\n       "d"]\nnext: {x: [1,\n  2]}\n')
        self.assertEqual(d, {"keep": ["a", "b#c", "d"], "next": {"x": [1, 2]}})

    def test_no_multiline_strings(self):
        # cluster.yaml's env_init must therefore be a list of one-line commands
        with self.assertRaises(yamlish.YamlError):
            yamlish.loads("env_init: |\n  source a\n  module load b\n")


REAL = sorted(glob.glob(os.path.expanduser("~/ResearchProjects/*/exps/project.yaml"))
              + glob.glob(os.path.expanduser("~/ResearchProjects/*/*/exps/project.yaml")))


class RealProjectFilesTest(unittest.TestCase):
    """Read-only: every project.yaml on this machine still parses."""

    def test_reads_every_real_project_yaml(self):
        if not REAL:
            self.skipTest("no project.yaml under ~/ResearchProjects")
        for f in REAL:
            with self.subTest(f=f):
                self.assertTrue(yamlish.load(f))


if __name__ == "__main__":
    unittest.main()
