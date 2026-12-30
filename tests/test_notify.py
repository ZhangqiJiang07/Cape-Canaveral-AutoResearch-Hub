"""What needs the user (shared with cape tower) and sending each event once. Nothing is ever really sent:
`notify.deliver` is replaced by a list, and every test has its own CAPE_HOME."""
import contextlib
import datetime as dt
import io
import json
import re
import unittest

from cape import members
from cape.lab_infra import job_pool
from cape.members.mainline import notify, tower
from cape.members import rover
from cape import state
from cape.lab_infra.clusters import interface
from cape.lab_infra.records import model
from tests.test_job_pool import new_project, status, tick_until


def ago(hours):
    return (dt.datetime.now().astimezone() - dt.timedelta(hours=hours)).isoformat(timespec="seconds")


class NotifyTest(unittest.TestCase):
    def setUp(self):
        self.root, self.exp = new_project()
        self.sent = []
        self._deliver = notify.deliver
        notify.deliver = lambda cfg, text: self.sent.append(text)
        job_pool.mark_scheduled_tick()                         # the Pool runs on its own unless a test says not

    def tearDown(self):
        notify.deliver = self._deliver

    def configure(self):
        state.write_json(state.home() / "notify.json", {"sender": "feishu", "secrets": "/nonexistent.json"})

    def keys(self):
        return [n["key"] for n in notify.needs()]

    def test_nothing_is_sent_without_a_config(self):
        job_pool.last_tick_file().unlink()                     # something needs you: the Pool is not running
        self.assertTrue(self.keys())
        self.assertEqual((notify.run(), self.sent), ([], []))

    def test_a_mainline_experiment_once_its_batch_ended_once_until_concluded(self):
        self.configure()
        self.assertEqual(notify.run(), [])                     # first run: the baseline, nothing to send
        fast = members.submit(self.root, self.exp, "fast", "true")
        slow = members.submit(self.root, self.exp, "slow", "sleep 1; exit 3")
        self.assertTrue(tick_until(lambda: status(fast["run_id"])["status"] == "done"))
        if status(slow["run_id"])["status"] not in interface.ENDED:
            self.assertEqual(self.keys(), [])                  # one job ended, the batch has not: nothing
        self.assertTrue(tick_until(lambda: status(slow["run_id"])["status"] in interface.ENDED))
        self.assertEqual(len(notify.run()), 1)
        self.assertEqual(len(self.sent), 1)
        self.assertIn(f"experiment {self.exp}", self.sent[0])
        self.assertIn("1 done, 1 failed", self.sent[0])
        self.assertIn("see cape tower", self.sent[0])
        self.assertIn(f"experiment {self.exp}", tower.render())        # NEEDS YOU keeps it ...
        self.assertEqual(notify.run(), [])                     # ... but it is sent once
        f = model.find_exp(self.root, self.exp)["_dir"] / "experiment.yaml"
        f.write_text(re.sub(r"(?m)^status: .*$", "status: concluded", f.read_text()))
        self.assertEqual(self.keys(), [])                      # handled: gone from NEEDS YOU
        self.assertNotIn(f"experiment {self.exp}", tower.render())

    def test_the_first_run_does_not_send_what_already_needed_you(self):
        job = members.submit(self.root, self.exp, "old", "true")
        self.assertTrue(tick_until(lambda: status(job["run_id"])["status"] == "done"))
        self.configure()
        self.assertEqual((notify.run(), notify.run(), self.sent), ([], [], []))
        again = members.submit(self.root, self.exp, "new", "true")   # a new batch of the same experiment: a new event
        self.assertTrue(tick_until(lambda: status(again["run_id"])["status"] == "done"))
        self.assertEqual(len(notify.run()), 1)

    def test_rover_events(self):
        base = {"project": "demo/toy", "root": str(self.root), "worktree": "/nonexistent", "agent": {"agent": "x"}}
        rover.write(dict(base, slug="landed", status="landed", landed_at="2026-12-21T10:00:00+08:00"))
        rover.write(dict(base, slug="nolaunch", status="active", thread_id=None, launched_at=ago(1),
                         wake_failures=rover.MAX_WAKE_FAILURES, last_wake_error="the agent did not start a thread"))
        rover.write(dict(base, slug="nowake", status="active", thread_id="t", launched_at=ago(2), last_woken_at=ago(1),
                         wake_failures=rover.MAX_WAKE_FAILURES, last_wake_error="exit 1"))
        rover.write(dict(base, slug="idle", status="active", thread_id="t", launched_at=ago(9), last_woken_at=ago(7)))
        rover.write(dict(base, slug="busy", status="active", thread_id="t", launched_at=ago(1), last_woken_at=ago(1)))
        rover.write(dict(base, slug="caught", status="caught"))
        kinds = {k.split(":")[2] + ":" + k.split(":")[3] for k in self.keys()}
        self.assertEqual(kinds, {"landed:landed", "nolaunch:launch-failed", "nowake:wake-failed", "idle:idle"})
        out = tower.render()
        self.assertIn("failed to launch", out)
        self.assertIn("waking failed 3 times", out)
        self.assertIn("idle (7h)", out)

    def test_read_only_needs_change_nothing(self):
        """peek=True (monitor/) leaves every file under CAPE_HOME as it was, and gives the same facts."""
        base = {"project": "demo/toy", "root": str(self.root), "worktree": "/nonexistent", "agent": {"agent": "x"}}
        rover.write(dict(base, slug="idle", status="active", thread_id="t", launched_at=ago(9), last_woken_at=ago(7)))
        rover.write(dict(base, slug="gone", status="active", thread_id="t", launched_at=ago(1),
                         turn={"kind": "wake", "started_at": ago(1), "pid": None, "pid_started": None,
                               "holder_pid": 999999, "holder_started": "never"}))
        lock = rover.path("demo/toy", "idle").with_suffix(".lock")
        lock.write_text("x")

        def files():
            return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in state.home().rglob("*") if p.is_file()}

        before = files()
        peek = notify.needs(peek=True)
        self.assertEqual(files(), before)
        self.assertEqual(peek, notify.needs())
        self.assertEqual(lock.read_text(), "")                  # the locking read opens it for writing; peek doesn't
        kinds = {k.split(":")[2] + ":" + k.split(":")[3] for k in self.keys()}
        self.assertEqual(kinds, {"idle:idle", "gone:turn-interrupted"})

    def test_read_only_needs_create_no_pool(self):
        (state.home() / "pool.db").unlink(missing_ok=True)
        self.assertEqual(job_pool.jobs(readonly=True), [])
        self.assertEqual(notify.needs(peek=True), [])
        self.assertFalse((state.home() / "pool.db").exists())

    def test_the_pool_late_is_told_by_any_cape_command(self):
        from cape.cli import main as cli
        self.configure()
        notify.run()                                           # baseline while the Pool runs
        job_pool.last_tick_file().write_text("2026-01-01T00:00:00+00:00\n")
        with contextlib.redirect_stdout(io.StringIO()):
            cli(["tower"])
        self.assertEqual(len(self.sent), 1)
        self.assertIn("not running on its own", self.sent[0])
        with contextlib.redirect_stdout(io.StringIO()):
            cli(["tower"])
        self.assertEqual(len(self.sent), 1)                    # once

    def test_a_failing_sender_is_retried_then_left_to_tower(self):
        self.configure()
        notify.run()
        job_pool.last_tick_file().unlink()

        def broken(cfg, text):
            raise OSError("no network")
        notify.deliver = broken
        for _ in range(notify.MAX_SEND + 2):
            self.assertEqual(notify.run(), [])
        con = job_pool.db()
        row = con.execute("SELECT * FROM notifications WHERE key LIKE 'pool-late:%'").fetchone()
        self.assertEqual((row["attempts"], row["sent_at"]), (notify.MAX_SEND, None))
        self.assertIn("no network", row["error"])
        self.assertIn("not running on its own", tower.render())



class FeishuTest(unittest.TestCase):
    """The Feishu sender's message and signature, without any network: urlopen is replaced."""

    def test_signed_payload_and_the_reply_checked(self):
        import base64, hashlib, hmac, tempfile
        from cape.members.mainline.notify import feishu
        body = feishu.payload("hi", "s3cret", now=1700000000)
        want = base64.b64encode(hmac.new(b"1700000000\ns3cret", b"", hashlib.sha256).digest()).decode()
        self.assertEqual(body, {"msg_type": "text", "content": {"text": "hi"}, "timestamp": "1700000000", "sign": want})
        self.assertNotIn("sign", feishu.payload("hi", None))
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"webhook": "https://example.invalid/hook"}, f)
        f.close()
        seen, real = [], feishu.urllib.request.urlopen

        class Reply:
            def __init__(self, data): self.data = data
            def read(self): return self.data
            def __enter__(self): return self
            def __exit__(self, *a): return False
        try:
            feishu.urllib.request.urlopen = lambda req, timeout: (seen.append(json.loads(req.data)), Reply(b'{"code":0}'))[1]
            feishu.send("hello", f.name)
            self.assertEqual(seen[0]["content"]["text"], "hello")
            feishu.urllib.request.urlopen = lambda req, timeout: Reply(b'{"code":19021,"msg":"sign match fail"}')
            with self.assertRaisesRegex(RuntimeError, "sign match fail"):
                feishu.send("hello", f.name)
        finally:
            feishu.urllib.request.urlopen = real

if __name__ == "__main__":
    unittest.main()
