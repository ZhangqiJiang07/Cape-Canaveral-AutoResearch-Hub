---
slug: lower-loss
version: "1.0"
scope: {allow: ["*"], deny: ["exps/project.yaml"]}
cluster: local
env: system-python
budget: {cost: "1 CPUh"}
use_mainline_slot: false
goal: "On this toy regression task, change the features or the optimisation to bring val_loss down"
metric: {name: val_loss, selection: "at the end of training", direction: min}
baseline: {commit: "<the commit to start from: git rev-parse HEAD>", exp: null, value: 3.4517}
success: "val_loss less than half of the baseline's, on each of 3 seeds"
---

## Background

The rover of the quick start on one machine. By default `train.py` uses linear features; the baseline's val_loss is 3.4517
(seed 1).

## Known pitfalls (from LESSONS)

None.

## Verified way to run

- Source: <your env-check experiment> / <its run_id> (done, records collected)
- Full command: `cape submit --exp <exp_id> --trial <trial> --gpus 0 --cpus 1 --time 00:05:00 -- python3 train.py [--features linear|poly2] [--lr 0.1] [--steps 500] [--seed 1]`
- The command uses no environment variables or prefixes; the metrics are written to `$TRAINING_DIR/metrics.json`.

## Possible routes (suggestions, not requirements)

- Try other features.
- Tune the learning rate and the number of steps.

## Constraints

- Do not change `make_data()` (the data and the train / validation split) or `mse()` (the evaluation).
- Standard library only.

## Do not try

- Training on the validation set.
