# Examples

Everything needed to try Cape Canaveral on one machine, with no cluster:

- `cluster_instances/local/`: a cluster that is this machine (jobs run as background processes).
  Copy it to `~/.cape/cluster_instances/local/`.
- `hello/`: a tiny project, standard library only: `train.py` fits a curve and reports `val_loss`
  (a run takes under a second). `rovers/lower-loss/protocol.md` is a rover's mission for it.

## Setting up `hello`

cape runs only commits that are pushed, so `hello` needs a git repository with a remote. A bare repository on this computer
will do. With the cape repository at `<cape>`:

    git init --bare ~/cape-demo/hello.git
    git clone ~/cape-demo/hello.git ~/cape-demo/hello && cd ~/cape-demo/hello
    cp <cape>/examples/hello/train.py . && git checkout -b main
    git add . && git commit -m hello && git push -u origin main

Then bring it into cape (skill `onboard-projects`) with: area `demo`, cluster `local`, environment `system-python` (this
computer's python3), `code_dir` `~/cape-demo/local/hello/code`, `data_root` `~/cape-demo/local/hello/data`. It needs no
input data and no change to its code.

To launch its mission, copy `<cape>/examples/hello/rovers/lower-loss/protocol.md` to `rovers/lower-loss/` in the project
and fill in its three `<...>`: the baseline's commit, and the experiment and run id of the preflight check.

Your assistant does the rest with you, as in the [Quick start](../README.md#-quick-start). It was run end to end on
2026-12-26: `cape init`, an environment check, `cape submit` and `cape collect`, then a Codex rover from `cape launch` to `cape catch`
(3 experiments, 19 jobs, about 4 minutes).
