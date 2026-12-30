---
name: conduct-experiments
description: Take one experiment on a project's mainline through its whole life with the user (design, implement, submit, collect, conclude, clean up), and answer questions about past experiments. Use it in a project that uses `cape` or has an `exps/` folder whenever the user wants to try, test, compare or plan something that needs a run; to submit, rerun or stop runs; to look at the results of runs that ended; to write a conclusion or clean up; or asks "did we try X?" or "what did Y conclude?", even if they never say "experiment". For autonomous agents (rovers), use skill command-rovers instead.
---

# Experiments on the mainline

Work in the project's mainline checkout (the main branch). Skill `cape-lab-infra` explains how to use cape;
`cape <command> -h` gives the options.

## Ground rules

1. **Get the user's explicit agreement first** for: approving a plan, every submission of jobs, approving a conclusion,
   and anything that deletes or archives. These spend money, or decide what the project believes.
2. **State facts and cite the file they come from.** When a number has to be computed, compute it from the records with
   a few lines of Python, not from memory.
3. **Read the history before you act**: `exps/INDEX.md`, `exps/LESSONS.md`, and the `conclusion.md` of related
   experiments. An archived experiment's conclusion is out of date.
4. **One experiment answers one question.** If the user's idea holds several, suggest splitting it.
5. **After every change to the records**: run `cape exps check`, then commit and push `exps/`.

## The life of an experiment

Status: `planning` → `approved` → `running` → `concluded` (or `abandoned`).

### 1. Design (planning → approved)

- First tell the user, in a few sentences, which past experiments and lessons bear on the question. If something similar
  was done, ask why it is worth doing again. Ask only what would change the design.
- Run `cape exps new`, copy `templates/plan.md` into the experiment's folder and fill in every section. Then
  `cape exps set --exp <id> trials=<trial>,<trial> code_change=<true or false>`.
- Name trials like `<short-name>-s<seed>`. A trial_id never changes once the plan is approved.
- If the project's `env:` has a switch for an experiment tracker (W&B or similar), ask the user whether to turn it on
  for this experiment. The default is off.
- **`code_change`** is `true` if any file in the repository changes, configs included. It is `false` only if nothing but
  command-line arguments change; then write out each trial's full command in the plan.
- **By default, do not run a smoke test.** It costs a wait in the queue. Plan one only if both are true: these jobs
  contain code that has never run to the end and only runs late (a new evaluation, new saving logic); and these jobs
  cost clearly more than one scaled-down full run. An error that shows at startup (an import, a path, a config) does
  not need one. A smoke test is a single trial, `smoke-<short-name>`, that goes through the whole pipeline at a reduced
  size, with its pass criteria written down. Submit the other trials only after it passes.
- Work out the budget with the prices in `cape cluster show <cluster>`. If a run may come close to the time limit of a
  single job, list that as a risk: cape cannot yet continue a run in a second job. If a large file to keep is not
  covered by `retention_keep` in `exps/project.yaml`, tell the user.
- Show the plan to the user, and add a line to its "Review log" for every change. When the user approves, set
  `status=approved`. To change an approved plan, set it back to `planning` first.

### 2. Implement (only if code_change is true)

- Make the smallest change the plan needs. Where you can, put new behaviour behind a switch whose default keeps the old
  behaviour. Check it cheaply: imports, unit tests, a tiny local run (in the local environment, if `exps/ENV.md` has one).
- Commit and push. In the plan's "Implementation record", write the full SHA of the commit, the list of changes, and
  each trial's full `cape submit` command. Every command carries `--commit <SHA>`, so that all runs of this experiment
  use the same code. If you fix the code later, add a line with the new SHA and the reason.
- Experiment tracker: its local files go under `$RUN_DIR` or `{data_root}`. A single environment variable switches it,
  with the default (off) in `env:` of `exps/project.yaml`. For a trial that needs it on, set the variable in front of
  the command (for example `WANDB_MODE=online`).
- Data: the code finds `$DATA_ROOT/data/` through one function in the project. If there is no such function yet, add it
  first.

### 3. Submit (approved → running)

- **Before every submission**, show the user a table: trial, cluster, GPU model × count (or number of CPUs), time limit,
  worst-case cost, free lane or not, tracker on or off. Submit only once they agree. If the plan has a smoke test, submit
  only that; when it passes, ask again for the other trials.
- Keep a submission table in the implementation record, `| trial | run_id | submitted | note |`, with one row per
  submission. After the first one, set `status=running`.
- When a run fails, read the end of its `log.txt` and tell the user the cause. If the same cause will fail other runs,
  suggest cancelling them first, then fixing it and submitting again. Ask before you cancel or resubmit (a rerun costs
  money again), and write the reason in the table's note.
- When the user asks how things are going, look once with `cape tower`. Do not poll in the conversation.

### 4. Collect

Run `cape collect --exp <id>`. Check that every metric and curve the plan needs came back. If something is missing, find
out why (not written to `$TRAINING_DIR`? ignored by git?) and fix it before you go on.

### 5. Conclude (→ concluded or abandoned)

- Copy `templates/conclusion.md` into the experiment's folder. Base it only on plan.md and the collected records.
- Under "Runs", give every run a row: its status, whether it finished, the commit it really ran, the main metric. For a
  failed run, add a sentence or two on why. Say which run each trial uses as evidence.
- Judge each hypothesis by the plan's decision rules: `consistent_with`, `contradicted_by`, `inconclusive` or
  `not_tested`, with the numbers and their source. In the one-line conclusion, state only what holds within the scope
  tested; never write "proves".
- Show it to the user, and add a line to its "Change log" for every change. When the user approves, set
  `status=concluded summary="<one sentence>"`. To give up instead, set `status=abandoned abandoned_reason="..."` and
  still write a short conclusion.
- Add the lessons the user endorsed to `exps/LESSONS.md`: `- **<lesson>** (source: <exp_id>)`. If an old lesson turns out
  wrong, strike it through and say why; do not delete it. If the result contradicts an older experiment, suggest
  archiving that one with `cape exps archive --superseded-by`.
- Do not design the next experiment here; name only directions.

### 6. Clean up

In the same reply that reports the conclusion as published, run `cape exps clean --exp <id>` to list what the rules
would delete, and again with `--all` for the total size if everything went. Ask the user to choose: delete by the rules,
delete everything, or delete nothing. Add `--apply` (and `--all`) only after they choose; then commit and push.

## Answering questions about the history

Read only; change nothing. For the current project, look in `exps/`. For another project, find its path in
`~/.cape/projects.json`; if it is not listed, ask the user where it is.

Read INDEX and LESSONS, search the plans and conclusions, then read the `conclusion.md` of each experiment that matches.
Cite every claim as `<exp_id> (<file>)`, and say how far it can be trusted:

- not yet `concluded`: a provisional result;
- has a `rover:` field: a rover did it; `endorsement: agent` means the user has not endorsed it;
- archived: out of date; name the experiment in `superseded_by`;
- a lesson that is struck through: overturned.

If nothing matches, say so plainly and list the closest experiments.
