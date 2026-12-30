---
name: register-clusters
description: Register a compute cluster with Cape Canaveral, so that `cape` can send jobs to it through the Job Pool. Log in, look at what the cluster offers, ask the user only for what cannot be found, write its configuration and rules, install cape's job runner and check that it works. Use it whenever the user wants to add, connect or set up a cluster, a Slurm server or this computer as a place to run jobs; wants to change a registered cluster's slots, prices, limits or rules, or to remove (unregister) it; or `cape` says it knows no such cluster. To set up a project on a cluster that is already registered, use skill onboard-projects instead.
---

# Registering a cluster

A cluster is a folder `~/.cape/cluster_instances/<name>/`: `cluster.yaml`, which cape reads, and `RULES.md`, which agents
read before they submit. Registering one means getting both right, because every later budget and submission trusts them.

## Ground rules

1. **Find out first, then ask.** Look at the cluster and its documentation yourself. Then ask the user, in one list, for
   everything you could not find. Never fill a gap with a guess: a wrong price makes every budget wrong.
2. **On the cluster, only look.** The one thing you write there is cape's job runner (step 5). Submit no job and change no
   setting. Login nodes are shared, so run nothing heavy on them.
3. **Never ask for or handle a password, a key or a one-time code.** Logging in without them is the user's to set up.
4. **Get the user's agreement** before you write the configuration (step 4).

## 1. Which cluster

Run `cape cluster show`. If the cluster is already there, this is a change: go to "Changing a registered cluster".

cape can drive two kinds. **This computer**: copy the folder `examples/cluster_instances/local` of the cape repository to
`~/.cape/cluster_instances/local`, set `slots` with the user, and go to step 6. **A Slurm cluster**: go on. For any other
kind, tell the user that cape has no driver for it, and stop.

The cape repository is at `dirname "$(dirname "$(realpath "$(command -v cape)")")"`.

You need three things from the user. Take what they have already told you, and ask for the rest in one message:

1. **How they log in**: the host or alias they use with `ssh`, or the whole login command. If they are not sure, show them
   the `Host` names in `~/.ssh/config` and let them pick; do not pick for them.
2. **What they have about the cluster**: a link to its documentation, a file, an e-mail from its administrators, or a skill
   about it. Any of these will do, and "nothing" is an answer too.
3. **Its name in cape**: suggest one. Lowercase letters, digits, `-` and `_`, specific enough to tell it from the next
   cluster, such as `mylab_gpu02`, not `cluster`.

cape logs in with `ssh <host>` and nothing else. If their command has options (a port, a key file, a jump host), show the
user the `Host` entry for `~/.ssh/config` that holds them, add it when they agree, and use its alias from here on.

## 2. Log in

    ssh -o BatchMode=yes -o ConnectTimeout=10 <host> true

cape logs in like this every minute, with nobody there to type. If it fails, show the user the error and what usually
fixes it (an SSH key on the cluster, the key loaded in the agent, a VPN), and wait until it works. If the cluster insists
on a code at every login, cape cannot use it: say so.

## 3. Look

Run the survey, which only reads:

    ssh -o BatchMode=yes <host> bash -s < <this skill's folder>/scripts/survey.sh

Then read what the user gave you about the cluster, for what it does not say about itself: prices, fair-use rules, where
data belongs, what is forbidden.

| To fill in | Where it usually shows |
|---|---|
| `python` | "login node" |
| `partition`, `max_time` | "partitions", "partition settings". The lowest limit counts: the partition's or the QOS's |
| `gpus` (names) | "partitions", the last column: `gpu:<model>:<count>`. cape asks for GPUs by model, so if the cluster gives no model (`gpu:4`), tell the user that cape cannot submit GPU jobs there yet |
| `slots` | "QOS": the most jobs one user may run in the QOS they will use |
| `gpus` (prices), `cost_unit` | "partition settings" (`TRESBillingWeights`), the documentation |
| `free_lane`, `free_slots` | "QOS": one that others can preempt and that costs nothing |
| `env_init` | "modules": if `module` is not defined in a job's shell, the line that sources its file |

**Check what a price is per.** Slurm's weights count per minute on some clusters and per hour on others, so
`gres/gpu:<model>=8` can mean 8 or 480 units an hour. Take the hourly price from the documentation or ask the user, and
never copy the weight as it is.

An `account`, a `qos` or a node `constraint` is not part of the cluster: each project sets its own. Note what you saw, and
give it to the user for skill `onboard-projects`.

## 4. Show, ask, write

Show the user one table: field, value, where it comes from (the survey, or the page of the documentation). Below it, one
numbered list of questions, only for what you could not find. Usually some of these:

- How many of your jobs may run at once, and how many of them should cape use?
- What does a GPU-hour of each model cost, in what unit? **If the cluster charges nothing**, suggest `cost_unit: GPUh` and
  a price of 1 for every model: budgets then count GPU-hours.
- Is there a free or preemptible queue that you want to use?
- What gets people warned or banned here?

cape charges nothing for CPU-only jobs on a Slurm cluster. If this one does, tell the user that budgets will not count
them.

When the user has answered and agreed, copy `templates/cluster.yaml` and `templates/RULES.md` to
`~/.cape/cluster_instances/<name>/` and fill them in. Leave no `<...>` behind, and delete optional lines that do not
apply. Do not put this folder in the cape repository.

## 5. Install the job runner

One file, which starts each job on the cluster:

    ssh <host> 'mkdir -p ~/tools/cape'
    scp <cape repository>/cape/lab_infra/clusters/runner/cape_run.py <host>:tools/cape/

## 6. Check

- `cape cluster show <name>` prints the slots, prices and rules as agreed.
- For a Slurm cluster, the runner's version there and here is the same:

      ssh <host> '<python> ~/tools/cape/cape_run.py --version'
      python3 <cape repository>/cape/lab_infra/clusters/runner/cape_run.py --version

Report both results. Then tell the user what is still unproven: no job has run there yet. That happens when a project is
set up on it, with skill `onboard-projects`.

## Changing a registered cluster

Read its folder first; `cape cluster show <name>` prints where it is. Show the user the old and the new value, and change
it when they agree. A new price counts for runs
that end from now on, and in the budget of rovers already flying: say so if `cape tower` shows any there.

If cape says the job runner on the cluster has another version, do steps 5 and 6 again.

## Removing a cluster

1. **Check that nothing uses it.** `cape jobs` must show no job waiting or running there. Then look for its name in the
   `exps/project.yaml` of every project in `~/.cape/projects.json`. If a project lists it, tell the user: that project can
   no longer submit there, so its block in `project.yaml` and its environments in `exps/ENV.md` have to go or change first.
   If it is the project's only cluster, the project may have to be taken out too (skill `onboard-projects`).
2. **Show the user what goes and what stays**, and delete only when they agree:
   - goes: `~/.cape/cluster_instances/<name>/`. Show them `RULES.md` first if they wrote parts of it by hand;
   - stays: the Job Pool's history of runs there, and all data on the cluster;
   - only if they ask: the job runner on the cluster, `~/tools/cape/`. Keep it if another registered cluster has the same
     `ssh_host`, because that one needs it.
3. **Check**: `cape cluster show` no longer lists it, and `cape tower` runs without an error.

A cluster whose folder is in the cape repository comes back with every update. Tell the user so, and do not delete it there
unless they say that the repository is theirs to change.
