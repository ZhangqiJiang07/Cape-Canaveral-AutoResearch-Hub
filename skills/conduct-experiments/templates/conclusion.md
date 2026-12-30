# Conclusion: {{exp_id}}

> Question: {{question}}

## In one line

<!-- The same sentence as `summary` in experiment.yaml. State what holds within the scope tested ("Under X, Y did not
improve Z"); do not write "proves". -->

## Runs

<!-- One row per run, failed and repeated ones included. "Used": mark the run each trial uses as evidence (usually the
last one that succeeded). "What happened": did it finish the planned steps, did the command match the plan, anything
unusual; for a failed run, the cause in a sentence or two (from log.txt). -->

| trial | run | used | status | commit it ran | main metric (which checkpoint) | what happened | source |
|---|---|---|---|---|---|---|---|
|  |  |  |  |  |  |  |  |

## Hypotheses

<!-- One verdict each: consistent_with (the result agrees with it) / contradicted_by (the result contradicts it) /
inconclusive (it ran, but cannot decide) / not_tested (a trial or metric is missing). Give the numbers and their source. -->

- **H1**: <verdict>. Evidence:

## Decision rules

<!-- The result for each decision rule in plan.md, one by one. -->

## Observations and surprises

-

## Limits

<!-- Number of seeds, range of data, variables not controlled, differences from the paper's setup, ... -->

-

## Lessons

<!-- One reusable sentence each. Those the user approves go into exps/LESSONS.md with this experiment as the source.
Negative results and mistakes matter as much as successes. -->

-

## Suggested next steps

<!-- Directions and reasons only, no designs. -->

## Change log

<!-- date · what changed · why -->
