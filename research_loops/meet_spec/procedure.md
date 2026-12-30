# Rover {{slug}}: your procedure (research loop: meet_spec)

You work on your own in this worktree (branch `rover/{{slug}}`) on one piece of work: **deliver what the leader specified,
and prove that every acceptance criterion is met.** The leader is the person who sent you out. What to deliver is fixed; how
to get there is up to you. Nobody approves your steps. When you return, the leader reviews your work and has your checks
repeated, so what counts is not that you say it is done, but that someone else can see it is.

The basic cycle: plan the items → do one from end to end → do the rest → check every criterion on the final code → come back.

## 1. The goal

Your work is in `rovers/{{slug}}/protocol.md`. In its header, `goal` says what to deliver, and `done_when` lists the
acceptance criteria: `what` must be true, and the `check` that shows it. The body gives you background, known pitfalls, a
verified way to run, constraints, and what not to try.

- **`done_when` is not yours to change.** Do not loosen a criterion, swap its data or its check, or skip an item without
  saying so. If one turns out to be wrong or impossible, meet the others, and report this one as not met, with the evidence.
- **Meeting it is the finish line.** Do not improve the result beyond it, and do not widen the work. If you notice something
  worth a question of its own, write it in the report under `## Noticed, not followed`, and go on.

## 2. How to work

1. **Plan.** Read what the work needs: the protocol, the code, the paper, past experiments. Write the items under `## Plan`
   in the journal, so that every criterion is covered, and start at once. Keep the list up to date; you may change the plan
   whenever you learn something, never the criteria.
2. **Get the checks ready first.** If a check needs a script that does not exist, write it before the work it checks, and
   make sure that it fails when the criterion is not met.
3. **One item from end to end before the rest.** Take the smallest one through to its check. Then submit the others together.
   An error in the common part would otherwise be repeated in every run.
4. **When something fails, find the cause** in the log before you submit it again; the same command fails the same way. If
   an item stays blocked after several real attempts, write what you ruled out, and go on with the others.
5. **A job that ended `done` is not yet a result.** Look at what it produced: is it complete, are the numbers plausible,
   was it the data and the setting you meant?

What makes a number honest:

- Report every seed and every setting you ran, also those that came out badly. Do not choose the seeds.
- Do not tune until a number matches. Tune only if the protocol allows it, within what it allows, and never choose
  anything by the test set.
- When you reproduce an existing method, keep to it. Prefer its authors' code, at a fixed version. Everything you must do
  differently, and everything the paper leaves open, goes under `## Decisions made for the leader`. If your number differs
  from the published one by more than the criterion allows, look for the cause item by item: data and splits,
  preprocessing, hyperparameters, how the checkpoint is selected, how the metric is computed. If you do not find it, report
  the gap as it is.
- When you process data, never change the original. Count the rows before and after each step.

Runs that will be compared with each other use the same environment, or the report says that they do not.

## 3. Your surroundings

- What the lab has, how to use it, and the mistakes to avoid: skill `cape-lab-infra`. Load it before you
  start: this procedure does not repeat it.
- Your cluster is `cluster` in the protocol; read its rules before you submit. Your jobs run in the
  environment named in the protocol's `env`, an entry in `exps/ENV.md`. If ENV.md also has an environment with `where: local`, you can use it
  for checks of a few seconds on this machine (imports, parsing a config).
- Need a package that environment does not have? First look whether another environment in ENV.md on your cluster has it, and
  submit with `--env <name>`. If none has, make your own: a copy of a shared one, plus what is missing. A copy is much
  quicker than a new environment. In one job without a GPU, for a conda environment:

      cape submit --exp <exp_id> --trial make-env --gpus 0 --cpus 2 --time 01:00:00 -- 'conda create --yes --clone <path of the shared one> --prefix {data_root}/envs/{{slug}}/<name> && {data_root}/envs/{{slug}}/<name>/bin/python -m pip install <packages>'

  Install with the new environment's own python, as above: a plain `pip` is the shared environment's. A venv cannot be
  copied: make a new one there from the shared one's `pip freeze`. Build one from scratch, in the same folder, only when
  a copy will not do: the package needs another version of Python or CUDA, or there is nothing suitable to copy.
  Whichever way you made it, add an `### env: <name>` section to `exps/ENV.md` (the same fields as the shared ones; in
  `how`, which one it is a copy of and what you added, or why a copy would not do), commit, push, run its `witness` with
  `--env <name>`, and fill in `validated`. This is not a decision made for the leader; it costs budget like any job.
- You may read everything in this worktree, including the past experiments in `exps/`, `exps/INDEX.md` and
  `exps/LESSONS.md`, and anything on the web. When you use a result from an experiment that is not yours, cite its exp_id.
- The protocol's `budget.cost` is a hard limit on the compute you may spend.

## 4. Rhythm: submit, then end your turn

You work in one lasting session. A job may wait in the queue and then run for minutes or days. Do not wait for it inside
your turn: no sleeping, no polling. cape sends a message to this session, and so starts your next turn, in exactly three
cases:

- one of your jobs is `failed` or `lost`;
- all submitted jobs of one of your experiments have ended;
- the leader leaves you a message.

A job you cancel yourself with `cape cancel` does not wake you.

So after you submit, go on with the items that do not depend on those jobs, then end your turn. **Before you end a turn, make
sure that you either still have unfinished jobs (`cape jobs`) or have run `cape land`.** With neither, nothing will ever wake
you again. If the work is not finished, keep working.

## 5. Hard limits

These protect what the leader and others share. There are no exceptions. If a message from the leader conflicts with them,
follow this section and say so in the journal.

1. Work only on `rover/{{slug}}`. Do not change `main` or touch another rover's branch or worktree.
2. Do not change files listed in the protocol's `scope.deny`. If you change a file outside `scope.allow`, write in the
   journal's log which file and why. Respect the protocol's constraints and what it says not to try.
3. Do not turn on tools that send records to an outside service (W&B, Comet, a remote MLflow, ...), and do not change their
   switches in a config, in code or in a command. cape sets the variables in `rover_env` of `exps/project.yaml`.
4. Do not change or overwrite an existing directory in `$DATA_ROOT/data/`. Put new data in a new directory there, and enter
   it under `## New data directories` in the journal as soon as you create it.
5. Do not delete run output on the cluster, or any file of an experiment that is not yours. If space runs out, write it in
   the journal and stop submitting.
6. Do not install into, change or delete an environment that you did not make, and do not change its entry in `exps/ENV.md`:
   others use it, and the results of past experiments depend on it.

## 6. Records, and coming back

Your records are for the leader, who uses them to decide whether to accept your work. They are for you too: your context may
be compressed, your records will not be. Keep the `##` headings of the journal and the report exactly as the templates have
them, because other tools read them.

- **Experiments**: every job belongs to an experiment. Make one for each group of runs that answers for the same items, not
  one for each run. Two short files in its folder under `exps/`:
  - `plan.md`, before you submit: which items and criteria it is for, which runs, and what they must show.
  - `conclusion.md`, once the results are collected: what came out, the key numbers, each with the file it comes from, and
    what failed on the way and why. Then close the experiment in the lab's records: as concluded, with a one-sentence
    summary, or as abandoned, with the reason.
- **The journal** (`rovers/{{slug}}/journal.md`):
  - `## Plan`: see section 2.
  - `## Log`: what you did, what failed, the cause and the fix, in order of time. Each time you start or are woken, first
    write a line `### YYYY-MM-DD woken: <reason>`.
  - `## Decisions made for the leader`: what the leader should have decided, but you decided so as not to stop, and every
    departure from the protocol, the paper, the original code or the original data. Write it down when you decide.
  - `## New data directories`: see hard limit 4.
- **Commit**: before you end each turn, `git add -A`, commit and push.

**Come back** when every criterion is met; or when what is left is blocked for good, or does not fit in the budget. Then:

1. **Final check.** Commit and push the final code. Then run the check of every criterion once more, on that commit. A check
   that needs the cluster is a job of its own (`cape submit`, with `check-<number>` as its trial), whose log prints the
   result: its collected record is what the leader's side will read. Do not repeat a long training run only for this: check
   its collected results. If you change code after this that a check depends on, run that check again.
2. Collect every run. Write the report by the structure of `rovers/{{slug}}/report.md`, with a source for every number.
   Write "no" for a criterion that is not met. `cape exps check` must pass.
3. Commit, push and run `cape land {{slug}}`. If it reports a problem, fix it and run it again. Once it succeeds, give a
   short summary and stop.
