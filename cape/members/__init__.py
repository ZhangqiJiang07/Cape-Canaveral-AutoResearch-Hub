"""The members: the protocol a rover goes out with, the rover itself (rover/), and what the mainline does with rovers
and tells you (mainline/). Built on cape.lab_infra; rover/ never imports mainline/.

submit and tick here are what `cape submit` and `cape job-pool tick` run: the Job Pool's own operation, with what
only the members know (a rover's account, whether it may take the mainline's slot, waking it) handed in."""
from __future__ import annotations

from pathlib import Path


def submit(start, exp_id: str, trial: str, command: str, cluster: str | None = None,
           resources: dict | None = None, commit: str | None = None, env: str | None = None) -> dict:
    """Put a run in the Job Pool; a rover's run with its account (checked under the shared lock)."""
    from cape.config import Project
    from cape.lab_infra import job_pool
    from cape.lab_infra.records import model
    from cape.members import rover
    checkout = model.checkout_of(Path(start))
    slug = model.rover_here(checkout)
    account = (lambda: rover.account(Project.load(checkout), slug)) if slug else None
    return job_pool.submit(checkout, exp_id, trial, command, cluster, resources, commit, account=account, env=env)


def tick(wake: bool = True) -> dict | None:
    """One round of the Job Pool; then (wake) start a wake for every rover with something to hand over.
    None if another tick holds the lock."""
    from cape.lab_infra import job_pool
    from cape.members import rover
    from cape.members.rover import wake as waking
    t = job_pool.tick(lends_mainline_slot=rover.lends_mainline_slot)
    if t is not None:
        t["woken"] = waking.wake_due() if wake else []
    return t
