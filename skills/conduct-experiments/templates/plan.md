# {{exp_id}}

> Mainline · {{date}} · status in `experiment.yaml` (planning until the user approves)

## Question

{{question}}

<!-- Why does this need an answer now? How will the answer change what happens next? -->

## Related experiments

<!-- Required. The past experiments (cite exp_id) and LESSONS entries that bear on this one, and how they shaped the
design. If a similar experiment exists, say why this one is still worth doing. If you looked and found none, write
"None (first experiment)". -->

## Hypotheses

<!-- This experiment must be able to prove each hypothesis wrong. Write what you expect to see if it is right. -->

- **H1**:
  - Expected:

## Design

**Held constant** (the same in every trial):

<!-- Model, data, steps, batch size, evaluation settings, ... -->

**Trials** (a trial_id never changes once the plan is approved):

| trial_id | role | difference from the baseline | seed | GPUs × time | tracker |
|---|---|---|---|---|---|
|  | baseline / control / treatment |  |  |  | on / off (default: off) |

<!-- "tracker": delete this column if the project uses no experiment tracker (W&B, MLflow, ...). The comment on env: in
exps/project.yaml names the variable that switches it. -->

## Smoke test

<!-- Default: no. Plan one only if both are true: these jobs contain code that has never run to the end and only runs
late (a new evaluation, new saving logic, ...); and these jobs cost clearly more than one scaled-down full run. -->

- Run one: <!-- no / yes -->
- Reason: <!-- which condition decides it; if yes, which new code runs late -->
- If yes: trial `smoke-<short-name>`; reduced to: <!-- steps, data size -->; stages it goes through: <!-- training,
  evaluation, saving, ... -->; passes if: <!-- e.g. exit code 0, the metrics file is written, a checkpoint exists -->.
  The other trials are submitted only after it passes.

## Implementation

code_change: <!-- true: files in the repository change, configs included; false: only command-line arguments change, submit once approved -->

<!-- If false: each trial's full command. If true: what has to change. -->

Time limit: <!-- how long the longest run should take, and how far that is from the limit of a single job on this
cluster (`cape cluster show`). cape cannot yet continue a run in a second job: if it is close, split the run or ask the user. -->

## Files to keep

<!-- The large files this experiment needs to keep (best weights, checkpoints for analysis, evaluation output, ...), and
whether retention_keep in exps/project.yaml covers them. If not, add a rule before cleaning up. -->

## Evaluation and decision rules

- Main metric:
- Which checkpoint counts (final / best / at a fixed step):
- H1 holds if / fails if:

## Budget and stopping

- Expected cost: <!-- cluster, GPU model × count × hours, in that cluster's cost unit and prices (`cape cluster show <cluster>`) -->
- Stop early or give up if:

## Risks

-

## Implementation record

<!-- Filled in while implementing and submitting: the full SHA of the commit, the list of changes, each trial's full
`cape submit` command, and the submission table: | trial | run_id | submitted | note | -->

## Review log

<!-- One line per change: date · what changed · why. On approval: "Approved by the user (date)". -->
