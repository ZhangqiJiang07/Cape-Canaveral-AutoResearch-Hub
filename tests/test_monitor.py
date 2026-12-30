"""monitor/: a rover's wake log read into turns of state and actions, the overview's
numbers, and the read-only pages."""
import datetime as dt
import html
import json
import os
import re
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from cape.lab_infra import job_pool
from cape.members import rover
from cape import state
from cape.lab_infra.records import model
from monitor import lab_pages, server, trajectory
from tests.helpers import git, make_repo

SLUG, PROJECT = "probe-1", "demo/toy"


def ev(kind, **item):
    return json.dumps({"type": kind, "item": item} if item else {"type": kind})


def command(cmd, code=0, out=""):
    return ev("item.completed", type="command_execution", command=f"/bin/zsh -lc '{cmd}'", exit_code=code,
              aggregated_output=out)


def usage(inp, cached, out):
    return json.dumps({"type": "turn.completed", "usage": {"input_tokens": inp, "cached_input_tokens": cached,
                                                           "output_tokens": out}})


LOG = [
    "",
    "===== 2026-12-20T16:00:00+08:00 start",                                        # line 2
    "你是 rover probe-1。", "先读 PROCEDURE.md。",
    "----- agent output",
    "Reading additional input from stdin. Close stdin to start the turn.",          # line 6: codex startup noise, hidden
    "stderr: unexpected non-json line",                                             # line 7: other non-JSON, kept
    ev("thread.started"), ev("turn.started"),
    ev("item.completed", type="agent_message", text="先读说明\n再计划"),           # line 10
    ev("item.started", type="command_execution", command="/bin/zsh -lc 'cat a'"),   # started: not an action
    command("cat rovers/probe-1/PROCEDURE.md", out="line1\nline2\n"),
    ev("item.completed", type="tool_call", tool="exec"),                           # not an action
    ev("item.completed", type="file_change", changes=[{"path": "/w/train.py", "kind": "update"}]),
    ev("item.completed", type="web_search", query="focal loss"),
    command("python check.py", code=1),
    usage(1000, 900, 10),
    "===== 2026-12-20T16:10:00+08:00 agent ended: ok",
    "",
    "===== 2026-12-20T17:00:00+08:00 wake: 1 event(s)",                            # the old header, no messages
    "[cape] job done", "----- agent output",
    "Reading additional input from stdin.",                                         # short stdin banner, also hidden
    ev("item.completed", type="agent_message", text="收集 <结果> & 归来"),
    usage(1500, 1300, 15),
    "===== 2026-12-20T17:05:00+08:00 agent ended: exit 1",
    "",
    "===== 2026-12-20T18:00:00+08:00 wake: 0 event(s), 1 message(s)", "[leader 留言]", "----- agent output",
    command("git status"),                                                          # the log stops here
]


class ParseTest(unittest.TestCase):
    def setUp(self):
        self.turns = trajectory.parse("\n".join(LOG))

    def test_turns_with_their_state_times_and_end(self):
        t = self.turns
        self.assertEqual([x["trigger"] for x in t],
                         ["start", "wake: 1 event(s)", "wake: 0 event(s), 1 message(s)"])
        self.assertEqual(t[0]["state"], "你是 rover probe-1。\n先读 PROCEDURE.md。")
        self.assertEqual([x["ended"] for x in t], ["2026-12-20T16:10:00+08:00", "2026-12-20T17:05:00+08:00", None])
        self.assertEqual([x["end"] for x in t], ["ok", "exit 1", None])

    def test_actions_are_typed_by_their_event_and_point_to_their_line(self):
        a = self.turns[0]["actions"]
        self.assertEqual([x["kind"] for x in a], ["text", "say", "run", "edit", "search", "run"])
        self.assertEqual([x["line"] for x in a], [7, 10, 12, 14, 15, 16])
        self.assertEqual(a[0]["text"], "stderr: unexpected non-json line")
        self.assertEqual(a[1]["text"], "先读说明\n再计划")
        self.assertEqual((a[2]["command"], a[2]["exit"], a[2]["output"]),
                         ("cat rovers/probe-1/PROCEDURE.md", 0, "line1\nline2\n"))      # the shell wrapper removed
        self.assertEqual(a[3]["changes"], ["update /w/train.py"])
        self.assertEqual((a[4]["text"], a[5]["exit"]), ("focal loss", 1))
        # Codex stdin startup banners are hidden on every turn
        self.assertEqual([x["kind"] for x in self.turns[1]["actions"]], ["say"])

    def test_tokens_per_turn_from_the_cumulative_usage(self):
        self.assertEqual([x["tokens"]["input_tokens"] for x in self.turns], [1000, 500, None])
        self.assertEqual([x["tokens"]["output_tokens"] for x in self.turns], [10, 5, None])

    def test_another_agent_keeps_the_turns_without_actions(self):
        t = trajectory.parse("\n".join(LOG), codex=False)
        self.assertEqual((len(t), [len(x["actions"]) for x in t]), (3, [0, 0, 0]))
        self.assertEqual(t[1]["state"], "[cape] job done")

    def test_an_empty_log(self):
        self.assertEqual(trajectory.parse(""), [])


class ClassifyGroupOutlineTest(unittest.TestCase):
    REC = {"slug": SLUG, "root": "/repo", "worktree": "/wt"}

    def _run(self, cmd, code=0, line=1):
        return {"kind": "run", "line": line, "command": cmd, "exit": code, "output": ""}

    def _edit(self, *changes, line=1):
        return {"kind": "edit", "line": line, "changes": list(changes)}

    def test_classify_distinguishes_key_milestones_from_process_noise(self):
        c = lambda a: trajectory.classify_action(a, self.REC)  # noqa: E731
        self.assertTrue(c({"kind": "say", "line": 1, "text": "hi"})["key"])
        self.assertFalse(c({"kind": "text", "line": 1, "text": "Reading stdin"})["key"])
        # cape state-changing commands (including in loops) are key; grep mentioning them or cape tower is not
        sub = c(self._run("for f in *.yaml; do cape submit --cfg $f; done"))
        self.assertTrue(sub["key"])
        self.assertEqual((sub["tag"], sub["cape"], sub["batch_key"]), ("cape submit", ["submit"], "cape:submit"))
        rg = c(self._run("rg -n 'cape submit' docs/"))
        self.assertFalse(rg["key"])
        self.assertEqual(rg["tag"], "read")
        tower = c(self._run("cape tower"))
        self.assertFalse(tower["key"])
        self.assertEqual(tower["tag"], "cape")
        # key docs vs code/config edits
        doc = c(self._edit(f"update /wt/rovers/{SLUG}/journal.md"))
        self.assertEqual((doc["key"], doc["tag"], doc["docs"]), (True, "edit doc", [f"rovers/{SLUG}/journal.md"]))
        cfg = c(self._edit("add /wt/configs/a.yaml"))
        self.assertEqual((cfg["key"], cfg["tag"], cfg["batch_key"]), (True, "edit", "edit"))
        # failed commands are always key and never batched
        bad_sub = c(self._run("cape submit --exp e1", code=1))
        self.assertTrue(bad_sub["key"] and bad_sub["failed"])
        self.assertIsNone(bad_sub["batch_key"])
        bad_read = c(self._run("cat missing.txt", code=1))
        self.assertTrue(bad_read["key"] and bad_read["failed"])

    def test_group_actions_folds_process_steps_and_batches_repetitions(self):
        actions = [
            {"kind": "text", "line": 1, "text": "stdin"},
            self._run("cat rovers/probe-1/PROCEDURE.md", line=2),
            self._run("git status", line=3),
            {"kind": "say", "line": 4, "text": "开始提交"},
            self._run("cape submit --t a", line=5),
            self._run("cape submit --t b", line=6),
            self._run("cape submit --t c", code=1, line=7),       # failure breaks batch
            self._run("cape submit --t d", line=8),
            self._edit("add /wt/configs/1.yaml", line=9),
            self._edit("add /wt/configs/2.yaml", line=10),
        ]
        grouped = trajectory.group_actions(actions, self.REC, view="key")
        self.assertEqual([g["kind"] for g in grouped], ["group", "single", "batch", "single", "single", "batch"])
        self.assertEqual(len(grouped[0]["items"]), 3)              # text + cat + git
        self.assertEqual((grouped[2]["tag"], len(grouped[2]["items"])), ("cape submit", 2))
        self.assertEqual(grouped[3]["action"]["line"], 7)          # failed submit stands alone
        self.assertEqual((grouped[5]["tag"], len(grouped[5]["items"])), ("edit", 2))
        # view="all" keeps every action flat
        flat = trajectory.group_actions(actions, self.REC, view="all")
        self.assertEqual(len(flat), len(actions))
        self.assertTrue(all(g["kind"] == "single" for g in flat))

    def test_asking_cape_for_help_is_not_a_submit(self):
        c = lambda cmd: trajectory.classify_action(self._run(cmd), self.REC)["cape"]  # noqa: E731
        self.assertEqual(c("cape submit --help"), [])
        self.assertEqual(c("cape submit -h; cape collect --exp e1"), ["collect"])


class RoverTest(unittest.TestCase):
    """A registered rover in a test CAPE_HOME, with a project whose main holds its protocol and records."""

    def setUp(self):
        os.environ["CAPE_HOME"] = tempfile.mkdtemp(prefix="cape-test-home-")
        yaml = "area: demo\nproject: toy\nmain_branch: main\nclusters: {}\n"
        self.root = make_repo({
            "exps/project.yaml": yaml,
            f"rovers/{SLUG}/protocol.md": f"---\nslug: {SLUG}\nbudget: {{cost: \"50 SU\", max_experiments: 4}}\n---\n",
            f"rovers/{SLUG}/journal.md": "# journal\n\n### 2026-12-20 唤醒：出发\n- 已达到门槛，归来 <ok>\n",
            "exps/2026_12/e1/experiment.yaml": f"exp_id: e1\nrover: {SLUG}\nstatus: concluded\n",
            "exps/2026_12/e1/plan.md": "# plan e1\n",
            "exps/2026_12/e2/experiment.yaml": "exp_id: e2\nstatus: concluded\n",              # the mainline's
            "exps/2026_12/e2/plan.md": "# mainline plan\n",
        })
        self.rec = {"slug": SLUG, "project": PROJECT, "root": str(self.root),
                    "worktree": str(self.root.parent / "gone"), "status": "caught",
                    "research_loop": {"name": "basic"}, "agent": {"agent": "codex", "model": "m", "effort": "low"},
                    "launched_at": "2026-12-20T16:00:00+08:00", "turn": None}
        rover.write(self.rec)
        rover.wake_log(PROJECT, SLUG).write_text("\n".join(LOG + ["===== 2026-12-20T18:02:00+08:00 agent ended: ok"]))

    def add_jobs(self, *rows):
        con = job_pool.db()                     # the test makes pool.db; the monitor only reads it
        for i, (status, cost) in enumerate(rows):
            con.execute("INSERT INTO jobs (project, root, checkout, rover, exp_id, trial, run_id, cluster, spec, "
                        "status, submitted_at, cost, cost_unit) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (PROJECT, str(self.root), str(self.root), SLUG, "e1", "t", f"r{i}", "local", "{}",
                         status, "2026-12-20T16:05:00+08:00", cost, "SU"))
        con.commit()
        con.close()

    def test_the_overview_numbers(self):
        self.add_jobs(("done", 10.5), ("failed", 2.0), ("running", None))
        o = trajectory.load(PROJECT, SLUG)["overview"]
        self.assertEqual(o["turns"], 3)
        self.assertEqual(o["wall_s"], 2 * 3600 + 120)                      # launch → the last turn's end
        self.assertEqual(o["agent_s"], 600 + 300 + 120)                    # the turns' own durations
        self.assertEqual(o["wait_s"], o["wall_s"] - o["agent_s"])
        self.assertEqual(o["tokens"], {"input_tokens": 1500, "cached_input_tokens": 1300, "output_tokens": 15})
        self.assertEqual((o["spent"], o["unit"], o["budget"]), (12.5, "SU", 50.0))   # ended jobs only
        self.assertEqual((o["experiments"], o["max_experiments"]), (1, 4))          # the rover's own only

    def test_a_flying_rover_counts_up_to_now(self):
        rover.wake_log(PROJECT, SLUG).write_text("\n".join(LOG))           # the last turn has not ended
        rec = dict(self.rec, status=rover.ACTIVE)
        turns = trajectory.parse("\n".join(LOG))
        now = dt.datetime.fromisoformat("2026-12-20T18:10:00+08:00")
        o = trajectory.overview(rec, turns, now=now)
        self.assertTrue(o["running_now"])
        self.assertEqual((o["wall_s"], o["agent_s"]), (2 * 3600 + 600, 600 + 300 + 600))

    def test_reads_without_writing(self):
        home = Path(os.environ["CAPE_HOME"])
        before = {p: p.stat().st_mtime_ns for p in home.rglob("*")}
        head = (self.root / ".git" / "HEAD").read_text()
        trajectory.load(PROJECT, SLUG)
        lab_pages.home(), lab_pages.project_page(PROJECT), server.rover_page(PROJECT, SLUG)
        server.journal_page(PROJECT, SLUG)
        server.rover_page(PROJECT, SLUG, view="all")
        server.doc_page(PROJECT, SLUG, f"rovers/{SLUG}/protocol.md")
        self.assertFalse((home / "pool.db").exists())                       # not created by reading
        self.assertEqual({p: p.stat().st_mtime_ns for p in home.rglob("*")}, before)
        self.assertEqual((self.root / ".git" / "HEAD").read_text(), head)

    def test_the_pages_escape_what_they_show(self):
        page_html = server.rover_page(PROJECT, SLUG)
        self.assertIn("收集 &lt;结果&gt; &amp; 归来", page_html)
        self.assertNotIn("<结果>", page_html)
        self.assertNotIn("Reading additional input from stdin", page_html)
        self.assertIn("cat rovers/probe-1/PROCEDURE.md", page_html)
        self.assertIn("/journal?project=demo/toy&amp;slug=probe-1", page_html)
        self.assertIn("0 / 50 SU", page_html)                                          # no job ran
        self.assertIn("1 / 4", page_html)
        self.assertIn("归来 &lt;ok&gt;", server.journal_page(PROJECT, SLUG))
        self.assertIn(">probe-1</a>", lab_pages.project_page(PROJECT, tab="rovers"))
        self.assertIsNone(server.rover_page(PROJECT, "nobody"))

    def commit(self, at, subject, files):
        for rel, text in files.items():
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text(text)
        git(self.root, "add", "-A")
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": at}):
            git(self.root, "commit", "-q", "-m", subject)

    def test_the_outline_places_recorded_facts_in_their_turn(self):
        base = git(self.root, "rev-parse", "HEAD")
        self.commit("2026-12-20T16:05:00+08:00", "plan <it>",
                    {"exps/2026_12/e1/plan.md": "# plan", "src/模型.py": "x = 1\n"})
        self.commit("2026-12-20T17:01:00+08:00", "conclude",
                    {"exps/2026_12/e1/conclusion.md": "c", "exps/2026_12/e1/trials/a/analysis.md": "a",
                     "exps/2026_12/e1/trials/b/analysis.md": "b"})
        rover.write(dict(self.rec, launch_commit=base, landed_commit=git(self.root, "rev-parse", "HEAD"),
                         landed_at="2026-12-20T18:01:00+08:00"))
        self.add_jobs(("done", 1.0), ("done", 1.0))               # submitted 16:05, by whatever command
        con = job_pool.db()
        con.execute("UPDATE jobs SET collected_at='2026-12-20T17:02:00+08:00'")
        con.commit()
        con.close()
        d = trajectory.load(PROJECT, SLUG)
        ol = [trajectory.turn_outline(t, d["rec"]) for t in d["turns"]]
        self.assertEqual(d["notes"], [])
        self.assertEqual([(o["submitted"], o["collected"], o["landed"]) for o in ol],
                         [(2, 0, False), (0, 2, False), (0, 0, True)])
        self.assertEqual((ol[0]["experiments"], ol[0]["code"]), (["e1"], ["src/模型.py"]))
        self.assertEqual([[(n, len(p)) for n, p in o["docs"]] for o in ol],
                         [[("plan.md", 1)], [("conclusion.md", 1), ("analysis.md", 2)], []])
        self.assertEqual(ol[0]["errors"], [16])
        self.assertEqual(ol[1]["last_say"]["text"], "收集 <结果> & 归来")
        page_html = server.rover_page(PROJECT, SLUG)
        self.assertIn("submitted 2 jobs", page_html)
        self.assertIn("plan &lt;it&gt;", page_html)

    def test_uncommitted_changes_appear_in_outline_without_touching_git(self):
        wt = self.root
        rover.write(dict(self.rec, worktree=str(wt), status=rover.ACTIVE))
        (wt / f"rovers/{SLUG}/journal.md").write_text("# dirty journal\n")
        (wt / "src/draft.py").parent.mkdir(parents=True, exist_ok=True)
        (wt / "src/draft.py").write_text("x = 2\n")
        before = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in (wt / ".git").rglob("*") if p.is_file()}
        d = trajectory.load(PROJECT, SLUG)
        u = d["uncommitted"]
        self.assertIsNotNone(u)
        self.assertEqual([n for n, _ in u["docs"]], ["journal.md"])
        self.assertEqual(u["code"], ["src/draft.py"])
        page_html = server.rover_page(PROJECT, SLUG)
        self.assertIn("uncommitted", page_html)
        self.assertIn("journal.md", page_html)
        self.assertIn("src/draft.py", page_html)
        after = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in (wt / ".git").rglob("*") if p.is_file()}
        self.assertEqual(after, before)

    def test_unreadable_commits_are_said_not_hidden(self):
        rover.write(dict(self.rec, launch_commit="0" * 40, landed_commit="1" * 40))
        self.assertIn("commits cannot be read", trajectory.load(PROJECT, SLUG)["notes"][0])

    def test_key_view_outline_and_safe_doc_viewer(self):
        key_html = server.rover_page(PROJECT, SLUG, view="key")
        all_html = server.rover_page(PROJECT, SLUG, view="all")
        self.assertIn("OUTLINE", key_html)
        self.assertIn("href='#turn-1'", key_html)
        self.assertIn("class='act grp'", key_html)           # process steps folded in key view
        self.assertNotIn("class='act grp'", all_html)        # expanded flat in all view
        self.assertIn("view=all", key_html)
        self.assertIn("view=key", all_html)
        self.assertIn("protocol", key_html)
        # /doc allows the rover's own docs and own experiments, rejects traversal and other experiments
        self.assertIn("max_experiments: 4", server.doc_page(PROJECT, SLUG, f"rovers/{SLUG}/protocol.md"))
        self.assertIn("# plan e1", server.doc_page(PROJECT, SLUG, "exps/2026_12/e1/plan.md"))
        self.assertIsNone(server.doc_page(PROJECT, SLUG, "exps/2026_12/e2/plan.md"))
        self.assertIsNone(server.doc_page(PROJECT, SLUG, "../exps/project.yaml"))
        self.assertIsNone(server.doc_page(PROJECT, SLUG, "exps/project.yaml"))

    def test_another_agent_says_why_it_shows_no_actions(self):
        rover.write(dict(self.rec, agent={"agent": "claude"}))
        d = trajectory.load(PROJECT, SLUG)
        self.assertEqual(sum(len(t["actions"]) for t in d["turns"]), 0)
        self.assertIn("only codex's output is read so far", d["notes"][0])

    def test_the_server_answers_get_only_and_on_this_machine(self):
        srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            with urllib.request.urlopen(f"{base}/rover?project={PROJECT}&slug={SLUG}") as r:
                self.assertEqual(r.status, 200)
                body = r.read().decode()
                self.assertIn("Turn 3", body)
                self.assertIn("OUTLINE", body)
                self.assertIn("class='sidebar'", body)
                self.assertIn("class='inspector'", body)
                self.assertIn("class='statusbar'", body)
                self.assertIn("id='nav-filter'", body)
            with urllib.request.urlopen(f"{base}/rover?project={PROJECT}&slug={SLUG}&view=all") as r:
                self.assertEqual(r.status, 200)
                self.assertNotIn("class='act grp'", r.read().decode())
            with urllib.request.urlopen(f"{base}/rover?project={PROJECT}&slug={SLUG}&doc=rovers/{SLUG}/journal.md") as r:
                self.assertEqual(r.status, 200)
                doc_body = r.read().decode()
                self.assertIn("class='doc-head'", doc_body)
                self.assertIn("归来 &lt;ok&gt;", doc_body)
                self.assertNotIn("══ Turn 3", doc_body)
            with urllib.request.urlopen(f"{base}/doc?project={PROJECT}&slug={SLUG}&path=rovers/{SLUG}/protocol.md") as r:
                self.assertEqual(r.status, 200)
                self.assertIn("max_experiments: 4", r.read().decode())
            for method, path, code in (("POST", "/", 501), ("GET", "/nothing", 404),
                                       ("GET", f"/rover?project={PROJECT}&slug=nobody", 404),
                                       ("GET", f"/rover?project={PROJECT}&slug={SLUG}&doc=exps/2026_12/e2/plan.md", 404),
                                       ("GET", f"/rover?project={PROJECT}&slug={SLUG}&doc=../exps/project.yaml", 404),
                                       ("GET", f"/doc?project={PROJECT}&slug={SLUG}&path=exps/2026_12/e2/plan.md", 404)):
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(urllib.request.Request(base + path, method=method,
                                                                  data=b"" if method == "POST" else None))
                self.assertEqual(e.exception.code, code)
                e.exception.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_diff_stats_reports_added_and_removed_lines_read_only(self):
        base = git(self.root, "rev-parse", "HEAD")
        self.commit("2026-12-20T16:05:00+08:00", "add model", {"src/net.py": "a = 1\nb = 2\nc = 3\n"})
        tip = git(self.root, "rev-parse", "HEAD")
        rover.write(dict(self.rec, worktree=str(self.root), status=rover.ACTIVE,
                         launch_commit=base, landed_commit=tip, branch=tip))
        (self.root / "src/net.py").write_text("a = 1\nb = 20\n")               # 1 added, 2 removed
        (self.root / "src/new.py").write_text("x = 1\ny = 2\n")                # untracked: +2 -0
        before = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in (self.root / ".git").rglob("*") if p.is_file()}
        st = trajectory.diff_stats(rover.read(PROJECT, SLUG))
        after = {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in (self.root / ".git").rglob("*") if p.is_file()}
        self.assertEqual(after, before)
        comm = {x["path"]: x for x in st["committed"]}
        self.assertEqual((comm["src/net.py"]["status"], comm["src/net.py"]["added"], comm["src/net.py"]["removed"]),
                         ("A", 3, 0))
        uncomm = {x["path"]: x for x in st["uncommitted"]}
        self.assertEqual((uncomm["src/net.py"]["status"], uncomm["src/net.py"]["added"], uncomm["src/net.py"]["removed"]),
                         ("M", 1, 2))
        self.assertEqual((uncomm["src/new.py"]["status"], uncomm["src/new.py"]["added"], uncomm["src/new.py"]["removed"]),
                         ("?", 2, 0))
        page_html = server.rover_page(PROJECT, SLUG)
        self.assertIn("CHANGES", page_html)
        self.assertIn("+3", page_html)
        self.assertIn("-2", page_html)

    def test_open_app_window_launches_chromium_app_mode_on_darwin(self):
        with mock.patch.object(server.sys, "platform", "darwin"), \
             mock.patch.object(Path, "exists", side_effect=lambda self=None: True), \
             mock.patch.object(server.subprocess, "Popen") as popen:
            launched = server.open_app_window("http://127.0.0.1:8765/")
            self.assertEqual(launched, "Google Chrome")
            cmd = popen.call_args[0][0]
            self.assertEqual(cmd[:5], ["open", "-na", "Google Chrome", "--args", "--app=http://127.0.0.1:8765/"])

    def test_rover_brief_extracts_goal_return_reason_and_doc_links(self):
        self.commit("2026-12-20T16:05:00+08:00", "protocol and report", {
            f"rovers/{SLUG}/protocol.md": (
                f"---\nslug: {SLUG}\ngoal: 把验证集 loss 压到 0.05 以下\n"
                "budget: {cost: \"50 SU\", max_experiments: 4}\n---\n"
            ),
            f"rovers/{SLUG}/report.md": (
                f"# 归来报告：{SLUG}\n\n"
                "## 一句话回答\n\n<!-- 注释 -->\nval_loss 降到 0.032，达成目标。\n\n"
                "## 为什么现在回来\n\n<!-- 注释 -->\n已超过门槛且边际收益收敛。\n"
            ),
        })
        b = trajectory.rover_brief(rover.read(PROJECT, SLUG))
        self.assertEqual(b["goal"], "把验证集 loss 压到 0.05 以下")
        self.assertEqual(b["answer"], "val_loss 降到 0.032，达成目标。")
        self.assertEqual(b["return_reason"], "已超过门槛且边际收益收敛。")
        self.assertEqual(b["report_doc"], f"rovers/{SLUG}/report.md")
        self.assertEqual(b["journal_doc"], f"rovers/{SLUG}/journal.md")
        # the same from every current loop's template (above: a report of a rover launched when they were in Chinese)
        for tpl in sorted(Path(__file__).resolve().parents[1].glob("research_loops/*/templates/report.md")):
            text = tpl.read_text().replace("## Answer\n", "## Answer\n\nYes, 0.032.\n")
            text = text.replace("## Why come back now\n", "## Why come back now\n\nNo budget left.\n")
            with mock.patch.object(trajectory, "read_doc", return_value=("report.md", text)):
                b = trajectory.rover_brief(rover.read(PROJECT, SLUG))
            self.assertEqual((b["answer"], b["return_reason"]), ("Yes, 0.032.", "No budget left."), tpl)
        rv_html = lab_pages.project_page(PROJECT, tab="rovers")
        self.assertIn("把验证集 loss 压到 0.05 以下", rv_html)
        self.assertIn("已超过门槛且边际收益收敛。", rv_html)
        self.assertIn("[report]", rv_html)
        self.assertIn("[journal]", rv_html)


if __name__ == "__main__":
    unittest.main()


class LabTest(unittest.TestCase):
    """monitor/lab.py: the JOB POOL and PROJECTS blocks, a project and an experiment, from a test project on the
    test clusters (tests/fixtures/cluster_instances)."""

    def setUp(self):
        from tests.test_job_pool import new_project
        self.root, self.exp = new_project()                       # its own CAPE_HOME; project demo/toy
        state.write_json(state.home() / "projects.json", [{"name": "demo/toy", "root": str(self.root)}])
        job_pool.mark_scheduled_tick()
        self.now = dt.datetime.now().astimezone()
        ago = lambda h: (self.now - dt.timedelta(hours=h)).isoformat(timespec="seconds")  # noqa: E731
        con = job_pool.db()
        rows = [  # rover, cluster, free lane, status, ended, cost
            (None, "metered", False, "running", None, None),
            ("r1", "metered", True, "running", None, None),
            ("r1", "metered", False, "pending", None, None),
            (None, "metered", False, "done", ago(2), 3.5),
            (None, "metered", False, "failed", ago(30), 100.0),     # ended before the last 24h
        ]
        for i, (rv, cl, free, st, ended, cost) in enumerate(rows):
            con.execute("INSERT INTO jobs (project, root, checkout, rover, exp_id, trial, run_id, cluster, spec, "
                        "status, submitted_at, ended_at, cost, cost_unit) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        ("demo/toy", str(self.root), str(self.root), rv, self.exp, f"t{i}", f"run{i}", cl,
                         json.dumps({"resources": {"free": free}}), st, ago(3), ended, cost, "CPUh"))
        con.commit()
        con.close()
        base = {"agent": {"agent": "codex"}, "launched_at": ago(1), "turn": None}
        rover.write(dict(base, slug="r1", project="demo/toy", root=str(self.root), status="active"))
        rover.write(dict(base, slug="old", project="other/lab", root=str(self.root.parent / "other"),
                         status="active"))                        # a project nobody registered
        rover.write(dict(base, slug="gone", project="gone/lab", root=str(self.root.parent / "gone"),
                         status="caught"))                        # one that was taken out

    def files(self):
        out = {}
        for top in (state.home(), self.root / ".git"):
            for p in top.rglob("*"):
                if p.is_file():
                    out[p] = (p.stat().st_mtime_ns, p.stat().st_size)
        return out

    def test_the_job_pool_block(self):
        from cape.members.mainline import notify
        from monitor import lab
        p = lab.pool(at=self.now)
        self.assertEqual(p["needs"], [n["text"] for n in notify.needs()])      # what cape tower lists
        self.assertEqual(p["sender"], None)
        self.assertLess(p["tick_age_s"], 60)
        c = {x["name"]: x for x in p["clusters"]}["metered"]
        self.assertEqual(c["lanes"]["paid"], {"slots": 2, "used": 1, "mainline": 1, "rover": 0})
        self.assertEqual(c["lanes"]["free"], {"slots": 2, "used": 1, "mainline": 0, "rover": 1})
        self.assertEqual((c["pending"], c["spent_recent"], c["unit"]), (1, 3.5, "CPUh"))
        self.assertEqual(([j["run_id"] for j in p["active"]], [j["run_id"] for j in p["ended"]]),
                         (["run0", "run1", "run2"], ["run3"]))

    def test_notify_shows_only_the_sender(self):
        from monitor import lab
        state.write_json(state.home() / "notify.json", {"sender": "feishu", "secrets": "/secret/path.json"})
        self.assertEqual(lab.pool()["sender"], "feishu")

    def test_projects_and_a_project(self):
        from monitor import lab
        ps = {p["name"]: p for p in lab.projects()}
        mainline = [e for e in model.all_experiments(self.root) if not model.rover_of(e)]   # as cape exps list
        self.assertEqual(sum(ps["demo/toy"]["mainline"].values()), len(mainline))
        self.assertEqual((ps["demo/toy"]["rovers"], ps["demo/toy"]["jobs_active"]), ({"active": 1}, 3))
        self.assertEqual((ps["demo/toy"]["registered"], ps["other/lab"]["registered"]), (True, False))
        self.assertNotIn("gone/lab", ps)
        self.assertIsNotNone(lab.project("gone/lab"))                            # a link to it still opens
        pr = lab.project("demo/toy")
        e = {x["exp_id"]: x for x in pr["experiments"]}[self.exp]
        self.assertEqual((e["jobs"], e["ended"], e["cost"]), (3, 2, 103.5))      # the rover's jobs are not counted
        self.assertEqual([(r["slug"], r["activity"]) for r in pr["rovers"]], [("r1", "active, waiting")])
        self.assertIsNone(lab.project("nobody/here"))

    def test_an_experiment_and_its_records(self):
        from monitor import lab
        e = lab.experiment("demo/toy", self.exp)
        self.assertEqual([j["run_id"] for j in e["jobs"]], ["run0", "run1", "run2", "run3", "run4"])
        self.assertEqual(e["fields"]["exp_id"], self.exp)
        self.assertIsNone(lab.experiment("demo/toy", "no-such-exp"))
        self.assertIsNotNone(lab.read_doc("demo/toy", "exps/INDEX.md"))
        for bad in ("train.py", "exps/../train.py", "/etc/hosts", "exps/nothing.md"):
            self.assertIsNone(lab.read_doc("demo/toy", bad), bad)

    def test_reading_the_lab_changes_nothing(self):
        from monitor import lab
        before = self.files()
        lab.pool(), lab.projects(), lab.project("demo/toy"), lab.experiment("demo/toy", self.exp)
        lab.read_doc("demo/toy", "exps/INDEX.md")
        self.assertEqual(self.files(), before)

    def test_the_lab_pages(self):
        from urllib.parse import quote
        srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        def get(path):
            with urllib.request.urlopen(base + path) as r:
                self.assertEqual(r.status, 200, path)
                return r.read().decode()

        def text(path):                                 # what the page reads as, without its markup
            return html.unescape(re.sub(r"<[^>]+>", "", get(path)))
        try:
            home = text("/")
            for part in ("JOB POOL", "NEEDS YOU (0)", "CLUSTERS", "metered", "1/2", "main 1 · rover 0",
                         "main 0 · rover 1", "JOBS running and waiting (3)", "PROJECTS", "demo/toy", "✓ registered",
                         "other/lab", "not registered"):
                self.assertIn(part, home)
            self.assertIn("http-equiv='refresh' content='30'", get("/?refresh=30"))
            self.assertNotIn("http-equiv", get("/?refresh=1"))             # too fast: not refreshed
            proj = get(f"/project?name={quote('demo/toy')}")
            self.assertIn(f">{self.exp}</a>", proj)
            proj_rovers = get(f"/project?name={quote('demo/toy')}&tab=rovers")
            self.assertIn(">r1</a>", proj_rovers)
            exp = text(f"/exp?project={quote('demo/toy')}&id={self.exp}")
            self.assertIn("JOBS (5)", exp)
            self.assertIn("failed", exp)
            self.assertIn("t4", exp)
            self.assertIn("INDEX", get(f"/record?project={quote('demo/toy')}&path=exps/INDEX.md"))
            for path in ("/project?name=nobody", f"/exp?project={quote('demo/toy')}&id=none",
                         f"/record?project={quote('demo/toy')}&path=train.py"):
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(base + path)
                self.assertEqual(e.exception.code, 404, path)
                e.exception.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_lane_meter_marks_full_slots_and_empty_lane(self):
        full = lab_pages._lane_meter({"used": 2, "slots": 2, "mainline": 1, "rover": 1})
        self.assertIn("[full]", full)
        self.assertIn("2/2", full)
        self.assertIn("██", full)
        empty = lab_pages._lane_meter({"used": 0, "slots": 0, "mainline": 0, "rover": 0})
        self.assertIn("—", empty)

    def test_project_and_exp_pages_show_experiment_conclusion(self):
        exp = model.find_exp(self.root, self.exp)
        (exp["_dir"] / "conclusion.md").write_text("# conclusion\n")
        model.update(self.root, self.exp, ["status=concluded", "summary=AUPRC 提高 +0.02 <已确认>"])
        pr = lab_pages.project_page("demo/toy")
        self.assertIn("AUPRC 提高 +0.02 &lt;已确认&gt;", pr)
        self.assertIn("conclusion.md", pr)
        ep = lab_pages.exp_page("demo/toy", self.exp)
        self.assertIn("Conclusion", ep)
        self.assertIn("AUPRC 提高 +0.02 &lt;已确认&gt;", ep)
        # Experience Base and Rover Center are separate tabs on the project page
        self.assertIn("Experience Base", pr)
        self.assertIn("Rover Center", pr)
        self.assertNotIn("ROVERS IN FLIGHT", pr)
        self.assertNotIn("PAST ROVERS", pr)                    # sidebar no longer duplicates history rovers
        self.assertIn("pulse-dot", pr)                        # active rover r1 has blue breathing dot in sidebar
        pr_rovers = lab_pages.project_page("demo/toy", tab="rovers")
        self.assertIn("ROVERS IN FLIGHT", pr_rovers)
        self.assertIn("PAST ROVERS", pr_rovers)
        self.assertIn("id='orbit-canvas'", pr_rovers)
        self.assertNotIn("sec-title'>Experience Base", pr_rovers)
        # Full-pane doc tabs on project and experiment pages
        pr_doc = lab_pages.project_page("demo/toy", doc="exps/INDEX.md")
        self.assertIn("class='doc-head'", pr_doc)
        self.assertNotIn("sec-title'>Experience Base", pr_doc)
        self.assertIsNone(lab_pages.project_page("demo/toy", doc="train.py"))
        ep_doc = lab_pages.exp_page("demo/toy", self.exp, doc=f"{exp['_dir'].relative_to(self.root).as_posix()}/conclusion.md")
        self.assertIn("class='doc-head'", ep_doc)
        self.assertIn("# conclusion", ep_doc)
        self.assertIsNone(lab_pages.exp_page("demo/toy", self.exp, doc="../secret.txt"))
        # Home page lists registered cluster_instances
        home_html = lab_pages.home()
        self.assertIn("CLUSTER INSTANCES", home_html)
        self.assertIn("metered", home_html)
