# Research loop `meet_spec`

For work whose result is known before it starts: **deliver what the leader specified, with proof for every acceptance
criterion.** Getting a baseline to run and to match its paper, filling a table of methods × datasets × seeds, cleaning a
dataset, porting code to another framework, building an environment. The work is plain but long: many runs, many errors to
fix. The rover plans it, does it item by item, and comes back when every criterion is met.

Use it when the result must be trusted by later work, and "done" can be written down as checks. Use something else when:

- the question is how to make a method better, and why: loop `improve_method`;
- you cannot write down what "done" means yet: explore it on the mainline first (skill `conduct-experiments`);
- it is a small job that shows at a glance whether it is right: an ordinary agent session is quicker than a rover.

## What is in it

- `procedure.md`: the loop itself. At launch it becomes the rover's `rovers/<slug>/PROCEDURE.md`. In short:
  - `done_when` is fixed. The rover decides how to meet it, never what it says.
  - Meeting it is the finish line: the rover does not go on to improve the result. It writes down what it noticed.
  - It writes its plan in the journal and starts at once. It does one item from end to end before it does the rest.
  - Before it comes back, it runs every check once more on the final code.
- `requirements.yaml`: only the lab's operating guide, `cape-lab-infra`. The loop has no skills of its own.
- `templates/`: the rover's working files `journal.md` and `report.md`, copied into `rovers/<slug>/` at launch.
- cape does not read what these files say, nor `done_when`. Before a rover lands, it only checks that each file was changed
  from its template.

When you change `procedure.md` or a template, update "How to read a returned rover" below as well. Rovers already launched keep
the version they set out with.

## Protocol fields

For the mainline agent that writes the protocol (skill `command-rovers`). Besides cape's own fields (`slug`, `version`,
`scope`, `cluster`, `env`, `budget.cost`, `use_mainline_slot`), meet_spec needs in the header:

    goal: "<what to deliver, in one sentence>"
    done_when:
      - {what: "<a condition that is either met or not>", check: "<the command that shows it and what it must print, or the file and the number to read>"}
      - {what: "...", check: "..."}

`done_when` is what the leader will accept the work by, so spend the time here:

- **Each condition can only be met or not met.** "The baseline works" is not one; "test AUC on seeds 1, 2, 3, computed by
  `eval.py`" is. If the leader cannot say what would count, this loop does not fit.
- **Each check can be repeated by someone else.** If the script it needs does not exist yet, say so: the rover writes it
  first, and the leader reads it at the review. Put scripts that exist, and the evaluation's code and data, in `scope.deny`.
- **Say how close is close enough** for a number to match: within how much, on how many seeds.

What usually belongs in it:

- *A baseline or a published method*: the number in the paper's own setting, within a tolerance; then the numbers on our data
  with our evaluation, per seed. In the body: the paper, the code's address and version, that the method must not be
  improved, and how much tuning is allowed (about as much as our own method gets, or the comparison is not fair).
- *A table of runs*: every cell has a finished run with the same evaluation and seeds; the table is built from the run
  records by a script.
- *A dataset*: the number of rows before and after, and how many each rule removed; no duplicates; nothing shared between
  the splits; the original data unchanged.
- *A port or a refactoring*: old and new give the same output on the same input, within a tolerance.
- *An environment*: its witness passes on the cluster, and the program it is for runs on a small input.

## How to read a returned rover

For the mainline agent that reviews the rover (skill `command-rovers`). The aim: let the leader accept or reject the work
without having to trust the rover's word. **Check each criterion yourself; do not pass on the report's table as your own finding.**
Give the source (a file path) for every item.

Everything is on the rover's branch (worktree `<project>.rovers/<slug>/`):

- `rovers/<slug>/protocol.md`: the rover's copy; the `done_when` that counts is in main's copy.
- `rovers/<slug>/report.md`: start here; its sections are those of the template.
- `rovers/<slug>/journal.md`: `## Plan`, `## Decisions made for the leader`, `## New data directories`, `## Log`.
- `exps/…/<exp_id>/`: each experiment's `experiment.yaml`, `plan.md` and `conclusion.md`, and the collected records of its runs.

### If it landed (`landed`)

Present the items in this order:

1. **The criteria, one by one, from main's protocol.** A table: the criterion; what the rover says; what you found; how you
   checked. Check in one of these ways, the first that is possible:
   - The check runs on this machine in seconds: read it, then run it in the rover's worktree. Leave no file behind.
   - The check is a number in the run records: compute it again from the collected files, not from the report.
   - The check needs the cluster: open the record of the rover's final check run. Its `run_manifest.json` must show the
     command of the check and a commit whose code is the code to be merged (compare with `git diff`), and its log must show
     the expected output. Say that you read the record and did not run the check again. If the leader wants it run again,
     that can be done from the mainline after a catch.

   For a check script the rover wrote or changed, say what it tests, and whether it could pass without the criterion being met.
2. **Decisions made for the leader.** Every entry of that section of the journal, above all departures from the paper, the
   protocol or the original data. Ask the leader to endorse or reject each; for a rejected one, say which criterion it affects.
   Look for departures that are not listed: read the diff and the commands of the runs, and compare them with the protocol.
3. **What was not done**, and why.
4. **How the numbers were chosen.** Count the runs of each setting in the records. Runs, seeds or settings that the
   report leaves out: point them out. Any choice made on the test set: point it out.
5. **Code.** A summary of the diff against `base_commit`. For files outside the scope, go by OUTSIDE SCOPE in `cape inspect`
   (the rover's own records do not count); give the reason from the journal's log for each and ask the leader to accept or
   reject it.
6. **New data directories and environments.** Ask the leader to keep or delete each. The environments it made are the
   sections it added to `exps/ENV.md`: say what each adds to the one it was copied from, or why it was built new. A catch
   makes them shared environments, open to every member; for one the leader does not want, take its section out on the
   rover's branch first.
7. **Lessons, and what it noticed but did not follow.** The report's sections of those names.
8. **Your suggestion**, with a one-sentence reason: catch if every criterion holds up; extend if the rest is worth more
   budget; salvage if the work cannot be trusted.

### If it was aborted (`aborted`), failed, or the leader rejects the work: prepare a salvage

The code does not go into the mainline, so look only for knowledge: how far the plan got; which criteria were met, checked as
in item 1; what blocked the rest; the decisions made for the leader; the new data directories and environments (a salvage does
not bring `exps/ENV.md`: add the sections worth keeping to main by hand); and which records and lessons are worth bringing
back. The report may be unfinished, so go by the journal and the experiment records.
