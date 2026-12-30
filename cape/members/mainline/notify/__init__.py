"""What needs you now, and telling you once.

`needs()` derives, by fixed rules from the Job Pool and the rover records, the facts you must act on next. Each has
a key that names the event, so the same event is one key: `cape tower` lists them all under NEEDS YOU (they stay
until the state changes: you handled them), and `run()` (each tick) sends each new key once through the sender
`~/.cape/notify.json` names, `{"sender": "<name>", "secrets": "<file>"}`, a module `cape/members/mainline/notify/<name>.py` with
`send(text, secrets)`. No config: nothing is sent. Sent keys are in the Pool database, table `notifications`; the
first run with a config records what already needs you without sending it, so old events are not sent at all.

    a mainline experiment's jobs all ended (none pending, queued or running) and it is not concluded or abandoned
    a rover failed to launch (no thread), landed, cannot be woken (wake failures at the limit), or is idle
    the Job Pool does not run on its own (the tick is late)
"""
from __future__ import annotations

import datetime as dt
import importlib
import json
from pathlib import Path

from cape import state

MAX_SEND = 3                 # attempts per event, then it stays in NEEDS YOU only
IDLE_HOURS = 6
TICK_LATE_MINUTES = 5        # launchd runs `cape job-pool tick` every 60 s; later than this, it is not running
BASELINE = "__baseline__"

SCHEMA = """
CREATE TABLE IF NOT EXISTS notifications (
    key TEXT PRIMARY KEY, text TEXT NOT NULL, first_at TEXT NOT NULL,
    sent_at TEXT, attempts INTEGER NOT NULL DEFAULT 0, error TEXT
);
"""


def _age_h(iso: str | None) -> float | None:
    if not iso:
        return None
    return (dt.datetime.now().astimezone() - dt.datetime.fromisoformat(iso)).total_seconds() / 3600


def _item(key: str, what: str, project: str, say: str, text: str) -> dict:
    """One fact: `text` is the whole of it on one line (notifications, monitor/); what, project and say are its parts."""
    return {"key": key, "text": text, "what": what, "project": project, "say": say}


def pool_late() -> dict | None:
    """The Job Pool does not run on its own: its last tick is older than TICK_LATE_MINUTES (or never was)."""
    from cape.lab_infra import job_pool
    f = job_pool.last_tick_file()
    last = f.read_text().strip() if f.exists() else None
    age = _age_h(last)
    if age is not None and age * 60 <= TICK_LATE_MINUTES:
        return None
    when = f"last ran {last}" if last else "never ran"
    say = (f"not running on its own (`cape job-pool tick` {when}): no job is started or "
           "followed and no rover is woken. Set its timer again: run install.sh in the cape repository")
    return _item(f"pool-late:{last or 'never'}", "the Job Pool", "", say, f"the Job Pool is {say}")


def _rover_needs(r: dict, active_jobs: list, peek: bool = False) -> dict | None:
    from cape.members import rover
    name, base = f"{r['project']}:{r['slug']}", f"rover:{r['project']}:{r['slug']}"
    if r.get("status") == "landed":
        return {"key": f"{base}:landed:{r.get('landed_at')}",
                "text": f"rover {name}: landed, waiting for you to review it (skill command-rovers)"}
    if r.get("status") != rover.ACTIVE:
        return None
    slug, log = r["slug"], rover.wake_log(r["project"], r["slug"])
    ts = rover.turn_state(r, peek)
    if ts == "orphaned":
        turn = r["turn"]
        return {"key": f"{base}:agent-orphaned:{turn.get('started_at')}:{turn.get('pid')}",
                "text": f"rover {name}: background wrapper stopped while agent process (pid {turn['pid']}) is still "
                        f"running; wait for it to finish before resuming; see {log}"}
    if rover.first_turn_broken(r, peek):
        why = r.get("last_wake_error") or "first turn interrupted"
        has_work = bool(rover.work_reasons_for_rec(r, readonly=peek))
        if has_work and r.get("thread_id"):
            hint = f"already has work — resume with `cape tell {slug} \"...\"` (or `cape abort` + `cape salvage`)"
        elif has_work:
            hint = (f"no thread id and already has work — cannot resume; commit any uncommitted files in "
                    f"{r.get('worktree')} if needed, then use `cape abort {slug}` + `cape salvage {slug}`")
        else:
            hint = f"fix the cause and relaunch with `cape launch {slug}`"
        return {"key": f"{base}:launch-failed:{r.get('launched_at')}",
                "text": f"rover {name}: failed to launch ({why}) — {hint}; see {log}"}
    if ts == "interrupted" or r.get("interrupted"):
        when = (r.get("turn") or {}).get("started_at") or r.get("last_woken_at") or r.get("launched_at")
        return {"key": f"{base}:turn-interrupted:{when}",
                "text": f"rover {name}: last turn was interrupted (process exited unexpectedly) — "
                        f"resume with `cape tell {slug} \"...\"`; see {log}"}
    if (r.get("wake_failures") or 0) >= rover.MAX_WAKE_FAILURES:
        return {"key": f"{base}:wake-failed:{r.get('last_woken_at')}",
                "text": f"rover {name}: waking failed {r['wake_failures']} times ({r.get('last_wake_error')}) — "
                        f"resume with `cape tell {slug} \"...\"`; see {log}"}
    mine = [j for j in active_jobs if j["project"] == r["project"] and j["rover"] == r["slug"]]
    journal = Path(r.get("worktree") or "/nonexistent") / "rovers" / r["slug"] / "journal.md"
    touched = [t for t in (r.get("last_woken_at"), r.get("launched_at")) if t]
    if journal.exists():
        touched.append(dt.datetime.fromtimestamp(journal.stat().st_mtime).astimezone().isoformat(timespec="seconds"))
    if (mine or not touched or ts in ("running", "spawning")
            or (not peek and rover.thread_busy(r["project"], r["slug"])) or rover.agent_alive(r)):
        return None
    last = max(touched, key=lambda t: dt.datetime.fromisoformat(t))
    if _age_h(last) < IDLE_HOURS:
        return None
    return {"key": f"{base}:idle:{last}",
            "text": f"rover {name}: idle ({_age_h(last):.0f}h): no job, thread not running (skill command-rovers)"}


def _experiment_needs(jobs: list) -> list:
    """Mainline experiments whose jobs have all ended and that are not concluded or abandoned."""
    from cape.lab_infra.clusters.interface import ACTIVE
    from cape.lab_infra.job_pool import PENDING
    from cape.lab_infra.records import model
    out, groups = [], {}
    for j in jobs:
        if not j["rover"]:
            groups.setdefault((j["project"], j["root"], j["exp_id"]), []).append(j)
    for (project, root, exp_id), js in sorted(groups.items()):
        if any(j["status"] in (PENDING, *ACTIVE) for j in js):
            continue
        try:
            status = model.find_exp(Path(root), exp_id).get("status")
        except Exception:                      # the checkout moved or the record is gone: still a fact for you
            status = None
        if status in ("concluded", "abandoned"):
            continue
        counts: dict = {}
        for j in js:
            counts[j["status"]] = counts.get(j["status"], 0) + 1
        what = ", ".join(f"{n} {s}" for s, n in sorted(counts.items(), key=lambda x: (x[0] != "done", x[0])))
        last = max(j["id"] for j in js)        # a later batch of the same experiment has a later job: a new event
        say = f"all its mainline jobs ended ({what}), no conclusion yet → skill conduct-experiments"
        out.append(_item(f"exp:{project}:{exp_id}:job{last}", f"experiment {exp_id}", project, say,
                         f"experiment {exp_id} ({project}): {say}"))
    return out


def needs(peek: bool = False) -> list:
    """Every fact that needs you now, [{key, text, what, project, say}] (_item), in a stable order: the Pool first, then experiments, rovers.
    peek: change nothing and take no lock (the Pool read-only, rovers by rover.turn_state(peek=True)), for a
    read-only view (monitor/); the same facts as without it."""
    from cape.lab_infra import job_pool
    from cape.members import rover
    from cape.lab_infra.clusters.interface import ACTIVE
    out = []
    late = pool_late()
    if late:
        out.append(late)
    jobs = job_pool.jobs(readonly=peek)
    out += _experiment_needs(jobs)
    active = [j for j in jobs if j["status"] in ACTIVE + (job_pool.PENDING,)]
    for r in rover.all_rovers():
        item = _rover_needs(r, active, peek)
        if item:
            say = item["text"][len(f"rover {r['project']}:{r['slug']}: "):]
            out.append(_item(item["key"], f"rover {r['slug']}", r["project"], say, item["text"]))
    return out


def config() -> dict | None:
    f = state.home() / "notify.json"
    if not f.exists():
        return None
    cfg = json.loads(f.read_text())
    return cfg if isinstance(cfg, dict) and cfg.get("sender") else None


def deliver(cfg: dict, text: str) -> None:
    """Send one line through the configured sender. Raises on failure."""
    sender = importlib.import_module(f"{__name__}.{cfg['sender']}")
    sender.send(text, str(Path(cfg.get("secrets") or "").expanduser()))


def run(items: list | None = None) -> list:
    """Send each new event once (retried up to MAX_SEND times on failure). Returns the keys sent now."""
    from cape.lab_infra import job_pool
    cfg = config()
    if not cfg:
        return []
    items = needs() if items is None else items
    con = job_pool.db()
    con.executescript(SCHEMA)
    now = state.now()
    if not con.execute("SELECT 1 FROM notifications WHERE key=?", (BASELINE,)).fetchone():
        # first run with a config: what needs you already is recorded, not sent
        con.execute("INSERT INTO notifications (key, text, first_at, sent_at) VALUES (?, ?, ?, ?)",
                    (BASELINE, "first run: events before this were not sent", now, now))
        con.executemany("INSERT OR IGNORE INTO notifications (key, text, first_at, error) VALUES (?, ?, ?, ?)",
                        [(i["key"], i["text"], now, "before notifications were set up: not sent") for i in items])
        con.execute("UPDATE notifications SET attempts=? WHERE error IS NOT NULL AND sent_at IS NULL", (MAX_SEND,))
        con.commit()
        return []
    con.executemany("INSERT OR IGNORE INTO notifications (key, text, first_at) VALUES (?, ?, ?)",
                    [(i["key"], i["text"], now) for i in items])
    con.commit()
    sent, current = [], {i["key"] for i in items}
    for row in con.execute("SELECT * FROM notifications WHERE sent_at IS NULL AND attempts < ? ORDER BY first_at",
                           (MAX_SEND,)).fetchall():
        if row["key"] not in current:          # no longer true (handled meanwhile): nothing to tell
            continue
        try:
            deliver(cfg, f"[cape] {row['text']} (to do: see cape tower)")
            con.execute("UPDATE notifications SET sent_at=?, attempts=attempts+1, error=NULL WHERE key=?",
                        (state.now(), row["key"]))
            sent.append(row["key"])
        except Exception as e:                 # a sender failing must not stop the tick
            con.execute("UPDATE notifications SET attempts=attempts+1, error=? WHERE key=?",
                        (f"{type(e).__name__}: {e}", row["key"]))
        con.commit()
    return sent
