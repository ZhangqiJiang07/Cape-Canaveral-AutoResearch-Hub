# Research loop `improve_method`

For algorithm research: **how can the method (model, loss, data processing, training) be changed to push a metric further,
and why does the change work?** The rover proposes a change and why it should work, compares it with the baseline under
controlled conditions, takes a working change apart with ablations, and continues from the new best result. The rover decides
how to do the research and when to come back. The loop gives only the goal, what counts as a real gain, the rhythm, the hard
limits, and the records to bring back.

Use it when there is a working baseline, the metric should go up by changing the method, and you also want to know where the
gain comes from.

## What is in it

- `procedure.md`: the loop itself. At launch it becomes the rover's `rovers/<slug>/PROCEDURE.md`. It does not prescribe the
  steps of an experiment:
  - `success` is a bar to pass, not the finish line. The rover follows whatever is worth following within its budget and
    judges for itself when to come back.
  - The only hard limit on effort is the protocol's `budget.cost`, which cape enforces.
  - The rover may read the whole history in `exps/` (INDEX, LESSONS, past experiments), and cites the exp_id of what it uses.
  - Each experiment has only two written records: `plan.md` (before submitting, with the criteria set in advance) and
    `conclusion.md` (with the source of every key number). Their format is the rover's choice.
- `requirements.yaml`: only the lab's operating guide, `cape-lab-infra`. The loop has no skills of its own.
- `templates/`: the rover's working files `journal.md` and `report.md`, copied into `rovers/<slug>/` at launch.
- cape does not read what these files say. Before a rover lands, it only checks that each was changed from its template.

When you change `procedure.md` or a template, update "How to read a returned rover" below as well. Rovers already launched keep
the version they set out with.

## Protocol fields

For the mainline agent that writes the protocol (skill `command-rovers`). Besides cape's own fields (`slug`, `version`,
`scope`, `cluster`, `env`, `budget.cost`, `use_mainline_slot`), improve_method needs in the header:

    goal: "<the direction, in one sentence: in which setting, changing what kind of method, to push which metric>"
    metric: {name: <main metric>, selection: "<how the checkpoint is selected>", direction: <max or min>}
    baseline: {commit: "<SHA of the baseline's code>", exp: <exp_id of the baseline experiment, or null>, value: <its value, per seed if possible>}
    success: "<the minimum: how large a gain over the baseline, holding on how many seeds>"

In the body, state how to evaluate (which validation set, which seeds). If there is a held-out set, say that the final
confirmation uses it. Put the evaluation's code and data in `scope.deny`.

Set the budget by what the question is worth, not by what one experiment costs: the rover spends it on whatever it judges
worth following next.

## How to read a returned rover

For the mainline agent that reviews the rover (skill `command-rovers`). The aim: let the leader decide with the least effort
between catch (code and knowledge go into the mainline) and salvage (only records and lessons). Give the source (a file path)
for every item, so that the leader can spot-check it.

Everything is on the rover's branch (worktree `<project>.rovers/<slug>/`):

- `rovers/<slug>/protocol.md`: the standard to check against; main's copy is the one that counts.
- `rovers/<slug>/report.md`: start here; its sections are those of the template.
- `rovers/<slug>/journal.md`: `## Decisions made for the leader`, `## New data directories`, `## Log` (everything it did).
- `exps/…/<exp_id>/`: each experiment's `experiment.yaml`, `plan.md` and `conclusion.md`, and the collected records of its runs.

### If it landed (`landed`): prepare a catch

Present the items in this order:

1. **Answer, success criteria, best method and its gain.** Check each condition of `success` in main's protocol. Is the gain in
   the final confirmation clearly larger than the variation between seeds? If there was no final confirmation, say so.
2. **Decisions made for the leader.** Every entry of that section of the journal; ask the leader to endorse or reject each.
   Point out entries that are in the report but not in the journal. For a rejected decision, say which conclusion it affects.
3. **Code.** A summary of the diff against `base_commit`. For files outside the scope, go by OUTSIDE SCOPE in `cape inspect`
   (the rover's own records do not count); give the reason from the journal's log for each and ask the leader to accept or
   reject it.
4. **Evidence.**
   - For each experiment, compare the criteria written in advance in `plan.md` with those that `conclusion.md` applied. If they
     differ, the criteria were changed afterwards: point it out.
   - For each number in the report and the conclusions, open the run record it cites, and check that it exists and agrees.
     List every mismatch.
   - For each row of "Where the gain comes from", check that there is an ablation behind it. Point out any attribution
     without one.
5. **Why it came back, and what it would do with more budget.** Pass both on as written, and add your view: does the reason
   hold up, are the proposed experiments concrete?
6. **New questions and lessons.** The report's `## Lessons to propose` and `## Directions ruled out`.
7. **New data directories and environments.** Ask the leader to keep or delete each. The environments it made are the
   sections it added to `exps/ENV.md`: say what each adds to the one it was copied from, or why it was built new. A catch
   makes them shared environments, open to every member; for one the leader does not want, take its section out on the
   rover's branch first.
8. **Your suggestion.** catch or salvage, with a one-sentence reason.

If item 1 or 4 shows that the evidence does not support the answer, suggest salvage, not catch.

### If it was aborted (`aborted`), failed, or the leader rejects its conclusions: prepare a salvage

The code does not go into the mainline, so look only for knowledge: how far it got (the last entries of the journal's log); the
question and conclusion of each experiment already `concluded`; the directions ruled out; the decisions made for the leader (as
item 2 above); the new data directories and environments (a salvage does not bring `exps/ENV.md`: add the sections worth
keeping to main by hand); and which records and lessons are worth bringing back. The report may be unfinished,
so go by the journal and the experiment records.
