# <the cluster's full name>: rules for runs sent here with cape

<!-- For agents, who read this with `cape cluster show <name>` before they submit. Say everything they must know and
     nothing they do not need: this is all a rover is told about the cluster. Replace every <...>. -->

<One or two sentences: whose cluster it is, who shares it, what happens to someone who breaks its rules.>

## How a run gets here

- `cape submit --cluster <name> ...` puts the run in the Job Pool, which sends it to the cluster. Never log in to the
  cluster yourself.
- The job runs in a read-only snapshot of the commit. Write only to `RUN_DIR`, `TRAINING_DIR` and `CHECKPOINT_DIR`.

## Resources

- **GPU job**: `--gpu <model> --gpus <n>`. <Which models, how many at most, what CPUs and memory come with them.>
- **CPU job**: `--gpus 0 --cpus <n>`. <Limits, memory per CPU.>
- **Time**: `--time D-HH:MM:SS`, at most <limit>. <What to do for a longer run.>

## Cost

- <What a GPU-hour costs and in what unit. If the cluster charges nothing: budgets here count GPU-hours.>
- <The free lane: what it is, and when a job there is killed. Leave this line out if there is none.>

## Never

- <What the cluster forbids, one line each, with what to do instead.>
