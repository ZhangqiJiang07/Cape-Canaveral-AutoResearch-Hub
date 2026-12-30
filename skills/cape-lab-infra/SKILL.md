---
name: cape-lab-infra
description: The operating guide to a Cape Canaveral lab, which is used through the `cape` command. It covers what the lab has (the experiment records in `exps/`, the compute clusters and their shared Job Pool), which `cape` command does what, and the mistakes cape cannot stop. Use it before creating or changing experiment records, looking up past experiments, submitting, watching or cancelling jobs, or collecting results in any project that has an `exps/` folder or uses `cape`, even if the user only says "run this on the cluster" or "is my job done?".
---

# Lab operating guide

Everything in the lab is used through `cape`. It manages the lab's facilities; how you do the research is up to you.

## Before you start: check that cape works

Run `cape --version` in the project's repository.

- **Command not found**: stop and tell the user that cape is not installed (see "Install" in Cape Canaveral's README).
  Do not install it yourself, and do not do its work by hand (writing experiment records, logging in to a cluster to
  run jobs): work done outside cape is missing from the records and the budget.
- **It works**: `cape -h` lists every command; `cape <command> -h` gives its options and formats. Look options up there
  instead of guessing.

## What the lab has

- **The knowledge base, `exps/`**: the lab's shared memory. Each experiment has a folder; `experiment.yaml` holds the
  fields that tools read, and you write the other files. `INDEX.md` lists every experiment, `LESSONS.md` keeps the
  lessons learned, and `ENV.md` lists the environments validated on each cluster.
- **Compute**: one or more clusters behind one shared queue, the Job Pool. Each cluster has its own slots, prices and
  rules; some also have a free lane.

## Which command to use

| To do this | Use |
|---|---|
| Create an experiment, change its fields | `cape exps new`, `cape exps set` |
| Close an experiment when its `conclusion.md` is written | `cape exps set --exp <exp_id> status=concluded summary="<one line>"` |
| Close an experiment you drop | `cape exps set --exp <exp_id> status=abandoned abandoned_reason="<why>"` |
| See which experiments exist | `cape exps list` |
| Check the records before you commit them | `cape exps check` |
| Read a cluster's prices and rules (**do this before you submit to it**) | `cape cluster show <cluster>` |
| Run a job, one call per run | `cape submit` |
| See how jobs are doing | `cape jobs` |
| Withdraw a waiting run or stop a running job | `cape cancel` |
| Copy the records of ended runs into `exps/` | `cape collect` |

When cape refuses something, its message says why. Fix that cause; do not rephrase the command to get around the check.

## Mistakes cape cannot stop

You usually notice these only after a job has run for hours, or when the damage can no longer be undone.

1. **Writing into the job's code directory.** It is a read-only snapshot, so any write there fails the run, including
   the local files of tools such as W&B. Write only to the directories that `cape submit -h` lists: evidence to collect
   goes to `$TRAINING_DIR`, checkpoints to `$CHECKPOINT_DIR`.
2. **Putting data in git.** Every job gets its own copy of what is in git, so do not commit data, not even a small table.
   Code reads data from `$DATA_ROOT/data/`, never from a hard-coded path.
3. **Working around cape.** A rover never logs in to a cluster. The mainline's assistant may, to set one up or to look
   into a problem, but not to run jobs. Do not edit `exps/INDEX.md` by hand (`cape exps index` generates it), or anything
   in `~/.cape/` except the clusters' configuration (skill `register-clusters`). The queue, the budgets and the records
   are only right if everything goes through cape.
