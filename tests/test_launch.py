"""Phase 2 step 3: launch, land, abort, on the toy project with a fake agent."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from cape import members
from cape.members.mainline import rovers
from cape.members.rover import agents
from cape.lab_infra import job_pool
from cape.members import rover
from cape import state
from cape.errors import CapeError
from cape.lab_infra.records import model
from tests.helpers import git
from tests.test_job_pool import tick_until, wait_for
from tests.toy import make_toy

HERE = Path(__file__).resolve().parent
os.environ["CAPE_CLUSTER_INSTANCES"] = str(HERE / "fixtures" / "cluster_instances")
PROJECT = "canaveral/toy"


class LaunchTest(unittest.TestCase):
    def setUp(self):
        os.environ["CAPE_HOME"] = tempfile.mkdtemp(prefix="cape-test-home-")
        self.root = make_toy(tempfile.mkdtemp(prefix="cape-toy-"))
        self.log = Path(tempfile.mkdtemp()) / "agent.log"
        os.environ["FAKE_AGENT_LOG"] = str(self.log)
        for k in ("FAKE_AGENT_EXIT", "FAKE_AGENT_SLEEP", "FAKE_AGENT_EARLY_TID", "FAKE_AGENT_NO_TID", "FAKE_AGENT_TOUCH"):
            os.environ.pop(k, None)
        fake = [sys.executable, str(HERE / "fake_agent.py")]
        state.write_json(state.home() / "agents.json", {"fake": {
            "start": fake + ["start", "{prompt}"], "resume": fake + ["resume", "{thread}", "{prompt}"],
            "thread_id": "jsonl:thread_id", "home_env": "FAKE_HOME", "home_links": [], "skills_dir": "skills"}})

    def calls(self):
        return [json.loads(l) for l in self.log.read_text().splitlines()] if self.log.exists() else []

    def rec(self):
        return rover.read(PROJECT, "fit")

    def needs(self):
        """NEEDS YOU, checked to be the same read with the lock and read-only (peek=True, for monitor/)."""
        from cape.members.mainline import notify
        with_lock, peek = notify.needs(), notify.needs(peek=True)
        self.assertEqual(with_lock, peek)
        return with_lock

    def turn_state(self, want):
        """The turn's state, the same with the lock and with peek=True."""
        rec = self.rec()
        self.assertEqual((rover.turn_state(rec), rover.turn_state(rec, peek=True)), (want, want))

    def launch(self, **kw):
        rec = rovers.launch(self.root, "fit", agent="fake", **kw)
        self.assertTrue(wait_for(lambda: (self.rec() or {}).get("thread_id")
                                 and not (self.rec() or {}).get("turn")
                                 and not rover.thread_busy(PROJECT, "fit")),
                        "the first turn did not finish")
        return rec

    def submit_and_end(self, trial, cmd="true"):
        wt = Path(self.rec()["worktree"])
        exp = [e for e in model.all_experiments(wt) if e.get("rover") == "fit"]
        if not exp:
            exp_id, _ = model.create(wt, "probe", "does it run?")
            git(wt, "add", "-A")
            git(wt, "commit", "-q", "-m", "exp")
            git(wt, "push", "-q")
        else:
            exp_id = exp[0]["exp_id"]
        row = members.submit(wt, exp_id, trial, cmd)
        self.assertTrue(tick_until(lambda: job_pool.jobs("WHERE id=?", (row["id"],))[0]["status"] in ("done", "failed")))
        return exp_id, row

    def test_launch(self):
        rec = self.launch()
        wt = Path(rec["worktree"])
        self.assertEqual(wt, self.root.parent / "toy.rovers" / "fit")
        self.assertEqual(git(wt, "rev-parse", "--abbrev-ref", "HEAD"), "rover/fit")
        self.assertEqual(rec["base_commit"], git(self.root, "rev-parse", "main"))
        files = wt / "rovers" / "fit"
        self.assertIn("Rover fit", (files / "PROCEDURE.md").read_text())
        self.assertNotIn("{{", (files / "PROCEDURE.md").read_text() + (files / "journal.md").read_text())
        self.assertIn("这个回归任务的 val_loss", (files / "report.md").read_text())          # {{goal}}
        self.assertEqual(git(wt, "status", "--porcelain"), "")
        self.assertTrue(git(wt, "branch", "-r", "--contains", "HEAD"))                      # pushed
        self.assertEqual(rec["research_loop"]["name"], "improve_method")                # the default loop
        self.assertEqual(rec["working_files"], ["journal.md", "report.md"])               # every file in templates/
        call = self.calls()[0]
        self.assertEqual(call["argv"][0], "start")
        self.assertIn("rovers/fit/PROCEDURE.md", call["argv"][1])
        self.assertEqual(Path(call["cwd"]).resolve(), wt.resolve())                        # thread made in the worktree
        self.assertEqual(call["home"], str(rover.agent_home(PROJECT, "fit")))              # its own home
        self.assertEqual(call["skills"], ["cape-lab-infra"])                               # exactly the loop's: no mainline skill
        self.assertEqual(call["path0"], str(agents.BIN))
        self.assertEqual(call["cape"], str(agents.BIN / "cape"))
        self.assertFalse(call["stdin_tty"])
        self.assertEqual(self.rec()["thread_id"], "fake-thread")

    def test_improve_method_flies(self):
        self.flies("improve_method")

    def test_meet_spec_flies(self):
        self.flies("meet_spec")

    def flies(self, loop):
        """The loop, named explicitly: launch -> land -> catch."""
        rec = self.launch(research_loop=loop)
        wt = Path(rec["worktree"])
        files = wt / "rovers" / "fit"
        self.assertIn(f"research loop: {loop}", (files / "PROCEDURE.md").read_text())
        exp_id, _ = self.submit_and_end("t1")
        job_pool.collect(wt, exp_id)
        for f in ("journal.md", "report.md"):
            p = files / f
            p.write_text(p.read_text() + "\n写过了。\n")
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", "report")
        git(wt, "push", "-q")
        self.assertEqual(rover.land(wt)["status"], "landed")
        self.assertEqual(rovers.catch(self.root, "fit")["status"], "caught")
        self.assertIn(exp_id, (self.root / "exps" / "INDEX.md").read_text())

    def test_launch_refuses(self):
        with self.assertRaisesRegex(CapeError, "which agent"):
            rovers.launch(self.root, "fit")
        with self.assertRaisesRegex(CapeError, "unknown agent"):
            rovers.launch(self.root, "fit", agent="nope")
        with self.assertRaisesRegex(CapeError, "is not on main"):
            rovers.launch(self.root, "other", agent="fake")
        p = self.root / "rovers" / "bad" / "protocol.md"
        p.parent.mkdir()
        p.write_text((self.root / "rovers" / "fit" / "protocol.md").read_text().replace("slug: fit", "slug: bad")
                     .replace("1 CPUh", "1"))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "bad protocol")
        with self.assertRaisesRegex(CapeError, "budget.cost"):
            rovers.launch(self.root, "bad", agent="fake")
        p.write_text((self.root / "rovers" / "fit" / "protocol.md").read_text().replace("slug: fit", "slug: bad")
                     .replace("1 CPUh", "1 SU").replace("env: system-python", "env: elsewhere"))
        env = self.root / "exps" / "ENV.md"
        env.write_text(env.read_text() + "\n### env: elsewhere\nwhere: elsewhere\nversions: python 3\n"
                       "witness: python3 -V\nexpect: ^Python\nvalidated: 2026-12-18\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "a protocol the cluster cannot serve")
        with self.assertRaisesRegex(CapeError, "(?s)budget.cost is in SU, but cluster local charges in CPUh"
                                               ".*env elsewhere: where is 'elsewhere', not 'local'"):
            rovers.launch(self.root, "bad", agent="fake")
        self.launch()
        with self.assertRaisesRegex(CapeError, "already registered"):
            rovers.launch(self.root, "fit", agent="fake")

    def test_wake_runs_in_the_rover_environment(self):
        self.launch()
        self.submit_and_end("t1", "exit 4")
        members.tick()
        self.assertTrue(wait_for(lambda: len(self.calls()) == 2))
        call = self.calls()[1]
        self.assertEqual(call["argv"][:2], ["resume", "fake-thread"])
        self.assertIn("failed (exit 4)", call["argv"][2])
        self.assertEqual((call["home"], call["cape"]), (str(rover.agent_home(PROJECT, "fit")), str(agents.BIN / "cape")))

    def test_land(self):
        rec = self.launch()
        wt = Path(rec["worktree"])
        exp_id, row = self.submit_and_end("t1")
        with self.assertRaises(CapeError) as cm:
            rover.land(wt)
        for f in ("journal.md", "report.md"):                                             # loop's files, not cape's
            self.assertIn(f"rovers/fit/{f} is still as launch wrote it", str(cm.exception))
        self.assertIn("not collected", str(cm.exception))
        for f in ("journal.md", "report.md"):
            p = wt / "rovers" / "fit" / f
            p.write_text(p.read_text() + "\n写过了。\n")
        job_pool.collect(wt, exp_id)
        with self.assertRaisesRegex(CapeError, "uncommitted"):
            rover.land(wt)
        git(wt, "add", "-u")
        git(wt, "commit", "-q", "-m", "tracked only")
        (wt / "exps" / "INDEX.md").write_text("generated\n")                             # untracked counts too
        with self.assertRaisesRegex(CapeError, "untracked files.*INDEX.md"):
            rover.land(wt)
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", "report")
        with self.assertRaisesRegex(CapeError, "not pushed"):
            rover.land(wt)
        git(wt, "push", "-q")
        self.assertEqual(rover.land(wt)["status"], "landed")                              # slug from the branch
        with self.assertRaisesRegex(CapeError, "landed"):
            members.submit(wt, exp_id, "t2", "true")
        self.assertEqual(members.tick()["woken"], [])                                        # landed: never woken
        from cape.members.mainline import tower
        self.assertIn("landed, waiting for you", tower.render())

    def test_abort(self):
        self.launch()
        wt = Path(self.rec()["worktree"])
        exp_id, _ = model.create(wt, "probe", "q")
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", "exp")
        git(wt, "push", "-q")
        rows = [members.submit(wt, exp_id, f"s{i}", "sleep 30") for i in range(3)]          # 2 slots: 1 runs (the last is the mainline's)
        members.tick(wake=False)
        with self.assertRaisesRegex(CapeError, "say why"):
            rovers.abort(self.root, "fit", " ")
        rec = rovers.abort(self.root, "fit", "wrong direction")
        self.assertEqual((rec["status"], len(rec["cancelled"])), ("aborted", 3))
        self.assertEqual({j["status"] for j in job_pool.jobs()}, {"cancelled"})
        run_dirs = [j["run_dir"] for j in job_pool.jobs() if j["run_dir"]]
        self.assertTrue(wait_for(lambda: all(not agents_alive(d) for d in run_dirs)))
        self.assertEqual(members.tick()["woken"], [])
        self.assertTrue(wt.exists())                                                      # left for you

    def test_mainline_commands_refused_for_a_rover(self):
        import contextlib, io
        from cape import cli
        self.launch()
        wt = str(self.rec()["worktree"])

        def run(*argv):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = cli.main(list(argv))
                except SystemExit as e:
                    code = e.code
            return code, out.getvalue(), err.getvalue()

        for argv in (["launch", "other"], ["tell", "fit", "hi"], ["abort", "fit", "--reason", "x"], ["catch", "fit"],
                     ["salvage", "fit"], ["init"], ["job-pool", "tick"]):
            code, _, err = run(*argv, "-C", wt)
            self.assertEqual(code, 1, argv)
            self.assertIn("is the mainline's: refused for rover fit", err)
        for argv in (["archive", "--exp", "x", "--reason", "y"], ["clean", "--exp", "x"], ["unarchive", "--exp", "x"]):
            code, _, err = run("exps", "-C", wt, *argv)
            self.assertEqual(code, 1, argv)
            self.assertIn("is the mainline's: refused for rover fit", err)
        # the agent's environment says it is a rover even outside its worktree
        os.environ["CAPE_ROVER"] = "fit"
        try:
            code, _, err = run("tell", "fit", "hi", "-C", str(self.root))
            self.assertIn("refused for rover fit", err)
        finally:
            del os.environ["CAPE_ROVER"]
        self.assertEqual(agents.environment(self.rec())["CAPE_ROVER"], "fit")
        # read-only views and the rover's own commands stay open
        self.assertEqual(run("tower")[0], 0)
        self.assertEqual(run("inspect", "fit", "-C", wt)[0], 0)
        self.assertEqual(run("exps", "-C", wt, "list")[0], 0)
        # and from main the mainline's commands work
        self.assertEqual(run("tell", "fit", "hello", "-C", str(self.root))[0], 0)

    def test_jobs_in_a_rover_worktree_shows_its_own(self):
        import contextlib, io
        from cape import cli
        self.launch()
        wt = Path(self.rec()["worktree"])
        rover_exp, _ = self.submit_and_end("a")
        exp_id, _ = model.create(self.root, "main-probe", "q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "exp")
        git(self.root, "push", "-q")
        members.submit(self.root, exp_id, "m", "sleep 30")
        with self.assertRaisesRegex(CapeError, "account"):
            job_pool.submit(wt, rover_exp, "x", "true")    # a rover's run needs its account
        try:
            for cwd, mine, other in ((wt, "fit", "main-probe"), (self.root, "fit", "main-probe")):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(cli.main(["jobs", "-C", str(cwd)]), 0)
                text = out.getvalue()
                self.assertIn("SLOTS", text)
                if cwd == wt:
                    self.assertIn("JOBS of fit", text)
                    self.assertNotIn(other, text)
                else:
                    self.assertIn(other, text)
                    self.assertIn("mainline", text)
        finally:
            job_pool.cancel(self.root, [j["run_id"] for j in job_pool.jobs("WHERE rover IS NULL")])

    def test_abort_blocks_submit_and_salvage_waits_for_turn(self):
        import contextlib, io, threading
        from cape import cli
        self.launch()
        wt = Path(self.rec()["worktree"])
        exp_id, _ = model.create(wt, "probe", "q")
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", "exp")
        git(wt, "push", "-q")

        started, release = threading.Event(), threading.Event()
        committed = threading.Event()

        def running_turn():
            with rover.thread_lock(PROJECT, "fit") as got:
                self.assertTrue(got)
                started.set()
                release.wait(5)
                p = wt / "rovers" / "fit" / "journal.md"
                p.write_text(p.read_text() + "\n收尾记录。\n")
                git(wt, "add", "-A")
                git(wt, "commit", "-q", "-m", "final journal")
                committed.set()

        t = threading.Thread(target=running_turn)
        t.start()
        self.assertTrue(started.wait(5))
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli.main(["abort", "fit", "-C", str(self.root), "--reason", "stop now"]), 0)
            self.assertIn("its current turn is still running", out.getvalue())
            with self.assertRaisesRegex(CapeError, "the leader called it back; commit your records and stop"):
                members.submit(wt, exp_id, "late", "true")
            self.assertEqual(job_pool.jobs("WHERE rover='fit'"), [])

            # salvage waits for the running turn to finish instead of racing its uncommitted files
            salvaged = {}
            def do_salvage():
                salvaged["rec"] = rovers.salvage(self.root, "fit")
            st = threading.Thread(target=do_salvage)
            st.start()
            time.sleep(0.2)
            self.assertTrue(st.is_alive())
            release.set()
            st.join(10)
            self.assertFalse(st.is_alive())
            self.assertTrue(committed.is_set())
            self.assertEqual(salvaged["rec"]["status"], "salvaged")
            self.assertIn("收尾记录", (self.root / "rovers" / "fit" / "journal.md").read_text())
        finally:
            release.set()
            t.join(5)

    def test_landed_rover_cannot_submit(self):
        self.launch()
        wt = Path(self.rec()["worktree"])
        exp_id, _ = model.create(wt, "probe", "q")
        for f in ("journal.md", "report.md"):
            p = wt / "rovers" / "fit" / f
            p.write_text(p.read_text() + "\n写过了。\n")
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", "done")
        git(wt, "push", "-q")
        self.assertEqual(rover.land(wt)["status"], "landed")
        with self.assertRaisesRegex(CapeError, "landed"):
            members.submit(wt, exp_id, "after-land", "true")

    def test_first_turn_error_even_with_thread_id_needs_you_immediately(self):
        from cape.members.mainline import notify, tower
        sent = []
        orig_deliver = notify.deliver
        notify.deliver = lambda cfg, text: sent.append(text)
        try:
            job_pool.mark_scheduled_tick()
            state.write_json(state.home() / "notify.json", {"sender": "feishu", "secrets": "/nonexistent.json"})
            notify.run()                                                               # baseline
            os.environ["FAKE_AGENT_EXIT"] = "1"                                        # prints thread_id, then exits 1
            rovers.launch(self.root, "fit", agent="fake")
            self.assertTrue(wait_for(lambda: (self.rec() or {}).get("last_wake_error")))
            self.assertTrue(wait_for(lambda: not rover.thread_busy(PROJECT, "fit")))
            keys = [n["key"] for n in self.needs()]
            self.assertTrue(any(":fit:launch-failed:" in k for k in keys), keys)
            self.assertIn("failed to launch", tower.render())
            notify.run()
            self.assertEqual(len(sent), 1)
            self.assertIn("failed to launch", sent[0])
            self.assertEqual(members.tick()["woken"], [])
        finally:
            notify.deliver = orig_deliver

    def test_relaunch_after_failed_launch_abort_or_salvage_without_work(self):
        # 1) failed first turn -> update protocol on main -> relaunch picks up new protocol
        os.environ["FAKE_AGENT_EXIT"] = "1"
        rovers.launch(self.root, "fit", agent="fake")
        self.assertTrue(wait_for(lambda: (self.rec() or {}).get("last_wake_error")))
        self.assertTrue(wait_for(lambda: not rover.thread_busy(PROJECT, "fit")))

        p = self.root / "rovers" / "fit" / "protocol.md"
        p.write_text(p.read_text().replace('version: "1.0"', 'version: "2.0"'))
        git(self.root, "commit", "-qam", "protocol 2.0")
        git(self.root, "push", "-q")

        os.environ.pop("FAKE_AGENT_EXIT", None)
        rec = self.launch()
        self.assertEqual(rec["protocol_version"], "2.0")
        self.assertTrue(wait_for(lambda: not rover.thread_busy(PROJECT, "fit")))
        self.assertIsNone(self.rec().get("last_wake_error"))

        # 2) abort with no work -> relaunch succeeds
        rovers.abort(self.root, "fit", "retry")
        rec = self.launch()
        self.assertEqual(rec["status"], rover.ACTIVE)
        self.assertTrue(wait_for(lambda: not rover.thread_busy(PROJECT, "fit")))

        # 3) abort + salvage with no work -> relaunch succeeds
        rovers.abort(self.root, "fit", "salvage empty")
        rovers.salvage(self.root, "fit")
        rec = self.launch()
        self.assertEqual(rec["status"], rover.ACTIVE)
        self.assertTrue(wait_for(lambda: not rover.thread_busy(PROJECT, "fit")))

    def test_relaunch_refuses_when_rover_has_work(self):
        # A) uncommitted/untracked file in worktree
        os.environ["FAKE_AGENT_EXIT"] = "1"
        rovers.launch(self.root, "fit", agent="fake")
        self.assertTrue(wait_for(lambda: (self.rec() or {}).get("last_wake_error")))
        self.assertTrue(wait_for(lambda: not rover.thread_busy(PROJECT, "fit")))
        wt = Path(self.rec()["worktree"])
        (wt / "notes.tmp").write_text("work in progress\n")
        os.environ.pop("FAKE_AGENT_EXIT", None)
        with self.assertRaisesRegex(CapeError, "uncommitted"):
            rovers.launch(self.root, "fit", agent="fake")
        self.assertTrue((wt / "notes.tmp").exists())                                   # nothing wiped

        # B) new commit on branch (after abort)
        git(wt, "add", "notes.tmp")
        git(wt, "commit", "-q", "-m", "wip")
        rovers.abort(self.root, "fit", "stop")
        with self.assertRaisesRegex(CapeError, "commit"):
            rovers.launch(self.root, "fit", agent="fake")
        self.assertTrue(wt.exists())

        # C) submitted job (even if branch has no new commits)
        git(wt, "reset", "--hard", "-q", self.rec()["launch_commit"])
        con = job_pool.db()
        con.execute("INSERT INTO jobs (project, root, checkout, rover, exp_id, trial, run_id, cluster, spec, status, submitted_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (PROJECT, str(self.root), str(wt), "fit", "e1", "t1", "r1", "local", "{}", "done", state.now()))
        con.commit()
        with self.assertRaisesRegex(CapeError, "job"):
            rovers.launch(self.root, "fit", agent="fake")
        self.assertTrue(wt.exists())

    def land_now(self):
        wt = Path(self.rec()["worktree"])
        for f in ("journal.md", "report.md"):
            p = wt / "rovers" / "fit" / f
            p.write_text(p.read_text() + "\n写过了。\n")
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", "report")
        git(wt, "push", "-q")
        self.assertEqual(rover.land(wt)["status"], "landed")
        return wt

    def test_extend_a_landed_rover(self):
        """landed -> extend (more budget on main's protocol, a message) -> woken on its thread -> submits -> lands again."""
        self.launch()
        exp_id, _ = self.submit_and_end("t1")
        wt = Path(self.rec()["worktree"])
        job_pool.collect(wt, exp_id)
        first_landing = self.land_now()
        landed_commit = self.rec()["landed_commit"]
        with self.assertRaisesRegex(CapeError, "not newer than 1.0 .when it set out.: write the extension"):
            rovers.extend(self.root, "fit")
        p = self.root / "rovers" / "fit" / "protocol.md"                  # the extension, written on main
        p.write_text(p.read_text().replace("1 CPUh", "3 CPUh").replace("version: \"1.0\"", "version: \"2.0\"")
                     + "\n## 延长任务 1（2026-12-26）\n\n- **这次要回答什么**：t1 在两个新 seed 上是否成立\n")
        git(self.root, "commit", "-qam", "fit: more budget")
        git(self.root, "push", "-q")
        calls = len(self.calls())
        rec = rovers.extend(self.root, "fit", "再用两个 seed 复核一下 t1")
        self.assertEqual((rec["status"], rec["protocol_version"], rec["budget"]), ("active", "2.0", "3 CPUh"))
        self.assertEqual(rec["extensions"][0]["landed_commit"], landed_commit)
        self.assertTrue(wait_for(lambda: len(self.calls()) == calls + 1 and not rover.thread_busy(PROJECT, "fit")))
        call = self.calls()[-1]
        self.assertEqual(call["argv"][:2], ["resume", "fake-thread"])                  # the same thread
        self.assertIn("The leader extended your mission", call["argv"][2])
        self.assertIn("First reread rovers/fit/PROCEDURE.md (your research loop): it says where your records go",
                      call["argv"][2])                                             # its loop, after a long gap
        self.assertNotIn("journal.md", call["argv"][2])                         # cape names no loop's files
        self.assertIn("Continue with the extended mission added to the protocol; when done, run cape land", call["argv"][2])
        self.assertIn("from version 1.0 to 2.0. The change, word for word", call["argv"][2])         # the diff, word for word
        self.assertIn('+budget: {cost: "3 CPUh"', call["argv"][2])
        self.assertIn("+## 延长任务 1（2026-12-26）", call["argv"][2])
        self.assertIn("再用两个 seed 复核一下 t1", call["argv"][2])
        self.assertEqual(state.read_json(rover.inbox(PROJECT, "fit"), []), [])          # delivered
        self.assertFalse([n for n in self.needs() if "landed" in n.get("text", "")])
        with self.assertRaisesRegex(CapeError, "only a landed rover"):
            rovers.extend(self.root, "fit", "again")
        self.submit_and_end("t2")                                             # it can submit again
        job_pool.collect(first_landing, exp_id)
        self.land_now()
        with self.assertRaisesRegex(CapeError, "not newer than 2.0 .when it was last extended."):
            rovers.extend(self.root, "fit")                                   # a second extension needs its own version
        p.write_text(p.read_text().replace("version: \"2.0\"", "version: \"2.1\"") + "\n## 延长任务 2（2026-12-27）\n")
        git(self.root, "commit", "-qam", "fit: extension 2")
        git(self.root, "push", "-q")
        calls = len(self.calls())
        rovers.extend(self.root, "fit")                                       # no message: the protocol says it
        self.assertTrue(wait_for(lambda: len(self.calls()) == calls + 1 and not rover.thread_busy(PROJECT, "fit")))
        text = self.calls()[-1]["argv"][2]
        self.assertIn("extension 2", text)
        self.assertIn("+## 延长任务 2", text)
        self.assertNotIn("+## 延长任务 1", text)                                # only what changed since extension 1
        self.assertNotIn("[message from the leader", text)
        self.land_now()
        f = rovers.inspect(self.root, "fit")
        self.assertEqual([x["protocol_version"] for x in f["extensions"]], ["2.0", "2.1"])
        self.assertEqual(rovers.catch(self.root, "fit")["status"], "caught")
        with self.assertRaisesRegex(CapeError, "worktree is gone"):
            rovers.extend(self.root, "fit", "one more")

    def test_tell_queues_during_first_turn_and_delivers_on_next_tick(self):
        os.environ["FAKE_AGENT_SLEEP"] = "1.0"
        rovers.launch(self.root, "fit", agent="fake")
        self.assertTrue(wait_for(lambda: rover.thread_busy(PROJECT, "fit")))
        self.assertIsNone(self.rec().get("thread_id"))
        self.assertFalse(rovers.tell(self.root, "fit", "第一轮结束请先看新版 protocol"))
        self.assertEqual(members.tick()["woken"], [])
        self.assertTrue(wait_for(lambda: (self.rec() or {}).get("thread_id")
                                 and not rover.thread_busy(PROJECT, "fit")))
        os.environ.pop("FAKE_AGENT_SLEEP", None)
        self.assertEqual(len(members.tick()["woken"]), 1)
        self.assertTrue(wait_for(lambda: len(self.calls()) == 2))
        self.assertEqual(self.calls()[1]["argv"][:2], ["resume", "fake-thread"])
        self.assertIn("第一轮结束请先看新版 protocol", self.calls()[1]["argv"][2])

    def test_tell_refuses_launch_failed_rover_and_hints_relaunch(self):
        os.environ["FAKE_AGENT_EXIT"] = "1"
        rovers.launch(self.root, "fit", agent="fake")
        self.assertTrue(wait_for(lambda: (self.rec() or {}).get("last_wake_error")
                                 and not rover.thread_busy(PROJECT, "fit")))
        with self.assertRaisesRegex(CapeError, "failed to launch.*cape launch fit"):
            rovers.tell(self.root, "fit", "hello")

    def _spawn_cmd(self, op: str):
        import subprocess
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join([str(HERE.parent)] + [p for p in [env.get("PYTHONPATH")] if p])
        return subprocess.Popen([sys.executable, "-m", "cape", op, PROJECT, "fit"], env=env, cwd=str(HERE.parent),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def test_first_turn_error_with_work_resumes_via_tell(self):
        from cape.members.mainline import notify, tower
        job_pool.mark_scheduled_tick()
        os.environ["FAKE_AGENT_TOUCH"] = "wip.txt"
        os.environ["FAKE_AGENT_EXIT"] = "1"
        rovers.launch(self.root, "fit", agent="fake")
        self.assertTrue(wait_for(lambda: (self.rec() or {}).get("last_wake_error")
                                 and not rover.thread_busy(PROJECT, "fit")))
        self.assertIn("cape tell fit", tower.render())
        self.assertTrue(any(":fit:launch-failed:" in n["key"] for n in self.needs()))
        with self.assertRaisesRegex(CapeError, "uncommitted"):
            rovers.launch(self.root, "fit", agent="fake")
        self.assertEqual(members.tick()["woken"], [])

        os.environ.pop("FAKE_AGENT_EXIT", None)
        os.environ.pop("FAKE_AGENT_TOUCH", None)
        self.assertTrue(rovers.tell(self.root, "fit", "额度充好了，继续"))
        self.assertTrue(wait_for(lambda: len(self.calls()) == 2 and not rover.thread_busy(PROJECT, "fit")))
        call = self.calls()[1]
        self.assertEqual(call["argv"][:2], ["resume", "fake-thread"])
        self.assertIn("interrupted", call["argv"][2])
        self.assertIn("journal.md", call["argv"][2])
        self.assertIn("git status", call["argv"][2])
        self.assertIn("额度充好了，继续", call["argv"][2])
        rec = self.rec()
        self.assertFalse(rover.launch_failed(rec))
        self.assertIsNone(rec.get("turn"))
        self.assertEqual(self.needs(), [])
        # normal auto-waking is restored
        wt = Path(rec["worktree"])
        (wt / "wip.txt").unlink()
        self.submit_and_end("t1", "exit 2")
        self.assertEqual(len(members.tick()["woken"]), 1)
        self.assertTrue(wait_for(lambda: len(self.calls()) == 3))

    def test_first_turn_error_with_work_and_no_thread_id_refuses_tell(self):
        from cape.members.mainline import notify, tower
        job_pool.mark_scheduled_tick()
        os.environ["FAKE_AGENT_TOUCH"] = "wip.txt"
        os.environ["FAKE_AGENT_NO_TID"] = "1"
        os.environ["FAKE_AGENT_EXIT"] = "1"
        rovers.launch(self.root, "fit", agent="fake")
        self.assertTrue(wait_for(lambda: (self.rec() or {}).get("last_wake_error")
                                 and not rover.thread_busy(PROJECT, "fit")))
        self.assertIsNone(self.rec().get("thread_id"))
        self.assertIn("salvage", tower.render())
        self.assertTrue(any(":fit:launch-failed:" in n["key"] for n in self.needs()))
        with self.assertRaisesRegex(CapeError, "(?s)abort.*salvage"):
            rovers.tell(self.root, "fit", "继续")
        with self.assertRaisesRegex(CapeError, "uncommitted"):
            rovers.launch(self.root, "fit", agent="fake")

    def test_first_turn_killed_while_agent_alive_blocks_then_resumes(self):
        import signal
        from cape.members.mainline import notify, tower
        job_pool.mark_scheduled_tick()
        rovers.launch(self.root, "fit", agent="fake", start_agent=False)
        os.environ["FAKE_AGENT_EARLY_TID"] = "1"
        os.environ["FAKE_AGENT_TOUCH"] = "wip.txt"
        os.environ["FAKE_AGENT_SLEEP"] = "30"
        wrapper = self._spawn_cmd("_start")
        agent_pid = None
        try:
            self.assertTrue(wait_for(lambda: ((self.rec() or {}).get("turn") or {}).get("pid")
                                     and (self.rec() or {}).get("thread_id") == "fake-thread"))
            agent_pid = self.rec()["turn"]["pid"]
            self.assertEqual(self.rec()["turn"]["holder_pid"], wrapper.pid)
            self.turn_state("running")
            os.kill(wrapper.pid, signal.SIGKILL)
            wrapper.wait(5)
            self.assertFalse(rover.thread_busy(PROJECT, "fit"))
            self.assertTrue(rover.agent_alive(self.rec()))
            self.turn_state("orphaned")
            self.assertEqual(members.tick()["woken"], [])
            self.assertTrue(any(":fit:agent-orphaned:" in n["key"] for n in self.needs()), self.needs())
            with self.assertRaisesRegex(CapeError, "still running"):
                rovers.tell(self.root, "fit", "继续")
            with self.assertRaisesRegex(CapeError, "still running"):
                rovers.launch(self.root, "fit", agent="fake")
        finally:
            if agent_pid:
                try:
                    os.kill(agent_pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            if wrapper.poll() is None:
                wrapper.kill()
                wrapper.wait(5)

        self.assertTrue(wait_for(lambda: not rover.agent_alive(self.rec())))
        self.turn_state("interrupted")
        self.assertTrue(any(":fit:launch-failed:" in n["key"] for n in self.needs()), self.needs())
        self.assertIn("cape tell fit", tower.render())
        self.assertEqual(members.tick()["woken"], [])

        for k in ("FAKE_AGENT_SLEEP", "FAKE_AGENT_EARLY_TID", "FAKE_AGENT_TOUCH"):
            os.environ.pop(k, None)
        self.assertTrue(rovers.tell(self.root, "fit", "重启好了，继续"))
        self.assertTrue(wait_for(lambda: len(self.calls()) == 2 and not rover.thread_busy(PROJECT, "fit")))
        self.assertEqual(self.calls()[1]["argv"][:2], ["resume", "fake-thread"])
        self.assertIn("interrupted", self.calls()[1]["argv"][2])
        self.assertIn("重启好了，继续", self.calls()[1]["argv"][2])
        self.assertIsNone(self.rec().get("turn"))
        self.assertEqual(self.needs(), [])

    def test_subsequent_turn_killed_keeps_jobs_and_notes_and_blocks_while_agent_alive(self):
        import signal
        from cape.members.mainline import notify, tower
        job_pool.mark_scheduled_tick()
        self.launch()
        self.assertTrue(wait_for(lambda: not rover.thread_busy(PROJECT, "fit")))
        _, row = self.submit_and_end("t1", "exit 3")
        with state.lock():
            state.write_json(rover.inbox(PROJECT, "fit"), [{"at": state.now(), "text": "先看报错日志"}])

        os.environ["FAKE_AGENT_SLEEP"] = "30"
        wrapper = self._spawn_cmd("_wake")
        agent_pid = None
        try:
            self.assertTrue(wait_for(lambda: ((self.rec() or {}).get("turn") or {}).get("pid")))
            agent_pid = self.rec()["turn"]["pid"]
            self.turn_state("running")
            os.kill(wrapper.pid, signal.SIGKILL)
            wrapper.wait(5)
            self.assertFalse(rover.thread_busy(PROJECT, "fit"))
            self.assertTrue(rover.agent_alive(self.rec()))
            self.turn_state("orphaned")
            self.assertTrue(any(":fit:agent-orphaned:" in n["key"] for n in self.needs()), self.needs())
            self.assertEqual(members.tick()["woken"], [])
            with self.assertRaisesRegex(CapeError, "still running"):
                rovers.tell(self.root, "fit", "继续")
        finally:
            if agent_pid:
                try:
                    os.kill(agent_pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            if wrapper.poll() is None:
                wrapper.kill()
                wrapper.wait(5)

        self.assertTrue(wait_for(lambda: not rover.agent_alive(self.rec())))
        self.turn_state("interrupted")
        # job result and leader note were NOT lost!
        self.assertIsNone(job_pool.jobs("WHERE id=?", (row["id"],))[0]["woken_at"])
        self.assertEqual([n["text"] for n in state.read_json(rover.inbox(PROJECT, "fit"))], ["先看报错日志"])
        # NEEDS YOU immediately, no auto-wake
        self.assertTrue(any(":fit:turn-interrupted:" in n["key"] for n in self.needs()), self.needs())
        self.assertIn("cape tell fit", tower.render())
        self.assertEqual(members.tick()["woken"], [])

        os.environ.pop("FAKE_AGENT_SLEEP", None)
        self.assertTrue(rovers.tell(self.root, "fit", "进程恢复了，继续"))
        self.assertTrue(wait_for(lambda: len(self.calls()) == 3 and not rover.thread_busy(PROJECT, "fit")))
        msg = self.calls()[2]["argv"][2]
        self.assertIn("interrupted", msg)
        self.assertIn("先看报错日志", msg)
        self.assertIn("进程恢复了，继续", msg)
        self.assertIn(row["run_id"], msg)
        self.assertIsNotNone(job_pool.jobs("WHERE id=?", (row["id"],))[0]["woken_at"])
        self.assertEqual(state.read_json(rover.inbox(PROJECT, "fit")), [])
        self.assertIsNone(self.rec().get("turn"))
        self.assertEqual(self.needs(), [])

    def test_a_turn_just_written_is_spawning_also_read_only(self):
        rovers.launch(self.root, "fit", agent="fake", start_agent=False)
        rover.patch(PROJECT, "fit", turn={"kind": "start", "started_at": state.now(), "pid": None,
                                          "pid_started": None})        # as launch writes it, before cape's process
        self.turn_state("spawning")
        rover.patch(PROJECT, "fit", turn=None)

    def test_mid_turn_write_does_not_clobber_abort_and_pid_reuse_detected(self):
        os.environ["FAKE_AGENT_SLEEP"] = "0.8"
        rovers.launch(self.root, "fit", agent="fake")
        self.assertTrue(wait_for(lambda: rover.thread_busy(PROJECT, "fit")))
        rovers.abort(self.root, "fit", "stop mid-turn")
        self.assertTrue(wait_for(lambda: not rover.thread_busy(PROJECT, "fit")))
        rec = self.rec()
        self.assertEqual(rec["status"], "aborted")
        self.assertEqual(rec["thread_id"], "fake-thread")
        self.assertIsNone(rec.get("turn"))
        # PID reuse check: mismatched or missing start time means NOT alive
        fake_rec = dict(rec, turn={"kind": "wake", "started_at": state.now(),
                                   "pid": os.getpid(), "pid_started": "Mon Jan  1 00:00:00 2020"})
        self.assertFalse(rover.agent_alive(fake_rec))
        self.assertFalse(rover.agent_alive(dict(rec, turn={"kind": "wake", "started_at": state.now(),
                                                           "pid": os.getpid(), "pid_started": None})))


class CatchTest(unittest.TestCase):
    """Phase 4 step 2: inspect, catch, salvage, on the toy project with a fake agent."""
    setUp = LaunchTest.setUp
    rec = LaunchTest.rec
    launch = LaunchTest.launch

    def work(self):
        """The rover's work: one experiment, train.py (in scope) and README.md (outside it) changed, files filled."""
        self.launch()
        wt = Path(self.rec()["worktree"])
        exp_id, _ = model.create(wt, "probe", "q")
        (wt / "train.py").write_text((wt / "train.py").read_text() + "\n# rover change\n")
        (wt / "README.md").write_text("rover touched this\n")
        for f in ("journal.md", "report.md"):
            p = wt / "rovers" / "fit" / f
            p.write_text(p.read_text() + "\n写过了。\n")
        model.write_index(wt)
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", f"{exp_id}: work")
        git(wt, "push", "-q")
        return wt, exp_id

    def test_land_lists_what_git_ignores(self):
        wt, _ = self.work()
        (wt / ".gitignore").write_text("local_*.py\ndata/\n__pycache__/\n")
        git(wt, "add", ".gitignore")
        git(wt, "commit", "-q", "-m", "ignore")
        git(wt, "push", "-q")
        (wt / "local_eval.py").write_text("x")
        (wt / "data").mkdir()
        (wt / "data" / "set.csv").write_text("1")
        (wt / "__pycache__").mkdir()
        (wt / "__pycache__" / "a.pyc").write_text("x")
        rec = rover.land(wt)
        self.assertEqual(rec["ignored"], {"code": ["local_eval.py"], "other": ["data/set.csv"]})
        self.assertEqual(rovers.inspect(self.root, "fit")["ignored"], rec["ignored"])

    def test_inspect_then_catch(self):
        wt, exp_id = self.work()
        f = rovers.inspect(self.root, "fit")
        self.assertEqual(f["outside_scope"], ["README.md"])
        import contextlib, io
        from cape import cli
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["inspect", "fit", "-C", str(self.root)]), 0)
        self.assertIn("OUTSIDE SCOPE", out.getvalue())
        self.assertEqual(sorted(f["code"]), ["README.md", "train.py"])
        self.assertEqual([e["exp_id"] for e in f["experiments"]], [exp_id])
        with self.assertRaisesRegex(CapeError, "only a landed rover"):
            rovers.catch(self.root, "fit")
        rover.land(wt)
        main_exp, _ = model.create(self.root, "meanwhile", "main moved on")              # INDEX changes on both sides
        model.write_index(self.root)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "main moved")
        with self.assertRaisesRegex(CapeError, "(?s)not confirmed.*README.md"):
            rovers.catch(self.root, "fit")
        self.assertEqual(git(self.root, "status", "--porcelain"), "")                    # nothing happened
        rec = rovers.catch(self.root, "fit", ["README.md"])
        self.assertEqual((rec["status"], rec["left"]), ("caught", []))
        self.assertIn("rover change", (self.root / "train.py").read_text())
        index = (self.root / "exps" / "INDEX.md").read_text()
        self.assertIn(exp_id, index)
        self.assertIn(main_exp, index)
        self.assertEqual(model.check(self.root)[0], [])
        self.assertFalse(wt.exists())
        self.assertFalse(git(self.root, "branch", "--list", "rover/fit"))
        self.assertFalse(git(self.root, "ls-remote", "--heads", "origin", "rover/fit"))          # gone on origin too
        self.assertEqual(git(self.root, "rev-parse", "main"), git(self.root, "rev-parse", "origin/main"))  # pushed
        f = rovers.inspect(self.root, "fit")                     # caught: no branch, no worktree, still readable
        self.assertEqual((f["status"], sorted(f["code"]), [e["exp_id"] for e in f["experiments"]]),
                         ("caught", ["README.md", "train.py"], [exp_id]))

    def test_catch_after_merging_main_does_not_flag_mains_files(self):
        self.launch()
        wt = Path(self.rec()["worktree"])
        (wt / "train.py").write_text("# rover version\n" + (wt / "train.py").read_text())
        for f in ("journal.md", "report.md"):
            p = wt / "rovers" / "fit" / f
            p.write_text(p.read_text() + "\n写过了。\n")
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", "rover change")
        git(wt, "push", "-q")
        rover.land(wt)

        # main moves on: conflicts with train.py and adds a file outside the rover's scope
        (self.root / "train.py").write_text("# main version\n" + (self.root / "train.py").read_text())
        (self.root / "other.py").write_text("# someone else's file on main\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "main moved")
        git(self.root, "push", "-q")

        with self.assertRaisesRegex(CapeError, "merge conflicts in: train.py"):
            rovers.catch(self.root, "fit")

        # follow cape's hint: merge main into the rover's branch, resolve train.py, commit, push
        git(wt, "fetch", "-q", "origin")
        import subprocess
        subprocess.run(["git", "merge", "--no-edit", "origin/main"], cwd=wt, capture_output=True)
        (wt / "train.py").write_text("# combined\n")
        git(wt, "add", "train.py")
        git(wt, "commit", "-q", "-m", "merge main")
        git(wt, "push", "-q")

        before = rovers.inspect(self.root, "fit")
        self.assertEqual(before["code"], ["train.py"])
        self.assertEqual(before["outside_scope"], [])
        rec = rovers.catch(self.root, "fit")
        self.assertEqual(rec["status"], "caught")
        after = rovers.inspect(self.root, "fit")
        self.assertEqual((after["status"], after["code"]), ("caught", ["train.py"]))

    def test_salvage(self):
        wt, exp_id = self.work()
        main_protocol = (self.root / "rovers" / "fit" / "protocol.md").read_text()
        (wt / "rovers" / "fit" / "protocol.md").write_text(main_protocol + "\nrover edit\n")
        git(wt, "commit", "-q", "-am", "rover edits its protocol")
        self.assertIn("rovers/fit/protocol.md", rovers.inspect(self.root, "fit")["outside_scope"])
        rovers.abort(self.root, "fit", "enough")
        rec = rovers.salvage(self.root, "fit")
        self.assertEqual(rec["status"], "salvaged")
        self.assertTrue(any(exp_id in str(p) for p in (self.root / "exps").rglob("experiment.yaml")))
        self.assertIn("写过了", (self.root / "rovers" / "fit" / "journal.md").read_text())
        self.assertEqual((self.root / "rovers" / "fit" / "protocol.md").read_text(), main_protocol)
        self.assertNotIn("rover change", (self.root / "train.py").read_text())           # no code
        self.assertFalse((self.root / "README.md").exists() and "rover" in (self.root / "README.md").read_text())
        self.assertFalse(wt.exists())
        self.assertTrue(git(self.root, "branch", "--list", "rover/fit"))                 # the code is only there
        self.assertTrue(git(self.root, "ls-remote", "--heads", "origin", "rover/fit"))
        self.assertEqual(model.check(self.root)[0], [])


def agents_alive(run_dir):
    reg = state.read_json(state.home() / "local-jobs" / f"{Path(run_dir).name}.json")
    from cape.lab_infra.clusters.drivers.local import _alive
    return bool(reg) and _alive(reg["pid"])


if __name__ == "__main__":
    unittest.main()
