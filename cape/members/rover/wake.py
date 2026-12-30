"""Starting and waking a rover's agent thread.

Both run in the background, holding the rover's thread lock while the agent runs, in the rover's worktree and
environment (its own agent home, cape on PATH), with stdin closed, the agent's output appended to the wake log.

start (`python -m cape _start <project> <slug>`, from launch): the first turn; records the new thread's id.
wake  (`python -m cape _wake <project> <slug>`, from the tick):
    takes the events not yet sent and marks them sent (under the shared lock (state.lock)),
    resumes the thread with one message listing them (facts only: no analysis, no advice),
    and records the outcome: on failure the events are unmarked and wake_failures counts up; after
    MAX_WAKE_FAILURES the tick stops waking this rover and tower shows it.
"""
from __future__ import annotations

import os
import subprocess

from cape.members.rover import agents
from cape.lab_infra import job_pool
from cape.members import rover
from cape import state


WAKE_AT_ONCE = ("failed", "lost")


def events(con, project: str, slug: str) -> list:
    """The ended jobs of a rover to hand over now, by fixed rules on job states and experiments:
    - a job that failed or was lost: at once, alone, so the rover deals with the failure (cancel, fix, resubmit)
      without collecting and analysing a batch that is not over;
    - a job that ended done or cancelled: once its experiment has no job left pending, queued or running (its batch
      is over), together with the rest of that batch."""
    open_ = {r[0] for r in con.execute(
        f"SELECT DISTINCT exp_id FROM jobs WHERE project=? AND rover=? AND status IN ({','.join('?' * (1 + len(job_pool.ACTIVE)))})",
        (project, slug, job_pool.PENDING, *job_pool.ACTIVE)).fetchall()}
    rows = con.execute(f"SELECT * FROM jobs WHERE project=? AND rover=? AND woken_at IS NULL"
                       f" AND status IN ({','.join('?' * len(job_pool.EVENTS))}) ORDER BY id",
                       (project, slug, *job_pool.EVENTS)).fetchall()
    return [r for r in rows if r["status"] in WAKE_AT_ONCE or r["exp_id"] not in open_]


def due_for_jobs(con) -> set:
    """The rovers with job events to hand over now (see events)."""
    pairs = con.execute(f"SELECT DISTINCT project, rover FROM jobs WHERE rover IS NOT NULL AND woken_at IS NULL"
                        f" AND status IN ({','.join('?' * len(job_pool.EVENTS))})", job_pool.EVENTS).fetchall()
    return {(p, r) for p, r in pairs if events(con, p, r)}


def wake_due() -> list[str]:
    """Start a wake (in the background) for every active rover with job events to hand over (see events) or a message,
    and a free thread."""
    con = job_pool.db()
    due = due_for_jobs(con)
    due |= {(r["project"], r["slug"]) for r in rover.all_rovers()
            if state.read_json(rover.inbox(r["project"], r["slug"]), [])}           # the leader left a message
    started = []
    for project, slug in sorted(due):
        rec = rover.read(project, slug)
        if (not rec or rec.get("status") != rover.ACTIVE or not rec.get("thread_id")
                or rover.launch_failed(rec) or rec.get("turn") or rec.get("interrupted")
                or (rec.get("wake_failures") or 0) >= rover.MAX_WAKE_FAILURES
                or rover.thread_busy(project, slug) or rover.agent_alive(rec)):
            continue
        rover.spawn("_wake", project, slug)
        started.append(f"{project}:{slug}")
    return started


def batch_state(con, project: str, slug: str, rows) -> dict:
    """For each experiment of `rows` whose batch is not over (it still has jobs pending, queued or running): how its
    other jobs stand, {exp_id: {label: count}}. Facts for judging a failure (did the same code already work?)."""
    handed = {r["id"] for r in rows}
    out = {}
    for exp in sorted({r["exp_id"] for r in rows}):
        js = [j for j in con.execute("SELECT * FROM jobs WHERE project=? AND rover=? AND exp_id=?", (project, slug, exp))
              if j["id"] not in handed and j["detail"] not in rover.SELF_CANCELLED]
        if not any(j["status"] in (job_pool.PENDING, *job_pool.ACTIVE) for j in js):
            continue
        counts: dict = {}
        for j in js:
            label = j["status"]
            if j["status"] in job_pool.EVENTS:
                label += " (already sent to you)" if j["woken_at"] else " (will reach you when the batch ends)"
            counts[label] = counts.get(label, 0) + 1
        out[exp] = counts
    return out


def message(rows, notes=(), others=None, interrupted: bool = False, slug: str | None = None) -> str:
    lines = []
    if interrupted:
        journal = f"rovers/{slug}/journal.md" if slug else "journal.md"
        lines.append(f"[cape] Your last turn was interrupted (its process was killed or exited with an error). "
                     f"Before you continue, check {journal}, git status, git log and your experiments and jobs, so that "
                     "you do not submit a job twice.")
    for n in notes:
        if n.get("extend"):
            x = n["extend"]
            proto = f"rovers/{slug}/protocol.md" if slug else "your protocol"
            procedure = f"rovers/{slug}/PROCEDURE.md" if slug else "PROCEDURE.md"
            lines.append(f"[cape] The leader extended your mission (extension {x.get('n')}, {n['at']}): you are active again "
                         "and can submit jobs.\n"
                         f"First reread {procedure} (your research loop): it says where your records go and how to write them.\n"
                         f"On main, {proto} went from version {x.get('from_version')} to {x.get('protocol_version')}. "
                         f"The change, word for word:\n{(x.get('diff') or '').rstrip()}\n"
                         "Continue with the extended mission added to the protocol; when done, run cape land as before.")
        if n.get("text"):
            lines.append(f"[message from the leader, {n['at']}]\n{n['text']}")
    if rows:
        lines.append(f"[cape] Your jobs have results ({state.now()}):")
        for r in rows:
            what = r["status"] + (f" ({r['detail']})" if r["detail"] else "")
            where = f"; run directory {r['run_dir']} (log: log.txt)" if r["run_dir"] else ""
            lines.append(f"- {r['exp_id']} / {r['trial']} / {r['run_id']}: {what}{where}")
        for exp, counts in (others or {}).items():
            lines.append(f"Other jobs of the same experiment {exp}: " + ", ".join(f"{n} {s}" for s, n in sorted(counts.items())))
        lines.append("Collect the records: cape collect --exp <exp_id>. This is an automatic notice from cape: facts only, no analysis.")
    return "\n".join(lines)


def _holder() -> dict:
    """This process, which holds the rover's thread lock for the turn: recorded so a read-only view can tell the
    lock is held without trying it (rover.turn_state(peek=True))."""
    return {"holder_pid": os.getpid(), "holder_started": rover.pid_start_time(os.getpid())}


def start_prompt(slug: str) -> str:
    return f"You are rover {slug}. Read rovers/{slug}/PROCEDURE.md first, then start working by it."


def _run_agent(rec: dict, which: str, prompt: str, header: str, on_start=None, on_thread_id=None) -> tuple[int, str, str]:
    """Run the agent's start or resume command; (exit code, error or "", its output)."""
    ag = rec["agent"]
    cmd = agents.command(ag["agent"], which, thread=rec.get("thread_id"), model=ag.get("model"),
                         effort=ag.get("effort"), prompt=prompt)
    out, tid_seen = [], False
    with open(rover.wake_log(rec["project"], rec["slug"]), "a") as fh:
        fh.write(f"\n===== {state.now()} {header}\n{prompt}\n----- agent output\n")
        fh.flush()
        try:
            p = subprocess.Popen(cmd, cwd=rec.get("worktree") or None, env=agents.environment(rec),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if on_start:
                on_start(p.pid, rover.pid_start_time(p.pid))
            for line in p.stdout:
                fh.write(line)
                fh.flush()
                out.append(line)
                if on_thread_id and not tid_seen:
                    tid = agents.thread_id(ag["agent"], line)
                    if tid:
                        tid_seen = True
                        on_thread_id(tid)
            code = p.wait()
            err = f"exit {code}" if code else ""
        except OSError as e:
            code, err = 127, str(e)
        fh.write(f"===== {state.now()} agent ended: {err or 'ok'}\n")
    return code, err, "".join(out)


def start(project: str, slug: str) -> int:
    with rover.thread_lock(project, slug) as got:
        if not got:
            return 0
        with state.lock():
            rec = rover.read(project, slug)
            if (not rec or rec.get("status") != rover.ACTIVE or rec.get("started_at")
                    or rec.get("thread_id") or rover.launch_failed(rec) or rover.agent_alive(rec)):
                return 0
            rec["turn"] = {"kind": "start", "started_at": state.now(), "pid": None, "pid_started": None, **_holder()}
            rover.write(rec)
        captured = [None]

        def on_start(pid: int, started: str | None) -> None:
            rover.patch_turn(project, slug, pid=pid, pid_started=started)

        def on_tid(tid: str) -> None:
            captured[0] = tid
            rover.patch(project, slug, thread_id=tid)

        code, err, out = _run_agent(rec, "start", start_prompt(slug), "start",
                                    on_start=on_start, on_thread_id=on_tid)
        tid = captured[0] or agents.thread_id(rec["agent"]["agent"], out)
        with state.lock():
            rec = rover.read(project, slug)
            if rec:
                if tid and code == 0:
                    rec.update(turn=None, thread_id=tid, started_at=state.now(), last_woken_at=state.now(),
                               launch_failed=False, interrupted=False)
                else:
                    if tid:
                        rec["thread_id"] = tid
                    reason = (f"first turn: {err}" if tid
                              else f"the agent did not start a thread ({err or 'no thread id in its output'})")
                    rec.update(turn=None, launch_failed=True, wake_failures=rover.MAX_WAKE_FAILURES,
                               last_wake_error=reason)
                rover.write(rec)
    # a failed launch is told to the user by the next tick's notifications (cape.members.mainline.notify), within 60 s
    return 0


def _drop_delivered(cur: list, delivered: list) -> list:
    """Remove the exact notes delivered by this turn while preserving any newer notes added during the turn."""
    if not delivered:
        return cur
    if cur[:len(delivered)] == delivered:
        return cur[len(delivered):]
    rem, kept = list(delivered), []
    for n in cur:
        if n in rem:
            rem.remove(n)
        else:
            kept.append(n)
    return kept


def run(project: str, slug: str) -> int:
    with rover.thread_lock(project, slug) as got:
        if not got:
            return 0
        box = rover.inbox(project, slug)
        with state.lock():
            rec = rover.read(project, slug)
            if (not rec or rec.get("status") != rover.ACTIVE or not rec.get("thread_id")
                    or rover.agent_alive(rec)):
                return 0
            con = job_pool.db()
            rows = events(con, project, slug)
            notes = state.read_json(box, []) or []
            if not rows and not notes:
                return 0
            ids = [r["id"] for r in rows]
            others = batch_state(con, project, slug, rows)
            was_interrupted = bool(rec.get("launch_failed") or rec.get("turn") or rec.get("interrupted"))
            # jobs.woken_at and inbox are updated only when the turn ends cleanly (code == 0), so a killed turn never
            # loses job results or leader messages
            rec.update(turn={"kind": "wake", "started_at": state.now(), "pid": None, "pid_started": None, **_holder()},
                       interrupted=was_interrupted)
            rover.write(rec)

        def on_start(pid: int, started: str | None) -> None:
            rover.patch_turn(project, slug, pid=pid, pid_started=started)

        code, err, _ = _run_agent(rec, "resume",
                                  message(rows, notes, others, interrupted=was_interrupted, slug=slug),
                                  f"wake: {len(rows)} event(s), {len(notes)} message(s)",
                                  on_start=on_start)
        with state.lock():
            rec = rover.read(project, slug)
            if code == 0:
                if ids:
                    con = job_pool.db()
                    con.execute(f"UPDATE jobs SET woken_at=? WHERE id IN ({','.join('?' * len(ids))})",
                                (state.now(), *ids))
                    con.commit()
                state.write_json(box, _drop_delivered(state.read_json(box, []) or [], notes))
                if rec:
                    rec.update(turn=None, wake_failures=0, last_wake_error=None,
                               launch_failed=False, interrupted=False, last_woken_at=state.now())
                    if not rec.get("started_at"):
                        rec["started_at"] = state.now()
                    rover.write(rec)
            else:
                if rec:
                    rec.update(turn=None, wake_failures=(rec.get("wake_failures") or 0) + 1,
                               last_wake_error=err, interrupted=was_interrupted)
                    rover.write(rec)
    return 0
