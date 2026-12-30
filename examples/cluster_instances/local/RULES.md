# local: rules for runs sent here with cape

This cluster is the leader's own machine. A job is a background process on it, started by the Job Pool.

- `cape submit --cluster local ...` puts the run in the Job Pool. At most `slots` jobs run at once (see `cluster.yaml`);
  the others wait.
- The job runs in a read-only snapshot of the commit you submitted. Write only to the directories the training
  contract gives you (`RUN_DIR`, `TRAINING_DIR`, `CHECKPOINT_DIR`). Read input data only under `$DATA_ROOT/data/`.
- There are no GPUs: submit with `--gpus 0 --cpus 1`.
- A job costs its wall time in CPU-hours, as if it held one CPU for as long as it ran (`--time` is the most it can cost).
- The machine is shared with the person using it: keep jobs small, and never start processes outside cape.
