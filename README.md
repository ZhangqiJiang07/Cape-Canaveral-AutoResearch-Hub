<h1 align="center">
  <img src="docs/assets/logo.svg" width="44" align="absmiddle" alt="Cape Canaveral logo">
  Cape Canaveral: Do Your Research Projects as a PI
</h1>

<p align="center">
  English | <a href="README.zh-CN.md">中文</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.9%2B%20(stdlib%20only)-3776AB?style=flat-square" alt="Python 3.9+ standard library only">
  <img src="https://img.shields.io/badge/platform-macOS%20%7C%20Linux-lightgrey?style=flat-square" alt="macOS and Linux">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green?style=flat-square" alt="MIT License"></a>
</p>

<p align="center">
  <em>Cape Canaveral is a <strong>human-in-the-loop AutoResearch</strong> workflow for <strong>one person and their agents</strong>.</em>
</p>

<p align="center">
  <img src="docs/assets/how-it-works.svg" width="100%" alt="How Cape Canaveral works: at mission control, your assistant packs the protocol and the codebase into one payload and loads it onto a rocket fuelled with budget; cape launch carries a rover to the Agent Workplace, where rovers work in parallel on different questions; their jobs queue in the Job Pool, which sends each to the next free GPU slot on your clusters, and the facts wake the rovers; a rover comes home with cape land; you and your assistant audit it with cape inspect, and cape catch merges its code into main and its findings into the knowledge base.">
</p>

<p align="center">
  <a href="#-install">Install</a> ·
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-whats-included">What's included</a> ·
  <a href="#-how-it-works">How it works</a> ·
  <a href="#-before-you-use-it-limitations">Before you use it</a> ·
  <a href="#-roadmap">Roadmap</a> ·
  <a href="#-feedback">Feedback</a>
</p>

## 💡 Why Cape Canaveral?

- **Stay in CONTROL of your project.** Fully autonomous idea-to-paper AutoResearch workflows move fast, but the project stops being yours—it keeps changing until you can no longer explain why it looks the way it does. Here, **you steer the research and break it down. At any time, you can pack up an iterative, auditable sub-task and hand it to an agent (a `ROVER`) to work through on its own.** The `ROVER` keeps going until it has an answer, then comes back with a report, the experiments behind it, and code you can merge. Nothing it finds enters your project until you accept it.

- **Build the Infra, not the Harness.** Borrowed from [FreeHand](https://github.com/microsoft/FreeHand): agents don't need an elaborate harness telling them how to think. Actually, they need **a good Lab Environment**: compute they can use, records they can build on, clear limits, and a trail anyone can audit. That is where the work in this project goes. How a rover does its research is one light Markdown file ([`procedure.md`](research_loops/improve_method/procedure.md)) you can replace.

## ✨ Features

1. **Hand over a question, not a to-do list.** A mission ([`protocol.md`](skills/command-rovers/templates/protocol.md)) specifies the question, how the answer will be judged, the files in scope, and the compute budget. The rover figures out the path itself.
2. **Explore multiple questions in parallel.** Each rover works in its own Git worktree, so rovers stay out of each other's way, and out of your working directory.
3. **No agent sits idle waiting for a GPU.** A rover submits its jobs and stops. When they finish (or fail), cape wakes it in the same session with the facts.
4. **One queue for all your compute.** Jobs from every project share a single Job Pool across your local machine and Slurm clusters. It reserves a slot for your own mainline work and refuses any rover job that could exceed its budget.
5. **Results you can trace back to source.** Every run records its commit, command, timing, and cost. Plans, conclusions, and lessons are plain files versioned in your project's Git repo, so "did we try this?" always has a cited answer.

<p align="center">
  <img src="docs/assets/monitor.png" width="100%" alt="The monitor's page of one rover: in turn 1 it submits two jobs and stops; in turn 2 cape wakes it, it collects both runs, writes its report and lands. The side panel shows its time, cost, tokens and changed files.">
  <br><sub>A real Codex rover in the local monitor. It submitted two jobs and ended its turn (T1); once they finished, <code>cape</code> woke it to collect the results, write its report, and land (T2).</sub>
</p>

## 📦 Install

**Requirements**
- macOS or Linux with **Python 3.9+** and **git**
- A coding agent such as Claude Code, Codex, or Antigravity. *Rovers currently run on the Codex CLI, so sign in first (`codex login`).*

```bash
git clone https://github.com/ZhangqiJiang07/Cape-Canaveral-AutoResearch-Hub.git ~/cape-canaveral
~/cape-canaveral/install.sh
```

`install.sh` requires no root privileges: it symlinks `cape` into `~/.local/bin/`, links the skills into each detected coding agent, and installs a 60-second background timer (`launchd` on macOS, `cron` on Linux) to drive the Job Pool.

Run `cape tower` to verify the setup. All local state lives in `~/.cape/`.

**(Optional) Notifications**

`cape` can send you a Feishu message when something needs you: a rover landed, stalled or failed to launch, an experiment's jobs have all ended, or the Job Pool has stopped. Each is sent once. Without this, they wait in `cape tower`.

<details>
<summary>Set up Feishu notifications</summary>

1. In Feishu, create a group (a group with just yourself works): **Group Settings → Bots → Add Custom Bot**, enable **Signature verification** under Security Settings, and copy the webhook URL and signing secret.
2. Create a secrets file readable only by you and edit it in an editor (avoid passing secrets on the command line so they stay out of your shell history):

   ```bash
   mkdir -p ~/.cape && install -m 600 /dev/null ~/.cape/feishu.json && ${EDITOR:-nano} ~/.cape/feishu.json
   ```

   File contents (omit `secret` if signature verification is disabled):

   ```json
   {"webhook": "https://open.feishu.cn/open-apis/bot/v2/hook/<your-token>", "secret": "<signing-secret>"}
   ```

3. Point `cape` to Feishu and your secrets file:

   ```bash
   echo '{"sender": "feishu", "secrets": "~/.cape/feishu.json"}' > ~/.cape/notify.json
   ```

The first tick marks any pre-existing items as already seen so only new events are sent. Failed deliveries are retried up to 3 times and logged in the Job Pool database's `notifications` table. Senders live in `cape/members/mainline/notify/`; the repository never stores secrets or webhook URLs.

</details>

## 🚀 Quick start

> [!TIP]
> **No GPU cluster handy?** Try the small demo project in [`examples/`](examples/README.md) on your own computer. Its code needs only Python's standard library; flying its rover also needs the Codex CLI, signed in. The mission itself takes about 4 minutes, after setup.

After installing, open a new conversation with your coding assistant and run the prompts below. *(In Codex, use `$` instead of `/` for skills.)*

### Step 1: Register a GPU cluster

Give your assistant your SSH login and whatever cluster documentation you have (a link, a file, or an email from your admins):

```text
/register-clusters I log in with: ssh <mycluster_name>. Its documentation: https://...
```

> **Prerequisites:** Passwordless SSH login, plus Python 3 and `git` available on the cluster. *Your assistant will ask you* for details the cluster does not say itself, usually the price of a GPU-hour, how many jobs you may run at once, and what is forbidden.

### Step 2: Onboard your project

```text
/onboard-projects Bring <project_path> into cape, on cluster <mycluster_name>.
```

Onboarding finishes with a **preflight check**: a small test job that proves the cluster, code, and environment work together, followed by a GO / NO-GO checklist. No rover can launch until preflight passes.

> **Prerequisites:** A Git repo pushed to an `origin` reachable from the cluster; a working environment on the cluster (conda, venv, modules, or container); and a storage path with room for data and run outputs. *Your assistant may suggest small code adjustments* so jobs read from `$DATA_ROOT/data/` and write to `$TRAINING_DIR` and `$CHECKPOINT_DIR`.

### Step 3: Launch a rover

> [!WARNING]
> **A rover runs in a forked Git worktree without a sandbox or approval prompts.** It can perform any action your user account can. Only use it on a machine and account where that is acceptable.

```text
/command-rovers I want a rover to find out whether ... Write the mission with me.
```

You decide the question, the number that answers it and how good is good enough, the run it starts from, the files it may change, and how much compute it may spend.

### Step 4: Watch it, or don't

You can close the conversation. The rover carries on for as long as this computer stays awake. To check on it, run:

```bash
# One-screen overview: items needing your attention, active jobs, and rovers
cape tower
```

Or open the read-only monitor page, which shows every step of every rover:

```bash
# Opens at http://127.0.0.1:8765
cd ~/cape-canaveral && python3 -m monitor
```

### Step 4.5: (Optional) Steer a rover in flight

<details>
<summary>Intervention: Rovers work independently, but you can intervene at any point.</summary>

Send a message to share an idea or adjust its course:

```text
/command-rovers Tell the rover lower-loss to ...
```

It reads the message the next time it wakes, or right away if it is only waiting for jobs.

</details>

<details>
<summary>Cancel: If the question is no longer relevant or the rover went down the wrong path, call it back.</summary>

```text
/command-rovers Call the rover lower-loss back.
```

This cancels its jobs and ends the mission. Its branch and records stay, so you can still keep what is useful.

</details>

### Step 5: Review and catch the rover

Once the rover lands:

```text
/command-rovers The rover lower-loss has landed. Review it with me.
```

Your assistant goes through the report with you, checks its numbers against the run records, and points out any file changed outside the agreed scope. Then you choose:
- **`catch`** to merge its code and records into `main`,
- **`salvage`** to keep only the records, without the code,
- **`extend`** to send it further, in the same session.

### Step X: Working directly on the mainline

On your own mainline you work the same way, one experiment at a time, with the same Job Pool and knowledge base:

```text
/conduct-experiments Let's test whether ...
/conduct-experiments What did we conclude about ...?
```

## 🧰 What's included

Three things: **skills**, which your assistant uses to work with you; **research loops**, which rovers follow when they work alone; and the **lab infra**, which you, your assistant and the rovers all use through one command, `cape`.

### 1. Skills

| &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;Skill&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; | What it does with you |
|---|---|
| `/register-clusters` | Registers a cluster by inspecting what it offers, asking for what it cannot discover, and writing its configuration and rules. Also updates or removes clusters. |
| `/onboard-projects` | Brings a project into the lab and runs a preflight check proving the cluster, code, and environment work together. Also unregisters projects. |
| `/conduct-experiments` | Guides a mainline experiment from design to conclusion and clean-up, and answers "did we try this before?" with cited records. |
| `/command-rovers` | Drafts a rover's mission with you, launches it, relays messages in flight, and reviews everything it brings back. |
| `/cape-lab-infra` | Operating guide to the `cape` CLI for your assistant and every rover (loaded automatically as needed). |

### 2. AutoResearch Loops

Each rover follows a **research loop**: a small folder of plain text describing how to carry out one style of research. Your assistant selects the right loop when drafting the mission with you:

| Research loop | What the rover brings back |
|---|---|
| [`improve_method`](research_loops/improve_method/README.md) | A better method and an explanation of why it works, explored freely within its budget. |
| [`meet_spec`](research_loops/meet_spec/README.md) | Exactly what you specified (e.g., a reproduced baseline, a completed ablation table, or a cleaned dataset), with evidence for every acceptance criterion. |

You can customize these loops or add your own.

### 3. Lab Infra

The lab has three pillars, all accessed through `cape`. It records facts and enforces hard limits; whenever it refuses an action, it explains why and what to do next for agents. Commands marked 🔒 are the mainline's: `cape` refuses them to a rover.

#### Knowledge Base

Everything the project knows lives as plain files in Git under `exps/`: one folder per experiment (plan, run records, conclusion), a generated index (`INDEX.md`), accepted lessons (`LESSONS.md`), and environments validated on each cluster (`ENV.md`).

| Command | What it does |
|---|---|
| `cape init` 🔒 | Bring a project into the lab, or remove it with `--remove`. |
| `cape exps new`, `set` | Create and update experiment records (`concluded` requires a conclusion; `abandoned` requires a reason). |
| `cape exps list`, `check` | List experiments and verify that every record is complete. |
| `cape collect` | Pull a run's metrics and logs back into `exps/`, alongside its commit, status, timing, and cost. |
| `cape exps archive`, `clean` 🔒 | Archive an experiment; remove its large artifacts on the cluster (lists them first). |

#### Clusters and the Job Pool

A **cluster** is any execution target: your local machine or a Slurm cluster. To the lab, it is simply a config file (login, slots, pricing) and a rules document for agents. The **Job Pool** sits in front of all clusters as a single queue shared across your projects—dispatching jobs to free slots while reserving one slot for your mainline work.

| Command | What it does |
|---|---|
| `cape cluster show` | Show a cluster's slots, pricing, limits, and rules. |
| `cape submit` | Queue a run for a pushed commit. Refuses rover runs that could exceed budget. `--free` targets a cluster's free, preemptible queue. |
| `cape jobs` | Show queued, running, and recently finished jobs. |
| `cape cancel` | Withdraw or cancel a run (rovers can only cancel their own). |

#### Rover Control

Each **rover** is an autonomous agent on its own Git branch and worktree. The lab launches it, wakes it when jobs complete or fail, and enforces the cluster and budget declared on `main` (so a rover cannot edit its own limits). If a rover needs an extra package, it can clone a shared environment into a private one without modifying the shared environment.

| Command | What it does |
|---|---|
| `cape launch` 🔒 | Launch a rover (requires a preflight-verified environment). |
| `cape tell`, `abort` 🔒 | Leave a message for a rover, or call it back and cancel its jobs. |
| `cape land` | Used by the rover to finish its mission; refused until the report is written, commits are pushed, and all runs are collected. |
| `cape inspect` | Summarize facts for review: total spend, experiments run, code diff, and files changed outside scope. |
| `cape catch`, `salvage` 🔒 | Merge a rover's code and records into `main`, or keep only the records. |
| `cape extend` 🔒 | Send a landed rover back out in the same session. |

## 🧭 How it works

### The map

<p align="center">
  <img src="docs/assets/who-does-what.svg" width="100%" alt="On the left the mainline: you and your assistant. On the right the rovers: agents that do research alone, each on one mission. Between them the lab, with rover control, the Job Pool, the clusters and the knowledge base. A big loop runs through all of them: a mission goes from you through rover control to a rover, its report comes back to the knowledge base as a claim, your review moves it to main, and that knowledge leads to your next question. Inside it is the rover's small loop: experiments go to the Job Pool, run on the clusters, and the results come back; try, learn, repeat.">
</p>

- **The mainline** is you and your assistant (Claude Code, Codex, Antigravity, ...). You decide which questions matter and what to accept. Your assistant runs experiments with you, one at a time, and prepares each rover's mission and review.
- **A rover** is an agent that works independently on one question or well-defined deliverable, following a [research loop](#2-autoresearch-loops). It cannot merge its own work: `cape` refuses that command to a rover.
- **The lab** is the `cape` CLI. It records facts and enforces limits, never calls an LLM, and never judges research quality. See [Lab Infra](#3-lab-infra) for its components and commands.

The black arrows are the big loop: one mission, from your question to accepted knowledge, which leads to the next question. The orange arrows are the small loop inside it: a rover trying one experiment after another.

The map follows a rover. Your own experiments, run with your assistant, use the same Job Pool, clusters and knowledge base, and leave the same records. What a rover writes is a *claim* on its own branch, until you move it to `main`.

### Stage 1: Launch

<p align="center">
  <img src="docs/assets/mission-launch.svg" width="100%" alt="1: you tell your assistant what you want to know. 2: it reads exps/INDEX.md and LESSONS.md on main, and drafts the protocol with you. 3: once you agree, cape launch, with rovers/slug/protocol.md on main. 4: rover control checks that the environment works and the budget is set, then starts the rover on a branch of its own, with PROCEDURE.md, the loop to follow.">
</p>

A mission is defined in a single file: `rovers/<slug>/protocol.md`. `cape` always reads the copy on `main`, so a rover cannot give itself a larger budget or another cluster. The rover starts with that protocol and `PROCEDURE.md` (its research loop), working on branch `rover/<slug>` inside a sibling worktree (`<project>.rovers/<slug>/`).

### Stage 2: Explore

<p align="center">
  <img src="docs/assets/mission-explore.svg" width="100%" alt="The rover goes round a loop. 1: it writes plan.md and the code of one experiment, submits runs of pushed code within its budget, and sleeps. 2: the Job Pool sends each run to the next free slot on a cluster, where it runs in a read-only copy of its commit. 3: rover control wakes the rover with the facts. 4: it collects the metrics, log.txt and run_state.json into the experiment's folder and analyses them. 5: it writes conclusion.md on its own branch, and plans the next experiment, until the mission is done.">
</p>

The rover goes round this loop until its mission is done. Each round is one experiment with a folder of its own: `plan.md` before the runs, their records under `trials/`, `conclusion.md` after them. You can close the conversation, as long as the computer stays awake. To step in, leave the rover a message (`cape tell`) or call it back (`cape abort`).

A rover never waits awake. This is what wakes it:

<p align="center">
  <img src="docs/assets/rover-wakes.svg" width="100%" alt="An example with three jobs of one experiment. When job A is done, nothing happens, because the others still run. When job B fails, the rover is woken at once and finds out why. When job C, the last one, is done, the rover is woken to collect and conclude.">
</p>

### Stage 3: Return

<p align="center">
  <img src="docs/assets/mission-return.svg" width="100%" alt="1: the rover lands with report.md, which cape refuses until the report and the journal are written, all work is pushed and all runs are collected. 2: you are notified. 3: your assistant checks each number in the report against its run's records, and each change against the agreed scope. 4: you endorse or reject each conclusion and decision; the lessons you accept go to exps/LESSONS.md. 5: cape catch merges the branch into main and rebuilds exps/INDEX.md; or you salvage the records only, or extend the mission.">
</p>

The final report is also a single file: `rovers/<slug>/report.md`. This is where claims become vetted project knowledge. Reported numbers are cross-checked against collected run files rather than taken from agent memory. Conclusions you do not endorse remain explicitly marked as agent claims. Failed experiments are preserved too, preventing repeated dead ends—and the next mission starts by reading all of it.

The message in step 2 needs [notifications](#-install). Without them, a landed rover waits for you in `cape tower`.

### The files behind it

Everything above is stored as plain files in your project's Git repo—no external database to export, nothing buried in chat history.

| File | What it is | Written by |
|---|---|---|
| **Mission** (`rovers/<slug>/`) | | |
| `protocol.md` | The mission: a header `cape` reads (scope, cluster, environment, budget) and the goal and how it is judged; then background, known pitfalls, constraints | Your assistant, with you, before launch |
| `PROCEDURE.md` | The research loop the rover follows. | `cape launch`, from [`research_loops/`](research_loops) |
| `journal.md` | What the rover did and why, in order of time, and every decision it made for you | The rover, as it goes |
| `report.md` | The answer, supporting evidence, ruled-out directions, and which code to merge. | The rover, before landing |
| **Experiment** (`exps/…/<exp_id>/`) | | |
| `experiment.yaml` | Question, status, one-line conclusion, and whether you endorsed it. | `cape exps` |
| `plan.md` | What will be run and how the outcome will be judged. | Whoever runs it, before the first job |
| `trials/<trial>/<run_id>/` | One run: `run_manifest.json` (command, commit, times), `log.txt`, `run_state.json` (status, cost), and the project's own metrics files | `cape collect` |
| `conclusion.md` | The verdict, with every number cited back to its file. | Whoever ran it, after collecting results |
| **Project knowledge** (`exps/`) | | |
| `INDEX.md` | Every experiment summarized in one table. | `cape`, generated from records |
| `LESSONS.md` | The lessons you accepted, one sentence each, with the experiment they come from | Your assistant, once you agree |
| `ENV.md` | Environments verified to work on each cluster. | Your assistant at onboarding; a rover for any private env it creates |

### How firm each limit is

| How firm | Limits |
|---|---|
| **Refused on the spot** | Going over the compute budget, running unpushed code, using another cluster, landing with loose ends, the mainline's commands |
| **Checked when it comes back** | Files changed outside the mission's scope: you allow each by name before a catch |
| **Written instructions only** | Not logging in to a cluster by hand, not touching `main` or another rover's branch, not deleting data |

Take the last row seriously: a rover has no sandbox, and `cape` guards its own door, not the whole computer. See [Before you use it](#-before-you-use-it-limitations).

## 🚧 Before you use it (Limitations)

Cape Canaveral is young (`0.1.0-beta.1`). It was built for one researcher's daily work, and formats and commands may still change.

- **Rovers run without a sandbox or approval prompts**, because nobody is there to approve. A rover can do whatever your user account can. The protocol's scope is checked when the rover comes back, not enforced while it works. Use a machine and an account where that is acceptable.
- **The budget caps compute, not agent tokens.** A rover also uses your Codex or Claude plan.
- **What has been tried:** Codex rovers have flown 8 missions, on toy projects and on a real research project. `meet_spec`, `cape extend` and the Claude Code adapter for rovers are written and have tests, but have not flown yet. Everything so far was run on macOS; on Linux, `install.sh` and its `cron` timer are tested only with stand-ins, not on a real machine.
- **Notifications** go to Feishu only.

## 📍 Roadmap

**Done**

- [x] The mainline: an experiment from design to clean-up, with its records
- [x] The rover's full trip: launch, wake-ups, land, inspect, catch or salvage; it resumes after an interrupted turn
- [x] One Job Pool with budgets and a free lane, on this machine and on a real Slurm cluster
- [x] The read-only monitor, the control tower and notifications
- [x] Two research loops: `improve_method` and `meet_spec`

**Next: memory for very long missions**

- [ ] Design a memory mechanism for extremely long-horizon exploration.

**Then: several rovers on one question**

- [ ] Launch several rovers at once, each from a deliberately different direction
- [ ] Let them read each other's experiments, passed on as facts to verify, not as conclusions to trust

**When real use calls for it**

- [ ] `hill_climbing`, a research loop that brings back a better number (throughput, memory, latency, tuning)
- [ ] `inquiry`, a research loop that brings back an explanation, by telling competing ones apart
- [ ] Continue long training runs from checkpoints across jobs
- [ ] A driver for a multi-GPU workstation without a scheduler
- [ ] Take less disk space for each rover's agent files

**Not planned:** `cape` analysing results for you, rovers launching rovers, or knowledge shared across projects: a lesson holds where it was learned.

What each version has, and what in it is still unproven, is in the [changelog](CHANGELOG.md). The details and the reasons are in [docs/ROADMAP.md](docs/ROADMAP.md) (in Chinese).

## 💬 Feedback

If something breaks or feels awkward, please [open an issue](https://github.com/ZhangqiJiang07/Cape-Canaveral-AutoResearch-Hub/issues) with `cape --version`, your OS, your coding agent, and the failing command's full output (strip any private details first).

Especially helpful right now: field reports from flying a rover with Claude Code, running the timer on Linux, or onboarding a new Slurm cluster.

Want to contribute? Start with [`AGENTS.md`](AGENTS.md) for the architecture rules. The codebase uses Python's standard library only; run the full test suite with:

```bash
python3 -m unittest discover -s tests -t .
```

## 📄 License

[MIT](LICENSE)
