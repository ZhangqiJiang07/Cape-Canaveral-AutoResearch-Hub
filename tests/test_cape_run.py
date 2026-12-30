"""cape-run, the runner every driver uses: one standalone file."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from cape.lab_infra.clusters.interface import RUNNER, RUNNER_VERSION
from tests.helpers import git, make_repo


class CapeRunTest(unittest.TestCase):
    def setUp(self):
        self.snap = make_repo({"a.txt": "a\n"})
        self.run_dir = Path(tempfile.mkdtemp(prefix="cape-run-"))

    def run_job(self, command, setup=(), env=None, restart=None):
        path = self.run_dir / "run_manifest.json"
        if not path.exists():
            path.write_text(json.dumps({"run_id": "r", "cwd": str(self.snap), "command": command,
                                        "env": env or {}, "setup": list(setup), "attempts": []}))
        penv = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp")}
        if restart is not None:
            penv["CAPE_RESTART_COUNT"] = str(restart)
        # -I: isolated, no PYTHONPATH and no cape package: on a cluster this file is all there is
        p = subprocess.run(["/usr/bin/python3", "-I", str(RUNNER), str(self.run_dir)], env=penv)
        return p.returncode, json.loads(path.read_text())

    def test_version(self):
        out = subprocess.run(["/usr/bin/python3", "-I", str(RUNNER), "--version"], capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), RUNNER_VERSION)

    def test_runs_setup_then_command_in_the_snapshot(self):
        code, m = self.run_job('echo "$GREETING $(cat a.txt) $FROM_SETUP"', setup=["export FROM_SETUP=set-up"],
                               env={"GREETING": "hi"})
        self.assertEqual(code, 0)
        log = (self.run_dir / "log.txt").read_text()
        self.assertIn("[cape-run]", log)
        self.assertIn("hi a set-up\n", log)
        (a,) = m["attempts"]
        self.assertEqual((a["exit_code"], a["wrote_to_snapshot"], a["restart"]), (0, False, 0))
        self.assertTrue(a["started_at"] <= a["ended_at"])

    def test_setup_failure_is_the_job_failing(self):
        code, m = self.run_job("echo never", setup=["false", "echo also-never"])
        self.assertNotEqual(code, 0)
        self.assertNotIn("never", (self.run_dir / "log.txt").read_text().split("\n", 1)[1])
        self.assertEqual(m["attempts"][0]["exit_code"], code)

    def test_exit_code_and_writing_into_the_snapshot(self):
        code, m = self.run_job("touch stray.txt; exit 4")
        self.assertEqual((code, m["attempts"][0]["exit_code"], m["attempts"][0]["wrote_to_snapshot"]), (4, 4, True))

    def test_only_writing_counts_and_ignored_files_do_not(self):
        """A job that only reads its code is not marked; one that writes a file in a subdirectory is."""
        (self.snap / ".gitignore").write_text("__pycache__/\n")
        git(self.snap, "add", ".gitignore")
        git(self.snap, "commit", "-qm", "ignore")
        code, m = self.run_job("cat a.txt; mkdir -p __pycache__; touch __pycache__/x.pyc")
        self.assertEqual((code, m["attempts"][-1]["wrote_to_snapshot"]), (0, False))
        self.run_dir = Path(tempfile.mkdtemp(prefix="cape-run-"))          # a second job
        code, m = self.run_job("mkdir -p out; touch out/result.json")
        self.assertEqual((code, m["attempts"][-1]["wrote_to_snapshot"]), (0, True))

    def test_a_requeued_job_appends_an_attempt(self):
        self.run_job("echo one >> out.log; exit 1", restart=0)
        (self.snap / "out.log").unlink()
        code, m = self.run_job("echo one >> out.log; exit 1", restart=1)
        self.assertEqual([a["restart"] for a in m["attempts"]], [0, 1])
        self.assertEqual((self.run_dir / "log.txt").read_text().count("[cape-run]"), 2)    # log appended too


def runner(op, spec):
    """`cape-run prepare` / `clean`, isolated: (exit code, stdout, stderr)."""
    p = subprocess.run(["/usr/bin/python3", "-I", str(RUNNER), op], input=json.dumps(spec), capture_output=True,
                       text=True, env={"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/tmp")})
    return p.returncode, p.stdout.strip(), p.stderr.strip()


class SnapshotTest(unittest.TestCase):
    """Phase 3 step 3: snapshots and cleaning, done by cape-run on the machine the jobs run on."""

    def setUp(self):
        self.proj = make_repo({"train.py": "print(1)\n", ".gitignore": "data/\nbuild/\n"})
        tmp = self.proj.parent
        git(tmp, "init", "-q", "--bare", str(tmp / "origin.git"))
        git(self.proj, "remote", "add", "origin", str(tmp / "origin.git"))
        git(self.proj, "push", "-q", "origin", "main")
        self.commit = git(self.proj, "rev-parse", "HEAD")
        self.code = tmp / "cluster" / "proj"
        self.spec = {"code_dir": str(self.code), "origin": str(tmp / "origin.git")}

    def prepare(self, **kw):
        return runner("prepare", dict(self.spec, commit=self.commit, **kw))

    def test_a_snapshot_is_read_only_and_holds_only_the_commit(self):
        code, out, err = self.prepare()
        self.assertEqual(code, 0, err)
        snap = Path(out)
        self.assertEqual(snap, Path(f"{self.code}.snapshots") / self.commit[:12])
        self.assertTrue(Path(f"{snap}.ready").exists())
        self.assertEqual((snap / "train.py").read_text(), "print(1)\n")
        self.assertFalse(os.access(snap / "train.py", os.W_OK))
        self.assertFalse(os.access(snap, os.W_OK))
        self.assertEqual(sorted(p.name for p in snap.iterdir()), [".git", ".gitignore", "train.py"])
        self.assertEqual(self.prepare()[1], out)                               # ready: used again
        os.remove(f"{snap}.ready")                                              # half made: made again
        self.assertEqual(self.prepare(), (0, out, ""))
        self.assertTrue(Path(f"{snap}.ready").exists())

    def test_prepare_refuses(self):
        self.prepare()
        code, _, err = runner("prepare", dict(self.spec, commit="0" * 40))
        self.assertEqual((code, "push it first" in err), (3, True))

    def test_clean_runs_and_snapshots(self):
        snap = Path(self.prepare()[1])
        data = self.proj.parent / "runs"
        files = {"run_manifest.json": 1, "log.txt": 1, "training/metrics.json": 1, "checkpoints/model.bin": 1000,
                 "eval/scores.json": 10, "eval/preds.bin": 100}
        for run in ("r1", "r2"):
            for rel, size in files.items():
                (data / run / rel).parent.mkdir(parents=True, exist_ok=True)
                (data / run / rel).write_text("x" * size)
        runs = {str(data / "r1"): ["eval/"], str(data / "r2"): None, str(data / "gone"): ["eval/"]}
        spec = dict(self.spec, runs=runs, commits=[self.commit, "f" * 40])

        code, out, err = runner("clean", dict(spec, apply=False))
        self.assertEqual(code, 0, err)
        rep = json.loads(out)
        self.assertEqual(rep["runs"][str(data / "r1")]["delete_bytes"], 1000)
        self.assertEqual(rep["runs"][str(data / "r2")]["groups"], {"checkpoints/": [1, 1000], "eval/": [2, 110]})
        self.assertEqual(rep["runs"][str(data / "gone")], {"missing": True})
        self.assertEqual(rep["snapshots"], {self.commit: {"state": "would remove"}, "f" * 40: {"state": "absent"}})
        self.assertTrue((data / "r1" / "checkpoints" / "model.bin").exists() and snap.exists())    # a dry run

        rep = json.loads(runner("clean", dict(spec, apply=True))[1])
        self.assertEqual(sorted(str(p.relative_to(data)) for p in data.rglob("*") if p.is_file()),
                         ["r1/eval/preds.bin", "r1/eval/scores.json", "r1/log.txt", "r1/run_manifest.json",
                          "r1/training/metrics.json", "r2/log.txt", "r2/run_manifest.json", "r2/training/metrics.json"])
        self.assertFalse((data / "r1" / "checkpoints").exists())
        self.assertEqual(rep["snapshots"][self.commit], {"state": "removed"})
        self.assertFalse(snap.exists() or Path(f"{snap}.ready").exists())
        self.assertNotIn(self.commit[:12], git(self.code, "worktree", "list"))

    def test_clean_whole_removes_run_dirs_and_nothing_outside_runs(self):
        self.prepare()
        data = self.proj.parent / "runs"
        for rel in ("r1/run_manifest.json", "r1/training/m.json", "r1/checkpoints/m.bin"):
            (data / rel).parent.mkdir(parents=True, exist_ok=True)
            (data / rel).write_text("xx")
        other = self.proj.parent / "data" / "set"
        other.mkdir(parents=True)
        (other / "a.csv").write_text("1")
        spec = dict(self.spec, runs={str(data / "r1"): None, str(other): None}, commits=[], whole=True)
        rep = json.loads(runner("clean", dict(spec, apply=False))[1])
        self.assertEqual(rep["runs"][str(data / "r1")]["groups"],
                         {"(records)": [1, 2], "training/": [1, 2], "checkpoints/": [1, 2]})
        self.assertTrue((data / "r1").exists())                                        # a dry run
        rep = json.loads(runner("clean", dict(spec, apply=True))[1])
        self.assertFalse((data / "r1").exists())
        self.assertIn("refused", rep["runs"][str(other)])
        self.assertTrue((other / "a.csv").exists())                                   # never outside runs/

    def test_a_snapshot_a_job_wrote_to_is_kept(self):
        snap = Path(self.prepare()[1])
        os.chmod(snap, 0o755)
        (snap / "stray.txt").write_text("oops")
        rep = json.loads(runner("clean", dict(self.spec, runs={}, commits=[self.commit], apply=True))[1])
        self.assertEqual(rep["snapshots"][self.commit], {"state": "written", "changes": ["?? stray.txt"]})
        self.assertTrue((snap / "stray.txt").exists())


class ContractTest(unittest.TestCase):
    def test_submit_help_names_every_variable_and_placeholder_a_job_gets(self):
        """The training contract is written once, in `cape submit -h` (JOB_VARIABLES, PLACEHOLDERS): it must be the code's."""
        import contextlib, io
        from cape import cli
        from cape.lab_infra.clusters.interface import (JOB_VARIABLES, PLACEHOLDERS, ProjectRef, RunSpec, manifest,
                                                       placeholders)
        spec = RunSpec(project=ProjectRef("p", "o", {}), exp_id="E", trial="T", run_id="R", commit="c", command="x",
                       snapshot="/snap")
        self.assertEqual(set(JOB_VARIABLES), set(manifest(spec, "c", "/run", "/data")["env"]))
        self.assertEqual(set(PLACEHOLDERS), set(placeholders(spec, "/run", "/data")))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["submit", "-h"]), 0)
        for name in JOB_VARIABLES:
            self.assertIn(name, out.getvalue())
        for name in PLACEHOLDERS:
            self.assertIn("{%s}" % name, out.getvalue())


if __name__ == "__main__":
    unittest.main()
