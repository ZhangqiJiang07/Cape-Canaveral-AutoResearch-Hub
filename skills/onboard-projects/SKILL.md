---
name: onboard-projects
description: Bring a project into Cape Canaveral and run its preflight check, so that experiments and rovers can use it. Look at the project and the cluster, ask the user only for what cannot be found, write `exps/project.yaml` and `exps/ENV.md`, make the code fit how jobs run, and prove with one small job that the cluster, the code and the environment work together. Use it whenever the user wants to set up, add, connect or register a new or an existing project with cape; to use a project on another cluster or in another environment; to check or re-validate an environment; to take a project out of cape again (remove, unregister); or `cape launch` or `cape submit` says that an environment is not validated or a project is not set up. To add the cluster itself, use skill register-clusters instead.
---

# Bringing a project in

A project is ready when a small job has run on its cluster, in its environment, from its pushed code. Until then
`cape launch` refuses to send a rover there. Skill `cape-lab-infra` explains how to use cape.

## Ground rules

1. **Find out first, then ask.** Read the repository, and look at the cluster (below). Then ask the user, in one list, for
   everything you could not find.
2. **Get the user's agreement** before you change their code, before you commit, and before you submit the check.
3. **On the cluster, only look**: whether a path exists, which environments there are. Everything that runs goes through
   `cape submit`. Log in with `ssh -o BatchMode=yes <ssh_host>`; `ssh_host` is in the cluster's `cluster.yaml`, whose
   place `cape cluster show <cluster>` prints. On a cluster with `driver: local`, look on this computer.

## 1. Where things stand

- `cape cluster show`: is the cluster registered? If not, do that first (skill `register-clusters`).
- Is there an `exps/project.yaml`? If there is, this project is already in: add only what is missing (another block under
  `clusters:`, another `### env:` section), and go on from step 3.
- git: the project needs a remote `origin` and a main branch that is pushed. If there is uncommitted work, ask the user
  what to do with it; do not commit it yourself.

## 2. Look and ask

| To find | Where to look |
|---|---|
| How a run is started, what it needs | README, scripts, configs, job scripts from before |
| Where the code reads data, writes results and saves checkpoints | The code; look for hard-coded paths |
| The environment: conda, venv, modules or a container; the main versions | Requirements files, old job scripts, the environments on the cluster |
| `data_root`: a folder with room for data and runs | Old job scripts, the cluster's `RULES.md` |
| Whether the cluster can read `origin` | On the cluster: `GIT_TERMINAL_PROMPT=0 git ls-remote <origin URL> HEAD`. If only another URL works there, that one is `origin` in the cluster's block |
| `account`, `qos`, `constraint` | Old job scripts, or what `register-clusters` noted |

Show what you found and where, then ask for the rest in one list.

## 3. Write the records

Run `cape init --cluster <cluster> --env <env name>` to see what it would write, then again with `--apply`. Replace every
`FILL:`; the comment beside each field says what it means. Leave `validated` for step 5. On a Slurm cluster, `data_root`
is a full path: `~` does not work there.

`witness` is one line that fails if the environment is wrong. Make it use what the project needs, such as importing its
main packages and doing one small operation on the GPU, and print the versions. `expect` pins the versions that matter
for comparing results.

If the project has notes on earlier experiments, offer to put the lessons that still hold into `exps/LESSONS.md`, with
their source. Do not rebuild old experiments as records.

## 4. Make the code fit

A job runs in a read-only copy of its commit, so the code has to:

- read input data from `$DATA_ROOT/data/`;
- write metrics and logs to `$TRAINING_DIR`, which `cape collect` brings back;
- write checkpoints to `$CHECKPOINT_DIR`, which stays on the cluster;
- write nothing into its own folder, and read no path that exists only on one computer.

Show the user which lines break this and the smallest change that fixes them; keep running by hand possible, for example
by falling back to the old path when the variable is not set. Data that is not yet in `<data_root>/data/` is the user's to
put there: say what goes where.

Then run `cape init --apply`, which checks the files and registers the project, and `cape exps index`. Commit and push.

## 5. Preflight check

First the checks that cost nothing. Then one small job, which proves the rest:

1. `cape exps new --slug env-check --question "Does the environment <env> work on <cluster>?"`, then
   `cape exps set --exp <exp_id> status=approved trials=witness code_change=false`. In its folder, write a short `plan.md`:
   the command, and what counts as a pass. Commit and push.
2. Show the user the command, the resources and what it can cost at most. When they agree, submit it, with the smallest
   resources that can prove the environment (a GPU, if the project uses one):

       cape submit --exp <exp_id> --trial witness --env <env> [--gpu <model> --gpus 1 | --gpus 0 --cpus 1] --time 00:10:00 -- <witness>

   It may wait in the queue. Do not poll: tell the user to come back to you when it has ended.
3. `cape collect --exp <exp_id>`, and compare `log.txt` with `expect`. If it fails, find the cause, fix it with the user,
   and submit again as the same trial.
4. If it passed, write `validated: <date> (job <job id>)` in `exps/ENV.md`; `run_state.json` has the job id. Write a
   one-line `conclusion.md`, then `cape exps set --exp <exp_id> status=concluded summary="<one line>"`. Commit and push.

Report the preflight as a list, each line GO or NO-GO with its evidence:

- code: main is pushed, and the cluster can read `origin`
- records: `cape exps check` passes, and no `FILL:` is left
- data: what the project needs is in `<data_root>/data/`
- environment: the witness passed on `<cluster>` (job id)
- timer: `cape tower` does not say that the Job Pool is not running

All GO: the project is ready. Suggest what comes next: a baseline run with skill `conduct-experiments`. A rover needs one
command that is known to work and a baseline to compare with. Any NO-GO: say what is missing and who has to fix it.

## Taking a project out

1. **Remove the registration**: `cape init --remove <area>/<project>` (the name as `~/.cape/projects.json` has it). cape
   refuses while the project has jobs waiting or running, or a rover that is active or landed; settle those with the user
   first. This deletes no file, and `cape init --apply` in the project brings it back.
2. **Ask whether anything else should go.** The default is to keep all of it: the records are the project's research
   history, and data on a cluster may exist nowhere else. If the user wants to delete, look first, then show one list with
   each place, what is in it and its size, and let them choose line by line:
   - `exps/` and `rovers/` in the repository (a commit; git history keeps them). Check `.gitignore` before you touch it: it
     may be what keeps a private file out of the repository;
   - on each cluster in `project.yaml`: `code_dir`, the `<code_dir>.snapshots` beside it, and `data_root`. Read these paths
     before `exps/` is deleted. Snapshots are read-only, so `chmod -R u+w` them before `rm`, and check
     afterwards that the folders are really gone. Never delete a folder that holds anything cape did not put there
     without naming it to the user, and never an environment that existed before.
3. **Report** what was removed, what was kept, and where.
