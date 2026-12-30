# Changelog

Versions follow [Semantic Versioning](https://semver.org). Before 1.0, formats and commands may still change.

## 0.1.0-beta.1 (2026-12-30)

The first beta: one researcher can run a project with it from question to accepted conclusion, on their own and with
rovers.

### What it does

- **Experiments with records.** One folder per experiment in your project's git: the plan, every run's commit, command,
  status, time and cost, and the conclusion. `cape exps` keeps them, and will not mark one concluded without a conclusion.
- **One Job Pool** in front of this computer and Slurm clusters, shared by all your projects, with budgets and a free lane.
  A run uses exactly one pushed commit, and can pick its environment (`cape submit --env`).
- **Rovers**: agents that research alone on a branch of their own, within a scope and a budget. `cape` launches them, wakes
  them when their jobs end, refuses a landing with loose ends, and brings them home (`catch`, `salvage`, `extend`).
- **Two research loops**: `improve_method` (a better method, and why it is better) and `meet_spec` (exactly what you
  specified, with proof for every criterion).
- **Four skills for your assistant**, to register a cluster, bring a project in, run experiments and command rovers; and
  `cape-lab-infra`, the guide to `cape` for every agent.
- **Views**: `cape tower`, `cape jobs`, a read-only monitor page, and Feishu notifications.
- **One installer**, `install.sh`, for macOS and Linux.

### Known limits

Written and tested with stand-ins, but not yet used for real:

- The `meet_spec` loop has not flown with a real agent.
- `cape extend` has not been used on a real rover.
- Claude Code as a rover. Rovers have flown on the Codex CLI only.
- A rover making an environment of its own on a cluster. This needs a network for `pip` where it runs, and `conda` in jobs.
- `install.sh` and its timer on Linux.

By design, or not done yet:

- Rovers run without a sandbox or approval prompts. The scope is checked when a rover comes back, not enforced in flight.
- The budget caps compute, not agent tokens.
- `cape` must run on a computer that stays awake: its timer wakes the rovers.
- Each rover leaves about 40 MB of agent files in `~/.cape/rovers/`.
- Clusters: Slurm, or this computer. Notifications: Feishu only.
- The design documents in `docs/` are in Chinese.
