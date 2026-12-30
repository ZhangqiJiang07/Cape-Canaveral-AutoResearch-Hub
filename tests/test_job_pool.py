"""Phase 2 step 1, the mechanics: submit → Pool → tick → local driver → job ends → the rover's thread is woken."""
import contextlib
import datetime as dt
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from cape import members
from cape.members.mainline import rovers
from cape.members.rover import agents
from cape.lab_infra import job_pool
from cape.members import rover
from cape import state
from cape.lab_infra.clusters import interface
from cape.lab_infra.clusters.drivers import local
from cape.errors import CapeError, ClusterUnreachable
from cape.lab_infra.records import model
from tests.helpers import git, make_repo

HERE = Path(__file__).resolve().parent
os.environ["CAPE_CLUSTER_INSTANCES"] = str(HERE / "fixtures" / "cluster_instances")


def new_project():
    """A project bound to the local cluster, with an origin, and one experiment. Each test gets its own CAPE_HOME."""
    os.environ["CAPE_HOME"] = tempfile.mkdtemp(prefix="cape-test-home-")
    tmp = Path(tempfile.mkdtemp(prefix="cape-pool-")).resolve()
    yaml = ("area: demo\nproject: toy\nmain_branch: main\ndefault_cluster: local\n"
            f"clusters:\n  local: {{code_dir: {tmp}/remote/toy, data_root: {tmp}/data}}\n"
            f"  metered: {{code_dir: {tmp}/remote/toy, data_root: {tmp}/data-metered}}\n"
            "env:\n  OUT: \"{run_dir}/out.txt\"\n")
    root = make_repo({"exps/project.yaml": yaml, "train.py": "print('hello')\n"})
    origin = tmp / "origin.git"
    git(tmp, "init", "-q", "--bare", str(origin))
    git(root, "remote", "add", "origin", str(origin))
    exp_id, _ = model.create(root, "toy-run", "does it run?")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "exp")
    git(root, "push", "-q", "-u", "origin", "main")
    return root, exp_id


def rover_protocol(root, slug, cluster, cost, extra=""):
    """Commit to main the protocol fields the Pool reads for a rover: its cluster and budget (and `extra` lines)."""
    p = root / "rovers" / slug / "protocol.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"---\nslug: {slug}\ncluster: {cluster}\nbudget: {{cost: \"{cost}\"}}\n{extra}---\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", f"protocol {slug}")
    git(root, "push", "-q")


def rover_worktree(root, slug):
    """A rover's worktree with one experiment of its own, pushed. Returns (worktree, exp_id)."""
    wt = root.parent / f"{root.name}.rovers" / slug
    git(root, "worktree", "add", "-q", "-b", f"rover/{slug}", str(wt))
    exp_id, _ = model.create(wt, "probe", "rover question")
    git(wt, "add", "-A")
    git(wt, "commit", "-q", "-m", "rover exp")
    git(wt, "push", "-q", "-u", "origin", f"rover/{slug}")
    return wt, exp_id


def wait_for(cond, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False


def tick_until(pred, timeout=15):
    return wait_for(lambda: (members.tick(wake=False), pred())[1], timeout)


def status(run_id):
    return job_pool.jobs("WHERE run_id=?", (run_id,))[0]


class PoolTest(unittest.TestCase):
    def setUp(self):
        self.root, self.exp = new_project()

    def test_submit_runs_and_collects(self):
        row = members.submit(self.root, self.exp, "t1", 'python3 train.py > "$OUT"; echo "{exp_id}" > {training_dir}/m.json')
        self.assertEqual((row["status"], row["rover"]), ("pending", None))
        self.assertTrue(row["run_id"].endswith("__t1__r001"))
        self.assertTrue(tick_until(lambda: status(row["run_id"])["status"] == "done"))
        j = status(row["run_id"])
        self.assertEqual((j["cost"], j["cost_unit"]), (0.0, "CPUh"))
        self.assertEqual(Path(j["run_dir"], "out.txt").read_text(), "hello\n")      # project env, placeholders
        got = job_pool.collect(self.root, self.exp)
        (run_id, dest, files, ignored), = got
        self.assertEqual(ignored, [])
        self.assertIn("training/m.json", files)
        self.assertIn("log.txt", files)
        self.assertEqual((dest / "training" / "m.json").read_text().strip(), self.exp)
        self.assertEqual(json.loads((dest / "run_state.json").read_text())["status"], "done")
        self.assertEqual(dest.parent.parent.parent, model.find_exp(self.root, self.exp)["_dir"])
        self.assertEqual(job_pool.collect(self.root, self.exp), [])                       # once
        r2 = members.submit(self.root, self.exp, "t1", "true")
        self.assertTrue(r2["run_id"].endswith("__r002"))

    def test_collect_leaves_out_what_git_ignores(self):
        (self.root / ".gitignore").write_text("*.lock\n")
        git(self.root, "add", "-A"); git(self.root, "commit", "-q", "-m", "ignore locks"); git(self.root, "push", "-q")
        row = members.submit(self.root, self.exp, "t1",
                              "mkdir -p {training_dir}/sub; echo 1 > {training_dir}/m.json; "
                              "touch {training_dir}/.training.lock {training_dir}/sub/x.lock")
        self.assertTrue(tick_until(lambda: status(row["run_id"])["status"] == "done"))
        (run_id, dest, files, ignored), = job_pool.collect(self.root, self.exp)
        self.assertEqual(sorted(ignored), ["training/.training.lock", "training/sub/x.lock"])
        self.assertIn("training/m.json", files)
        self.assertFalse(set(ignored) & set(files))
        self.assertFalse((dest / "training" / ".training.lock").exists())
        self.assertFalse((dest / "training" / "sub").exists())                  # the folder left empty goes too
        self.assertEqual(rover.ignored_files(self.root), {"code": [], "other": []})   # nothing for inspect to report

    def test_failures(self):
        a = members.submit(self.root, self.exp, "bad", "exit 3")
        b = members.submit(self.root, self.exp, "writes", "touch stray.txt")                  # the snapshot is read-only
        c = members.submit(self.root, self.exp, "forces", "chmod u+w . && touch stray.txt")   # ... but its owner may undo that
        rows = (a, b, c)
        self.assertTrue(tick_until(lambda: all(status(r["run_id"])["status"] == "failed" for r in rows), 30))
        self.assertEqual([status(r["run_id"])["detail"] for r in rows], ["exit 3", "exit 1", "WROTE_TO_SNAPSHOT"])
        self.assertIn("Permission denied", Path(status(b["run_id"])["run_dir"], "log.txt").read_text())

    def test_a_queued_job_runs_the_commit_it_was_submitted_at(self):
        first = git(self.root, "rev-parse", "HEAD")
        row = members.submit(self.root, self.exp, "t1", "python3 train.py > {run_dir}/out.txt")
        (self.root / "train.py").write_text("print('changed while queued')\n")       # before any tick
        git(self.root, "commit", "-q", "-am", "change")
        git(self.root, "push", "-q")
        self.assertTrue(tick_until(lambda: status(row["run_id"])["status"] == "done"))
        j = status(row["run_id"])
        self.assertEqual(Path(j["run_dir"], "out.txt").read_text(), "hello\n")
        self.assertEqual(json.loads(Path(j["run_dir"], "run_manifest.json").read_text())["commit"], first)

    def test_runs_the_pinned_commit_after_record_commits(self):
        """--commit runs the plan's implementation commit, not HEAD; one commit, one snapshot."""
        impl = git(self.root, "rev-parse", "HEAD")
        (self.root / "train.py").write_text("print('later code')\n")
        git(self.root, "commit", "-q", "-am", "later")
        git(self.root, "push", "-q")
        rows = [members.submit(self.root, self.exp, t, "python3 train.py > {run_dir}/out.txt", commit=impl[:10])
                for t in ("a", "b")]
        self.assertTrue(tick_until(lambda: all(status(r["run_id"])["status"] == "done" for r in rows)))
        for r in rows:
            j = status(r["run_id"])
            self.assertEqual(Path(j["run_dir"], "out.txt").read_text(), "hello\n")
            self.assertEqual(json.loads(j["spec"])["commit"], impl)
        with self.assertRaisesRegex(CapeError, "no such commit"):
            members.submit(self.root, self.exp, "t1", "true", commit="f" * 40)
        git(self.root, "checkout", "-q", "-b", "side", impl)
        (self.root / "side.txt").write_text("x\n")
        git(self.root, "add", "side.txt")
        git(self.root, "commit", "-q", "-m", "side")
        side = git(self.root, "rev-parse", "HEAD")
        git(self.root, "checkout", "-q", "main")
        with self.assertRaisesRegex(CapeError, "not in the history"):
            members.submit(self.root, self.exp, "t1", "true", commit=side)

    def test_refuses_uncommitted_and_unpushed(self):
        (self.root / "train.py").write_text("print('changed')\n")
        with self.assertRaisesRegex(CapeError, "uncommitted"):
            members.submit(self.root, self.exp, "t1", "true")
        git(self.root, "commit", "-q", "-am", "change")
        with self.assertRaisesRegex(CapeError, "not pushed"):
            members.submit(self.root, self.exp, "t1", "true")
        with self.assertRaisesRegex(CapeError, "experiment .* not found"):
            members.submit(self.root, "20990101-001-nope", "t1", "true")

    def test_slots(self):
        rows = [members.submit(self.root, self.exp, f"s{i}", "sleep 1") for i in range(3)]
        members.tick(wake=False)
        self.assertEqual([status(r["run_id"])["status"] != "pending" for r in rows], [True, True, False])
        self.assertTrue(tick_until(lambda: all(status(r["run_id"])["status"] == "done" for r in rows)))

    def test_one_tick_at_a_time(self):
        members.submit(self.root, self.exp, "t1", "true")
        with state.lock():
            self.assertIsNone(members.tick(wake=False))
        results = []
        ts = [threading.Thread(target=lambda: results.append(members.tick(wake=False))) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        started = [r for res in results if res for r in res["started"]]
        self.assertEqual(len(started), 1)

    def test_the_environment_comes_from_env_md(self):
        py = self.root / "exps" / "project.yaml"
        py.write_text(py.read_text().replace("data_root: ", "default_env: e1, data_root: "))
        (self.root / "exps" / "ENV.md").write_text("### env: e1\nwhere: local\nvenv: /v/e1\nmodules: [m1, m2]\n")
        git(self.root, "commit", "-q", "-am", "env")
        git(self.root, "push", "-q")
        with self.assertRaisesRegex(CapeError, "has no environment 'e1'"):     # ENV.md is not in the commit yet
            members.submit(self.root, self.exp, "t1", "true")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "env")
        git(self.root, "push", "-q")
        row = members.submit(self.root, self.exp, "t1", "true")
        self.assertEqual(json.loads(row["spec"])["activation"], {"name": "e1", "venv": "/v/e1", "modules": ["m1", "m2"]})
        py.write_text(py.read_text().replace("default_env: e1", "default_env: e2"))
        git(self.root, "commit", "-q", "-am", "env2")
        git(self.root, "push", "-q")
        with self.assertRaisesRegex(CapeError, "no environment 'e2'"):
            members.submit(self.root, self.exp, "t1", "true")

    def test_cancel(self):
        waiting = members.submit(self.root, self.exp, "t1", "true")
        self.assertEqual(job_pool.cancel(self.root, [waiting["run_id"]]), [waiting["run_id"]])
        self.assertEqual(status(waiting["run_id"])["status"], "cancelled")
        self.assertIsNone(status(waiting["run_id"])["woken_at"])            # the mainline cancelled it
        running = members.submit(self.root, self.exp, "t2", "sleep 30")
        self.assertTrue(tick_until(lambda: status(running["run_id"])["status"] == "running"))
        job_pool.cancel(self.root, [running["run_id"]])
        pid = state.read_json(state.home() / "local-jobs" / f"{running['run_id']}.json")["pid"]
        self.assertTrue(wait_for(lambda: not local._alive(pid)))
        members.tick(wake=False)
        self.assertEqual(status(running["run_id"])["status"], "cancelled")
        with self.assertRaisesRegex(CapeError, "already ended"):
            job_pool.cancel(self.root, [running["run_id"]])
        with self.assertRaisesRegex(CapeError, "no run"):
            job_pool.cancel(self.root, ["nope"])

    def test_clean_a_finished_experiment(self):
        py = self.root / "exps" / "project.yaml"
        py.write_text(py.read_text() + "retention_keep: [eval/]\nsmoke_trials: smoke-*\n")
        git(self.root, "commit", "-qam", "retention")
        git(self.root, "push", "-q")
        make = "mkdir -p {run_dir}/checkpoints {run_dir}/eval && echo w > {run_dir}/checkpoints/m.bin && echo s > {run_dir}/eval/s.json"
        rows = [members.submit(self.root, self.exp, t, make) for t in ("main", "smoke-1")]
        bad = members.submit(self.root, self.exp, "crashed", "exit 1")
        self.assertTrue(tick_until(lambda: all(status(r["run_id"])["status"] in interface.ENDED
                                               for r in rows + [bad]), 30))
        with self.assertRaisesRegex(CapeError, "clean only a concluded"):
            job_pool.clean(self.root, self.exp)
        f = model.find_exp(self.root, self.exp)["_dir"] / "experiment.yaml"
        f.write_text(re.sub(r"(?m)^status: .*$", "status: concluded", f.read_text()))
        with self.assertRaisesRegex(CapeError, "not yet ended and collected"):
            job_pool.clean(self.root, self.exp)
        job_pool.collect(self.root, self.exp)

        dry = job_pool.clean(self.root, self.exp)
        main, smoke = (Path(status(r["run_id"])["run_dir"]) for r in rows)
        self.assertTrue((main / "checkpoints" / "m.bin").exists())                   # a dry run deletes nothing
        self.assertEqual(dry["skipped"], [("crashed", bad["run_id"], "failed")])
        self.assertEqual(list(dry["local"]["snapshots"].values()), [{"state": "would remove"}])

        job_pool.clean(self.root, self.exp, apply=True)
        self.assertFalse((main / "checkpoints").exists())
        self.assertTrue((main / "eval" / "s.json").exists())                          # retention_keep
        self.assertFalse((smoke / "eval").exists())                                   # a smoke trial keeps records only
        self.assertTrue((smoke / "run_manifest.json").exists() and (smoke / "log.txt").exists())
        self.assertTrue(Path(status(bad["run_id"])["run_dir"], "log.txt").exists())
        snap = Path(json.loads(rows[0]["spec"])["project"]["binding"]["code_dir"] + ".snapshots")
        self.assertEqual([p.name for p in snap.iterdir()], [])
        log = json.loads((f.parent / "clean_log.json").read_text())
        self.assertEqual(log[0]["keep"], ["eval/"])

        dry = job_pool.clean(self.root, self.exp, whole=True)                        # --all: every trial, nothing kept
        self.assertEqual(dry["skipped"], [])
        self.assertTrue(main.exists())
        job_pool.clean(self.root, self.exp, apply=True, whole=True)
        self.assertFalse(main.exists() or smoke.exists() or Path(status(bad["run_id"])["run_dir"]).exists())
        self.assertTrue((f.parent / "trials" / "main" / rows[0]["run_id"] / "run_manifest.json").exists())   # records stay
        log = json.loads((f.parent / "clean_log.json").read_text())
        self.assertEqual([e["all"] for e in log], [False, True])

    def test_start_failure_is_an_event(self):
        row = members.submit(self.root, self.exp, "t1", "true")
        con = job_pool.db()
        spec = json.loads(row["spec"])
        spec["commit"] = "0" * 40
        con.execute("UPDATE jobs SET spec=? WHERE id=?", (json.dumps(spec), row["id"]))
        con.commit()
        members.tick(wake=False)
        j = status(row["run_id"])
        self.assertEqual(j["status"], "failed")
        self.assertIn("could not start", j["detail"])


class SubmitEnvTest(unittest.TestCase):
    """`cape submit --env`: a run in another environment than the cluster's default."""

    def setUp(self):
        self.root, self.exp = new_project()
        py = self.root / "exps" / "project.yaml"
        py.write_text(py.read_text().replace("remote/toy, data_root: ", "remote/toy, default_env: main-env, data_root: "))
        block = "### env: {}\nwhere: {}\nvenv: /v/{}\nversions: python 3\nwitness: true\nexpect: .*\nvalidated: {}\n\n"
        (self.root / "exps" / "ENV.md").write_text(
            "# Environments\n\n" + block.format("main-env", "local", "main", "2026-12-01 (job 1)")
            + "## Baselines\n\n" + block.format("base-a", "local", "a", "2026-12-02 (job 2)")
            + block.format("base-new", "local", "new", "FILL: the date")
            + block.format("base-far", "metered", "far", "2026-12-02 (job 3)"))
        self.push(self.root)

    def push(self, where):
        git(where, "add", "-A")
        git(where, "commit", "-q", "-m", "records")
        git(where, "push", "-q")

    def submit(self, trial, **kw):
        row = members.submit(self.root, self.exp, trial, "true", **kw)
        return json.loads(row["spec"])["activation"], row["note"]

    def test_each_run_picks_its_own(self):
        self.assertEqual(self.submit("ours"), ({"name": "main-env", "venv": "/v/main"}, ""))
        self.assertEqual(self.submit("a", env="base-a"), ({"name": "base-a", "venv": "/v/a"}, ""))
        self.assertEqual(self.submit("far", env="base-far", cluster="metered")[0]["name"], "base-far")

    def test_not_validated_is_allowed_and_said(self):
        activation, note = self.submit("witness", env="base-new")
        self.assertEqual(activation["name"], "base-new")
        self.assertIn("not validated yet", note)

    def test_unknown_or_on_another_cluster_is_refused(self):
        with self.assertRaisesRegex(CapeError, "no environment 'nope'"):
            self.submit("t", env="nope")
        with self.assertRaisesRegex(CapeError, "base-far is on metered .* not on local"):
            self.submit("t", env="base-far")
        self.assertEqual(job_pool.jobs(), [])

    def rover(self):
        rover_protocol(self.root, "r1", "local", "10 CPUh", "env: main-env\n")
        return rover_worktree(self.root, "r1")

    def edit(self, wt, old, new):
        f = wt / "exps" / "ENV.md"
        self.assertIn(old, f.read_text())
        f.write_text(f.read_text().replace(old, new))
        self.push(wt)

    def test_a_rover_uses_shared_ones_as_main_defines_them(self):
        wt, exp = self.rover()
        env = lambda **kw: (lambda r: (json.loads(r["spec"])["activation"], r["note"]))(members.submit(wt, exp, "t", "true", **kw))
        self.assertEqual(env(), ({"name": "main-env", "venv": "/v/main"}, ""))                # its protocol's
        self.assertEqual(env(env="base-a"), ({"name": "base-a", "venv": "/v/a"}, ""))
        self.edit(wt, "venv: /v/main", "venv: /v/other")                                      # on its branch: no effect
        activation, note = env()
        self.assertEqual(activation, {"name": "main-env", "venv": "/v/main"})
        self.assertIn("main's entry is used", note)

    def test_a_rovers_own_environment_lives_in_its_folder(self):
        wt, exp = self.rover()
        home = f"{self.root_data()}/envs/r1"
        new = "### env: mine\nwhere: local\nconda: {}\n\n## Baselines"
        self.edit(wt, "## Baselines", new.format("/v/main"))                                  # a shared one, renamed
        with self.assertRaisesRegex(CapeError, "must be in .*/envs/r1/"):
            members.submit(wt, exp, "t", "true", env="mine")
        self.edit(wt, "conda: /v/main", f"conda: {home}/../../x")
        with self.assertRaisesRegex(CapeError, "must be in"):
            members.submit(wt, exp, "t", "true", env="mine")
        self.edit(wt, f"conda: {home}/../../x", f"conda: {home}/mine")
        row = members.submit(wt, exp, "t", "true", env="mine")
        self.assertEqual(json.loads(row["spec"])["activation"], {"name": "mine", "conda": f"{home}/mine"})
        self.assertIn("not validated yet", row["note"])
        with self.assertRaisesRegex(CapeError, "no environment 'mine'"):                      # not the mainline's
            self.submit("t", env="mine")

    def root_data(self):
        from cape.config import Project
        return Project.load(self.root).binding("local")["data_root"]

    def test_command_line(self):
        from cape.cli import main as cli
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli(["submit", "-C", str(self.root), "--exp", self.exp, "--trial", "w", "--env", "base-new",
                                  "--", "true"]), 0)
        self.assertIn("not validated yet", out.getvalue())
        self.assertEqual(json.loads(job_pool.jobs()[0]["spec"])["activation"]["name"], "base-new")


class AgentsTest(unittest.TestCase):
    def test_commands(self):
        self.assertEqual(agents.command("codex", "resume", thread="T", prompt="hi", model="m", effort=None),
                         ["codex", "exec", "resume", "--json", "--dangerously-bypass-approvals-and-sandbox", "-m", "m",
                          "T", "hi"])
        self.assertEqual(agents.command("claude", "start", prompt="go", model=None, effort="high"),
                         ["claude", "-p", "--output-format", "json", "--dangerously-skip-permissions", "--effort",
                          "high", "go"])
        self.assertEqual(agents.thread_id("codex", '{"type":"x"}\n{"type":"thread.started","thread_id":"abc"}\n'), "abc")
        self.assertEqual(agents.thread_id("claude", '{"session_id":"s1","result":"ok"}'), "s1")
        with self.assertRaises(CapeError):
            agents.command("nope", "start", prompt="x")


class GuardTest(unittest.TestCase):
    """Phase 4's guards: a rover's budget, checked at submit; the mainline's slot on every cluster."""
    def setUp(self):
        self.root, self.main_exp = new_project()

    def tearDown(self):
        for j in job_pool.jobs():
            if j["status"] in interface.ACTIVE:
                interface.driver(j["cluster"]).cancel([j["job_id"]])

    def rover(self, slug, cost, extra=""):
        rover_protocol(self.root, slug, "metered", cost, extra)
        return rover_worktree(self.root, slug)

    def test_budget_is_checked_at_submit(self):
        wt, exp = self.rover("r1", "3 CPUh")                    # metered: 1 CPUh per hour of a job
        first = members.submit(wt, exp, "t0", "true", resources={"time": "01:00:00"})
        self.assertEqual(first["budget"], "budget 3 CPUh: used 0; waiting or running, at most 0; "
                                          "this run, at most 1; left after it 2")
        members.submit(wt, exp, "t1", "true", resources={"time": "01:00:00"})
        with self.assertRaisesRegex(CapeError, "would go over the budget.*waiting or running, at most 2; "
                                               "this run, at most 2; left after it -1"):
            members.submit(wt, exp, "t2", "true", resources={"time": "02:00:00"})
        self.assertEqual(len(job_pool.jobs("WHERE rover='r1'")), 2)   # nothing was put in the pool
        members.submit(wt, exp, "t2", "true", resources={"time": "01:00:00"})
        main = members.submit(self.root, self.main_exp, "m", "true", cluster="metered", resources={"time": "09:00:00"})
        self.assertEqual(main["budget"], "")                    # the mainline has no budget

    def test_used_is_what_ended_jobs_cost(self):
        wt, exp = self.rover("r1", "3 CPUh")
        row = members.submit(wt, exp, "t0", "sleep 1", resources={"time": "01:00:00"})
        self.assertTrue(tick_until(lambda: status(row["run_id"])["status"] in interface.ENDED))
        self.assertEqual(status(row["run_id"])["cost"], 0.0)   # about one second at 1 CPUh per hour, rounded
        nxt = members.submit(wt, exp, "t1", "true", resources={"time": "01:00:00"})
        self.assertIn("used 0; waiting or running, at most 0;", nxt["budget"])      # the ended run's worst no longer
        from cape.lab_infra.clusters.drivers import local
        st = local.ended({"started_at": "2026-12-19T10:00:00+08:00", "ended_at": "2026-12-19T11:30:00+08:00",
                          "exit_code": 0})
        self.assertEqual((st.status, st.seconds), ("done", 5400.0))
        d = interface.driver("metered")
        self.assertEqual(d.cost(job_pool.spec_of(status(row["run_id"])), st), (1.5, "CPUh"))

    def start_an_hour_ago(self, wt, exp, trial):
        """A run submitted with a 2 h limit that has been running for an hour."""
        row = members.submit(wt, exp, trial, "sleep 30", resources={"time": "02:00:00"})
        self.assertTrue(tick_until(lambda: status(row["run_id"])["status"] == "running"))
        f = Path(status(row["run_id"])["run_dir"]) / "run_manifest.json"
        self.assertTrue(wait_for(lambda: state.read_json(f).get("attempts")))
        m = state.read_json(f)
        start = dt.datetime.now().astimezone() - dt.timedelta(hours=1)
        m["attempts"][-1]["started_at"] = start.isoformat(timespec="seconds")
        state.write_json(f, m)
        return row["run_id"]

    def test_a_run_cancelled_while_running_costs_what_it_ran(self):
        wt, exp = self.rover("r1", "4 CPUh")
        run = self.start_an_hour_ago(wt, exp, "t0")
        job_pool.cancel(wt, [run])
        for answer in ({"return_value": {}}, {"side_effect": ClusterUnreachable("down")}):
            with mock.patch.object(local.LocalDriver, "jobs", **answer):
                members.tick(wake=False)                       # the cluster does not say: its cost is not known yet
            self.assertIsNone(status(run)["cost"])
        nxt = members.submit(wt, exp, "t1", "true", resources={"time": "00:30:00"})
        self.assertIn("used 0; waiting or running, at most 2;", nxt["budget"])      # so its worst case still counts
        self.assertTrue(tick_until(lambda: status(run)["cost"] is not None))
        r = status(run)
        self.assertEqual((r["status"], r["cost"], r["cost_unit"]), ("cancelled", 1.0, "CPUh"))
        self.assertTrue(tick_until(lambda: status(nxt["run_id"])["status"] == "done"))
        nxt = members.submit(wt, exp, "t2", "true", resources={"time": "00:30:00"})
        self.assertIn("used 1; waiting or running, at most 0;", nxt["budget"])

    def test_a_run_cancelled_before_it_started_costs_nothing(self):
        wt, exp = self.rover("r1", "4 CPUh")
        self.start_an_hour_ago(wt, exp, "t0")                   # holds the rovers' only slot
        waiting = members.submit(wt, exp, "t1", "true", resources={"time": "02:00:00"})
        job_pool.cancel(wt, [waiting["run_id"]])
        nxt = members.submit(wt, exp, "t2", "true", resources={"time": "02:00:00"})
        self.assertIn("used 0; waiting or running, at most 2;", nxt["budget"])

    def test_the_runs_of_an_aborted_rover_cost_what_they_ran(self):
        wt, exp = self.rover("r1", "4 CPUh")
        run = self.start_an_hour_ago(wt, exp, "t0")
        rover.write({"slug": "r1", "project": "demo/toy", "root": str(self.root), "worktree": str(wt),
                     "status": "active", "agent": {"agent": "fake"}, "thread_id": "t"})
        rovers.abort(self.root, "r1", "enough")
        self.assertTrue(tick_until(lambda: status(run)["cost"] is not None))
        self.assertEqual((status(run)["status"], status(run)["cost"]), ("cancelled", 1.0))

    def test_the_free_lane_costs_nothing_and_needs_the_cluster_to_have_one(self):
        wt, exp = self.rover("r1", "1 CPUh")
        row = members.submit(wt, exp, "t0", "true", resources={"time": "09:00:00", "free": True})
        self.assertIn("this run, at most 0;", row["budget"])
        rover_protocol(self.root, "r2", "local", "1 CPUh")
        wt2, exp2 = rover_worktree(self.root, "r2")
        with self.assertRaisesRegex(CapeError, "cluster local has no free lane"):
            members.submit(wt2, exp2, "t0", "true", resources={"free": True})

    def test_the_free_lane_has_its_own_slots(self):
        wt, exp = self.rover("r1", "100 CPUh")                   # metered: 2 paid slots, 2 free slots
        paid = [members.submit(wt, exp, f"p{i}", "sleep 30", resources={"time": "01:00:00"}) for i in range(2)]
        free = [members.submit(wt, exp, f"f{i}", "sleep 30", resources={"free": True}) for i in range(2)]
        members.tick(wake=False)
        started = lambda rows: [status(r["run_id"])["status"] != job_pool.PENDING for r in rows]
        self.assertEqual(started(paid), [True, False])           # each lane keeps its last slot for the mainline
        self.assertEqual(started(free), [True, False])
        main = members.submit(self.root, self.main_exp, "mf", "sleep 30", cluster="metered", resources={"free": True})
        members.tick(wake=False)
        self.assertNotEqual(status(main["run_id"])["status"], job_pool.PENDING)

    def test_a_rover_job_gets_rover_env_from_main(self):
        py = self.root / "exps" / "project.yaml"
        py.write_text(py.read_text() + "rover_env: {TRACKER_MODE: disabled, OUT: rover}\n")
        git(self.root, "commit", "-qam", "rover_env")
        git(self.root, "push", "-q")
        wt, exp = self.rover("r1", "3 CPUh")
        rpy = wt / "exps" / "project.yaml"                       # the rover's own copy says otherwise: not read
        rpy.write_text(rpy.read_text().replace("TRACKER_MODE: disabled", "TRACKER_MODE: online"))
        git(wt, "commit", "-qam", "try to turn it on")
        git(wt, "push", "-q")
        env = job_pool.spec_of(members.submit(wt, exp, "t0", "true", resources={"time": "01:00:00"})).env
        self.assertEqual((env["TRACKER_MODE"], env["OUT"]), ("disabled", "rover"))   # rover_env wins over env
        env = job_pool.spec_of(members.submit(self.root, self.main_exp, "m", "true", cluster="metered")).env
        self.assertEqual(env, {"OUT": "{run_dir}/out.txt"})       # the mainline gets env: only

    def test_a_rover_stays_on_its_cluster(self):
        wt, exp = self.rover("r1", "3 CPUh")
        with self.assertRaisesRegex(CapeError, "runs on cluster metered .* not local"):
            members.submit(wt, exp, "t0", "true", cluster="local")

    def test_budget_in_another_unit_is_refused(self):
        wt, exp = self.rover("r1", "3 SU")
        with self.assertRaisesRegex(CapeError, "is in SU, but cluster metered charges in CPUh"):
            members.submit(wt, exp, "t0", "true")

    def test_the_last_slot_is_the_mainlines(self):
        wt, exp = self.rover("r1", "100 CPUh")
        rows = [members.submit(wt, exp, f"t{i}", "sleep 30", resources={"time": "01:00:00"}) for i in range(3)]
        members.tick(wake=False)
        self.assertEqual([status(r["run_id"])["status"] != job_pool.PENDING for r in rows], [True, False, False])
        main = members.submit(self.root, self.main_exp, "m", "sleep 30", cluster="metered")
        members.tick(wake=False)
        self.assertNotEqual(status(main["run_id"])["status"], job_pool.PENDING)
        self.assertEqual(status(rows[1]["run_id"])["status"], job_pool.PENDING)

    def test_a_protocol_can_lend_the_mainline_slot(self):
        wt, exp = self.rover("r1", "100 CPUh", "use_mainline_slot: true\n")   # metered: 2 paid slots, 2 free
        started = lambda rows: [status(r["run_id"])["status"] != job_pool.PENDING for r in rows]
        paid = [members.submit(wt, exp, f"p{i}", "sleep 30", resources={"time": "01:00:00"}) for i in range(3)]
        free = [members.submit(wt, exp, f"f{i}", "sleep 30", resources={"free": True}) for i in range(2)]
        members.tick(wake=False)
        self.assertEqual(started(paid), [True, True, False])     # both slots of each lane
        self.assertEqual(started(free), [True, True])
        main = members.submit(self.root, self.main_exp, "m", "sleep 30", cluster="metered")
        members.tick(wake=False)
        self.assertEqual(status(main["run_id"])["status"], job_pool.PENDING)   # nothing is preempted: it waits
        self.assertEqual(started(paid), [True, True, False])
        job_pool.cancel(wt, [paid[0]["run_id"]])
        members.tick(wake=False)
        self.assertNotEqual(status(main["run_id"])["status"], job_pool.PENDING)  # a waiting mainline run goes first,
        self.assertEqual(status(paid[2]["run_id"])["status"], job_pool.PENDING)  # though the rover's was earlier

    def test_only_a_lending_protocol_lets_its_rover_borrow(self):
        wt2, exp2 = self.rover("r2", "100 CPUh")
        late = [members.submit(wt2, exp2, f"t{i}", "sleep 30", resources={"time": "01:00:00"}) for i in range(2)]
        members.tick(wake=False)
        self.assertEqual(status(late[1]["run_id"])["status"], job_pool.PENDING)  # r2 keeps to slots - 1
        rover_protocol(self.root, "r1", "metered", "100 CPUh", "use_mainline_slot: true\n")
        wt1, exp1 = rover_worktree(self.root, "r1")
        lent = members.submit(wt1, exp1, "t0", "sleep 30", resources={"time": "01:00:00"})
        members.tick(wake=False)
        self.assertNotEqual(status(lent["run_id"])["status"], job_pool.PENDING)  # r1 takes the last slot
        self.assertEqual(status(late[1]["run_id"])["status"], job_pool.PENDING)  # r2's run, earlier, still waits


class WakeTest(unittest.TestCase):
    def setUp(self):
        self.root, _ = new_project()
        self.slug = "demo"
        rover_protocol(self.root, self.slug, "local", "10 CPUh")
        self.wt = self.root.parent / "proj.rovers" / self.slug
        git(self.root, "worktree", "add", "-q", "-b", f"rover/{self.slug}", str(self.wt))
        self.exp, _ = model.create(self.wt, "probe", "rover question")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-q", "-m", "rover exp")
        git(self.wt, "push", "-q", "-u", "origin", f"rover/{self.slug}")
        self.log = Path(tempfile.mkdtemp()) / "agent.log"
        os.environ["FAKE_AGENT_LOG"] = str(self.log)
        os.environ.pop("FAKE_AGENT_EXIT", None)
        os.environ.pop("FAKE_AGENT_SLEEP", None)
        state.write_json(state.home() / "agents.json", {"fake": {
            "start": [sys.executable, str(HERE / "fake_agent.py"), "start", "{prompt}"],
            "resume": [sys.executable, str(HERE / "fake_agent.py"), "resume", "{thread}", "{prompt}"],
            "thread_id": "jsonl:thread_id"}})
        self.project = "demo/toy"
        rover.write({"slug": self.slug, "project": self.project, "root": str(self.root), "worktree": str(self.wt),
                     "status": "active", "agent": {"agent": "fake"}, "thread_id": "fake-thread",
                     "launched_at": state.now()})

    def calls(self):
        return [json.loads(l) for l in self.log.read_text().splitlines()] if self.log.exists() else []

    def run_job(self, trial, cmd="true"):
        row = members.submit(self.wt, self.exp, trial, cmd)
        self.assertEqual(row["rover"], self.slug)
        self.assertTrue(tick_until(lambda: status(row["run_id"])["status"] in interface.ENDED))
        return row

    def wake_over(self, pred):
        """Wait until the rover's record says so and the wake has let go of its thread. It writes the record first: a tick
        in between rightly starts no wake, and a test ticks only once."""
        self.assertTrue(wait_for(lambda: pred(rover.read(self.project, self.slug) or {})
                                 and not rover.thread_busy(self.project, self.slug)))

    def test_woken_once_with_the_facts(self):
        row = self.run_job("t1", "exit 2")
        members.tick()
        self.assertTrue(wait_for(lambda: len(self.calls()) == 1))
        call = self.calls()[0]
        self.assertEqual(call["argv"][:2], ["resume", "fake-thread"])
        self.assertEqual(Path(call["cwd"]).resolve(), self.wt.resolve())
        self.assertIn(row["run_id"], call["argv"][2])
        self.assertIn("failed (exit 2)", call["argv"][2])
        self.wake_over(lambda rec: rec.get("last_woken_at"))
        members.tick()
        time.sleep(0.5)
        self.assertEqual(len(self.calls()), 1)                       # nothing new: no second wake
        self.assertIn(row["run_id"], rover.wake_log(self.project, self.slug).read_text())

    def test_done_jobs_wait_for_their_batch_failures_do_not(self):
        """A done job is held while its experiment still has jobs waiting or running; the batch arrives
        in one wake. A failure wakes at once and is handed over alone; the held done jobs wait for their batch."""
        fast = members.submit(self.wt, self.exp, "fast", "true")
        slow = members.submit(self.wt, self.exp, "slow", "sleep 1")
        self.assertTrue(tick_until(lambda: status(fast["run_id"])["status"] == "done"))
        self.assertNotIn(status(slow["run_id"])["status"], interface.ENDED)
        self.assertEqual(members.tick()["woken"], [])                  # held: its batch is not over
        self.assertTrue(tick_until(lambda: status(slow["run_id"])["status"] == "done"))
        self.assertEqual(len(members.tick()["woken"]), 1)
        self.assertTrue(wait_for(lambda: len(self.calls()) == 1))
        msg = self.calls()[0]["argv"][2]
        self.assertTrue(fast["run_id"] in msg and slow["run_id"] in msg)   # one wake, the whole batch
        self.wake_over(lambda rec: rec.get("last_woken_at"))

        ok = members.submit(self.wt, self.exp, "ok", "true")
        bad = members.submit(self.wt, self.exp, "bad", "exit 3")
        later = members.submit(self.wt, self.exp, "later", "sleep 30")
        self.assertTrue(tick_until(lambda: status(bad["run_id"])["status"] == "failed"))
        self.assertNotIn(status(later["run_id"])["status"], interface.ENDED)
        self.assertEqual(len(members.tick()["woken"]), 1)              # a failure: at once
        self.assertTrue(wait_for(lambda: len(self.calls()) == 2))
        msg = self.calls()[1]["argv"][2]
        self.assertTrue(bad["run_id"] in msg and ok["run_id"] not in msg and later["run_id"] not in msg)
        self.assertIn(f"Other jobs of the same experiment {self.exp}: ", msg)            # the facts for judging the failure
        self.assertIn("1 done (will reach you when the batch ends)", msg)
        self.assertTrue("1 pending" in msg or "1 running" in msg or "1 queued" in msg, msg)
        self.assertTrue(wait_for(lambda: not rover.thread_busy(self.project, self.slug)))
        job_pool.cancel(self.wt, [later["run_id"]])          # its own cancel is not handed over; the batch is over now
        self.assertEqual(len(members.tick()["woken"]), 1)
        self.assertTrue(wait_for(lambda: len(self.calls()) == 3))
        msg = self.calls()[2]["argv"][2]
        self.assertTrue(ok["run_id"] in msg and bad["run_id"] not in msg and later["run_id"] not in msg)
        self.assertNotIn("Other jobs", msg)                               # the batch is over: nothing still running

    def test_the_leaders_cancel_is_shown_and_handed_the_rovers_own_is_not(self):
        from cape.members.rover import wake
        runs = [members.submit(self.wt, self.exp, t, "sleep 30") for t in ("a", "b", "c")]
        job_pool.cancel(self.root, [runs[1]["run_id"]])                 # the leader, from main
        job_pool.cancel(self.wt, [runs[2]["run_id"]])                   # the rover itself
        self.assertEqual([status(r["run_id"])["detail"] for r in runs[1:]],
                         ["cancelled by the leader with cape cancel", "cancelled by the rover with cape cancel"])
        others = wake.batch_state(job_pool.db(), self.project, self.slug, [{"id": -1, "exp_id": self.exp}])
        self.assertEqual(others[self.exp].get("cancelled (will reach you when the batch ends)"), 1, others)
        self.assertEqual(sum(others[self.exp].values()), 2, others)      # a and b; c is not shown
        job_pool.cancel(self.root, [runs[0]["run_id"]])

    def test_not_woken_while_the_thread_runs(self):
        self.run_job("t1")
        with rover.thread_lock(self.project, self.slug) as got:
            self.assertTrue(got)
            self.assertEqual(members.tick()["woken"], [])
            time.sleep(0.3)
        self.assertEqual(self.calls(), [])
        self.assertEqual(len(members.tick()["woken"]), 1)              # the event waited
        self.assertTrue(wait_for(lambda: len(self.calls()) == 1))

    def test_events_while_running_wait_for_the_next_wake(self):
        os.environ["FAKE_AGENT_SLEEP"] = "1.5"
        a = self.run_job("t1")
        members.tick()
        self.assertTrue(wait_for(lambda: len(self.calls()) == 1))
        b = self.run_job("t2")
        self.assertEqual(members.tick()["woken"], [])                  # first wake still running
        self.wake_over(lambda rec: rec.get("last_woken_at"))
        members.tick()
        self.assertTrue(wait_for(lambda: len(self.calls()) == 2))
        self.assertIn(b["run_id"], self.calls()[1]["argv"][2])
        self.assertNotIn(a["run_id"], self.calls()[1]["argv"][2])

    def test_failed_wake_is_retried_then_stops(self):
        os.environ["FAKE_AGENT_EXIT"] = "1"
        self.run_job("t1")
        for n in range(1, rover.MAX_WAKE_FAILURES + 1):
            members.tick()
            self.wake_over(lambda rec: rec.get("wake_failures") == n)
        self.assertEqual(members.tick()["woken"], [])
        from cape.members.mainline import tower
        self.assertIn("waking failed 3 times", tower.render())

    def test_tower_says_when_the_job_pool_does_not_run_on_its_own(self):
        from cape.members.mainline import tower
        self.assertIn("not running on its own (`cape job-pool tick` never ran)", tower.render())
        from cape.cli import main as cli
        with contextlib.redirect_stdout(io.StringIO()):
            cli(["job-pool", "tick"])                                    # the command launchd runs
        self.assertNotIn("not running on its own", tower.render())
        job_pool.last_tick_file().write_text("2026-01-01T00:00:00+00:00\n")
        self.assertIn("last ran 2026-01-01", tower.render())

    def test_tower_sums_up_the_jobs_of_a_caught_rover(self):
        from cape.members.mainline import tower
        row = self.run_job("t1")
        self.assertIn(row["exp_id"], tower.render())
        rec = rover.read(self.project, self.slug)
        rover.write(dict(rec, status="caught"))
        out = tower.render()
        self.assertNotIn(row["exp_id"], out)
        self.assertIn("1 jobs of rovers already caught, salvaged or aborted", out)
        self.assertIn("Already home: 1 caught", out)

    def test_tower_counts_an_experiments_jobs_in_one_row(self):
        from cape.members.mainline import tower
        self.run_job("t1")
        self.run_job("t2")
        rows = [line.split("│") for line in tower.render().splitlines() if line.startswith(self.exp)]
        self.assertEqual([[c.strip() for c in r][1:] for r in rows], [[self.slug, "local", "2 done"]])

    def test_tower_table_fits_the_terminal_and_loses_nothing(self):
        from cape.members.mainline import tower
        rows = [["rover a-rather-long-name-for-one\ndemo/toy", "landed, waiting for you to review it; see /a/long/path/to/some.log"]]
        lines = tower.table(["WHAT", "WHY"], rows, 40)
        self.assertLessEqual(max(map(len, lines)), 40)
        cells = ["".join(x.split("│")[i] for x in lines[2:] if x.count("│") >= i).replace(" ", "") for i in (0, 1)]
        self.assertEqual(cells, ["".join(c.split()) for c in rows[0]])
        self.assertIn(rows[0][1], "\n".join(tower.table(["WHAT", "WHY"], rows)))      # no width: never folded

    def test_submit_help(self):
        from cape.cli import main as cli
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli(["submit", "-h"]), 0)
        self.assertIn("--commit", out.getvalue())

    def test_tell_wakes_a_free_thread_with_the_words(self):
        self.assertTrue(rovers.tell(self.root, self.slug, "protocol 改到 2.0：预算加到 20 CPUh"))
        self.assertTrue(wait_for(lambda: len(self.calls()) == 1))
        text = self.calls()[0]["argv"][2]
        self.assertIn("[message from the leader, ", text)
        self.assertIn("protocol 改到 2.0：预算加到 20 CPUh", text)
        self.assertNotIn("[cape]", text)                             # no job events: only the message
        self.wake_over(lambda rec: rec.get("last_woken_at"))
        self.assertEqual(state.read_json(rover.inbox(self.project, self.slug)), [])

    def test_a_message_for_a_busy_thread_goes_with_the_next_wake(self):
        row = self.run_job("t1")
        with rover.thread_lock(self.project, self.slug) as got:
            self.assertTrue(got)
            self.assertFalse(rovers.tell(self.root, self.slug, "先停一下 smoke"))
            self.assertEqual(members.tick()["woken"], [])
        self.assertEqual(len(members.tick()["woken"]), 1)
        self.assertTrue(wait_for(lambda: len(self.calls()) == 1))
        text = self.calls()[0]["argv"][2]
        self.assertLess(text.index("先停一下 smoke"), text.index(row["run_id"]))   # the message first, then the jobs

    def test_an_undelivered_message_is_kept(self):
        os.environ["FAKE_AGENT_EXIT"] = "1"
        rovers.tell(self.root, self.slug, "第一条")
        self.wake_over(lambda rec: rec.get("wake_failures") == 1)
        self.assertEqual([n["text"] for n in state.read_json(rover.inbox(self.project, self.slug))], ["第一条"])

    def test_tell_needs_an_active_rover_and_words(self):
        with self.assertRaisesRegex(CapeError, "no message"):
            rovers.tell(self.root, self.slug, " ")
        rover.write({**rover.read(self.project, self.slug), "status": "landed"})
        with self.assertRaisesRegex(CapeError, "only an active rover"):
            rovers.tell(self.root, self.slug, "hi")

    def test_mainline_jobs_wake_no_one(self):
        row = members.submit(self.root, model.all_experiments(self.root)[0]["exp_id"], "t1", "true")
        self.assertIsNone(row["rover"])
        self.assertTrue(tick_until(lambda: status(row["run_id"])["status"] == "done"))
        self.assertEqual(members.tick()["woken"], [])



class ClusterShowTest(unittest.TestCase):
    def test_show_prints_the_clusters_rules(self):
        """The rules for runs sent to a cluster come from `cape cluster show`, for the mainline and a rover alike."""
        import contextlib, io
        from cape import cli
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["cluster", "show", "local"]), 0)
            self.assertEqual(cli.main(["cluster", "show", "metered"]), 0)
        rules = (Path(__file__).parent / "fixtures" / "cluster_instances" / "local" / "RULES.md").read_text()
        for line in rules.splitlines():
            self.assertIn(line.strip(), out.getvalue())
        self.assertIn("rules: none written", out.getvalue())          # metered has no RULES.md

if __name__ == "__main__":
    unittest.main()
