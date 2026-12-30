"""Phase 3 step 2: the slurm driver, against a fake ssh and Slurm (tests/fake_slurm.py) that run jobs on this machine."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from cape.lab_infra.clusters import interface
from cape.lab_infra.clusters.drivers import slurm
from cape.lab_infra.clusters.interface import JobState, ProjectRef, RunSpec
from cape.errors import CapeError, ClusterUnreachable
from tests.helpers import git, make_repo

HERE = Path(__file__).resolve().parent
CFG = {"driver": "slurm", "ssh_host": "fakehost", "python": sys.executable, "runner": str(interface.RUNNER),
       "slots": 2, "partition": "p1", "max_time": "3-00:00:00", "cpus_with_gpus": "no", "cost_unit": "SU",
       "gpus": {"gx100": 480}, "env_init": ["export SCRATCH={data_root}/.tmp"]}


class SlurmTest(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp(prefix="cape-slurm-")).resolve()
        self.bin, self.state = tmp / "bin", tmp / "slurm"
        self.bin.mkdir()
        self.state.mkdir()
        for name in ("ssh", "sbatch", "squeue", "sacct", "scancel"):
            (self.bin / name).symlink_to(HERE / "fake_slurm.py")
        self.env = {k: os.environ.get(k) for k in ("PATH", "FAKE_SLURM")}
        os.environ["PATH"] = f"{self.bin}{os.pathsep}{os.environ['PATH']}"
        os.environ["FAKE_SLURM"] = str(self.state)
        self.snap = make_repo({"train.py": "print('hi')\n"})
        self.data = tmp / "data"
        self.d = slurm.SlurmDriver("fake", dict(CFG))

    def tearDown(self):
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def spec(self, command, run_id="e1__t__r001", **res):
        return RunSpec(project=ProjectRef("toy", "origin", {"code_dir": "/c/toy", "data_root": str(self.data),
                                                            "qos": "normal"}),
                       exp_id="e1", trial="t", run_id=run_id, commit="abc", command=command,
                       env={"OUT": "{training_dir}/out.txt"}, resources=res, snapshot=str(self.snap))

    def run_to_end(self, spec):
        job_id, run_dir = self.d.start(spec)
        spec.run_dir = run_dir
        end = time.time() + 20
        while time.time() < end:
            st = self.d.jobs([job_id])[job_id]
            if st.status not in ("queued", "running"):
                return job_id, st
            time.sleep(0.2)
        self.fail("the job did not end")

    # ---------------------------------------------------------------- the job script
    def test_job_script_asks_for_what_the_run_needs(self):
        gpu = self.d.sbatch(self.spec("x", gpu="gx100", gpus=2, time="2:00:00"), "/r/run")
        self.assertIn("#SBATCH --gres=gpu:gx100:2\n", gpu)
        self.assertIn("#SBATCH --time=2:00:00\n", gpu)
        self.assertIn("#SBATCH --partition=p1\n", gpu)
        self.assertIn("#SBATCH --qos=normal\n", gpu)
        self.assertIn("#SBATCH --chdir=/r/run\n", gpu)
        self.assertNotIn("cpus-per-task", gpu)
        self.assertIn(f"exec {sys.executable} ", gpu)
        cpu = self.d.sbatch(self.spec("x", gpus=0, cpus=4), "/r/run")
        self.assertIn("#SBATCH --cpus-per-task=4\n", cpu)
        self.assertNotIn("--gres", cpu)
        self.assertIn("#SBATCH --time=01:00:00\n", cpu)

    def test_the_free_lane(self):
        with self.assertRaisesRegex(CapeError, "has no free lane"):
            self.d.sbatch(self.spec("x", gpu="gx100", free=True), "/r/run")
        d = slurm.SlurmDriver("fake", {**CFG, "free_lane": ["--qos=killable"]})
        free = d.sbatch(self.spec("x", gpu="gx100", gpus=2, free=True), "/r/run")
        self.assertIn("#SBATCH --qos=killable\n", free)
        self.assertNotIn("--qos=normal", free)                  # the binding's QoS gives way to the lane's
        self.assertEqual(d.cost(self.spec("x", gpu="gx100", gpus=2, free=True), JobState("done", seconds=7200)),
                         (0.0, "SU"))
        self.assertEqual(d.cost(self.spec("x", gpu="gx100", gpus=2), JobState("done", seconds=7200)), (1920.0, "SU"))

    def test_job_script_refuses_what_the_cluster_does_not_allow(self):
        for res, why in (({"gpu": "gx100", "cpus": 8}, "gives CPUs with the GPUs"),
                         ({"gpu": "zz9"}, "not one of gx100"),
                         ({"gpus": 0, "time": "4-00:00:00"}, "over cluster fake's limit"),
                         ({"gpus": 0, "time": "soon"}, "D-HH:MM:SS")):
            with self.assertRaises(CapeError) as e:
                self.d.sbatch(self.spec("x", **res), "/r/run")
            self.assertIn(why, str(e.exception))

    def test_setup_activates_the_environment_after_env_init(self):
        lines = interface.setup({"name": "e", "modules": ["Miniforge3/24", "CUDA/12.8"], "conda": "/p/envs/x"},
                                ["init {data_root}"], "/d")
        self.assertEqual(lines, ["init /d", "module purge", "module load Miniforge3/24 CUDA/12.8",
                                 "source activate /p/envs/x"])
        self.assertEqual(interface.setup({"venv": "/v/"}), ["source /v/bin/activate"])
        with self.assertRaises(CapeError):
            interface.setup({"name": "c", "container": "/i.sqsh"})

    # ---------------------------------------------------------------- the operations, through the fake
    def test_a_run_starts_ends_is_fetched_and_costs_by_the_gpu_hour(self):
        spec = self.spec('echo "$TRIAL_ID $SCRATCH" > "$OUT"', gpu="gx100", gpus=1)
        job_id, st = self.run_to_end(spec)
        self.assertEqual((st.status, st.detail), ("done", ""))
        self.assertEqual(self.d.cost(spec, st)[1], "SU")
        self.assertAlmostEqual(self.d.cost(spec, st)[0], 480 * st.seconds / 3600, places=1)
        self.assertGreaterEqual(self.d.cost(spec, st)[0], 480)
        dest = Path(tempfile.mkdtemp(prefix="cape-fetch-"))
        got = self.d.fetch(spec, dest, ["training/**/*"])
        self.assertEqual(sorted(got), sorted(["run_manifest.json", "log.txt", "job.sbatch", f"slurm-{job_id}.out",
                                              "training/out.txt"]))
        self.assertEqual((dest / "training/out.txt").read_text(), f"t {self.data}/.tmp\n")
        self.assertEqual(self.d.cost(self.spec("x", gpus=0), st), (0.0, "SU"))

    def test_how_a_run_ended(self):
        _, st = self.run_to_end(self.spec("exit 3", run_id="e1__t__r002", gpus=0))
        self.assertEqual((st.status, st.detail), ("failed", "exit 3"))
        _, st = self.run_to_end(self.spec("touch stray.txt", run_id="e1__t__r003", gpus=0))
        self.assertEqual((st.status, st.detail), ("failed", "WROTE_TO_SNAPSHOT"))
        spec = self.spec("sleep 30", run_id="e1__t__r004", gpus=0)
        job_id, _ = self.d.start(spec)
        self.assertEqual(self.d.jobs([job_id])[job_id].status, "running")
        self.d.cancel([job_id])
        self.assertEqual(self.d.jobs([job_id])[job_id].status, "cancelled")
        self.assertEqual(self.d.jobs(["999"]), {})                       # the Pool calls an unknown job lost
        for st, code, want in (("TIMEOUT", "0:0", ("failed", "TIMEOUT")), ("OUT_OF_MEMORY", "0:125", ("failed", "OOM")),
                               ("NODE_FAIL", "0:0", ("failed", "NODE_FAIL")), ("PENDING", "0:0", ("queued", ""))):
            got = slurm.from_sacct(st, code, "10", False)
            self.assertEqual((got.status, got.detail), want)

    def test_a_cancelled_job_still_says_how_long_it_ran(self):
        spec = self.spec("sleep 30", gpu="gx100", gpus=1, time="2:00:00")
        job_id, _ = self.d.start(spec)
        self.d.cancel([job_id])
        st = self.d.jobs([job_id])[job_id]
        self.assertEqual(st.status, "cancelled")
        self.assertGreaterEqual(st.seconds, 3600)                                 # the fake sacct adds an hour
        self.assertGreaterEqual(self.d.cost(spec, st)[0], 480)

    def test_start_refuses_a_runner_of_another_version_and_an_existing_run_dir(self):
        old = Path(tempfile.mkdtemp()) / "cape_run.py"
        old.write_text(interface.RUNNER.read_text().replace(f'VERSION = "{interface.RUNNER_VERSION}"',
                                                            'VERSION = "0"'))
        with self.assertRaises(CapeError) as e:
            slurm.SlurmDriver("fake", dict(CFG, runner=str(old))).start(self.spec("true", gpus=0))
        self.assertIn("is version '0'", str(e.exception))
        self.assertFalse((self.data / "runs").exists())
        self.run_to_end(self.spec("true", run_id="e1__t__r005", gpus=0))
        with self.assertRaises(CapeError) as e:
            self.d.start(self.spec("true", run_id="e1__t__r005", gpus=0))
        self.assertIn("already exists", str(e.exception))

    def test_snapshot_run_and_clean_through_ssh(self):
        proj = make_repo({"train.py": "print('from the snapshot')\n"})
        origin = proj.parent / "origin.git"
        git(proj.parent, "init", "-q", "--bare", str(origin))
        git(proj, "remote", "add", "origin", str(origin))
        git(proj, "push", "-q", "origin", "main")
        commit = git(proj, "rev-parse", "HEAD")
        spec = self.spec("python3 train.py > $TRAINING_DIR/out.txt; mkdir -p $RUN_DIR/ckpt; echo w > $RUN_DIR/ckpt/m",
                         run_id="e1__t__r006", gpus=0)
        spec.project = ProjectRef("toy", str(origin), {"code_dir": str(proj.parent / "cluster" / "toy"),
                                                       "data_root": str(self.data)})
        spec.snapshot = self.d.prepare(spec.project, commit)
        self.assertEqual(spec.snapshot, str(proj.parent / "cluster" / f"toy.snapshots/{commit[:12]}"))
        _, st = self.run_to_end(spec)
        self.assertEqual(st.status, "done")
        self.assertEqual(Path(spec.run_dir, "training/out.txt").read_text(), "from the snapshot\n")
        rep = self.d.clean(spec.project, {spec.run_dir: []}, [commit], apply=True)
        self.assertEqual(rep["runs"][spec.run_dir]["groups"], {"ckpt/": [1, 2]})
        self.assertEqual(rep["snapshots"][commit], {"state": "removed"})
        self.assertFalse(Path(spec.snapshot).exists())
        with self.assertRaisesRegex(CapeError, "push it first"):
            self.d.prepare(spec.project, "0" * 40)

    def test_the_cluster_may_reach_the_repository_by_another_url(self):
        here = ProjectRef("toy", "git@alias:me/toy.git", {"code_dir": "~/toy", "data_root": "/d"})
        there = ProjectRef("toy", "git@alias:me/toy.git", dict(here.binding, origin="git@github.com:me/toy.git"))
        self.assertEqual(interface.runner_spec(here)["origin"], "git@alias:me/toy.git")
        self.assertEqual(interface.runner_spec(there)["origin"], "git@github.com:me/toy.git")

    def test_an_unreachable_cluster_is_its_own_error(self):
        d = slurm.SlurmDriver("fake", dict(CFG, ssh_host="down"))
        with self.assertRaises(ClusterUnreachable):
            d.jobs(["1"])
        with self.assertRaises(ClusterUnreachable):
            d.start(self.spec("true", gpus=0))


if __name__ == "__main__":
    unittest.main()
