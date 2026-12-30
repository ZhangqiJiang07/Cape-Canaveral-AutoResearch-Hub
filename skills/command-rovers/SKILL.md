---
name: command-rovers
description: Send out and manage rovers, the autonomous research agents of Cape Canaveral. Write a rover's mission (its protocol) with the user and launch it, report how it is doing, leave it a message, change its mission or call it back, review it when it lands or is aborted, then merge it (catch), keep only its records (salvage) or send it further (extend). Use it whenever the user wants an agent to work on its own, in the background or overnight, on a research question or on a long, well-defined piece of work (reproduce a baseline, fill a table of runs, prepare a dataset); asks how a rover is doing; wants to tell it something or stop it; or a rover has landed and needs reviewing. For experiments the user steers step by step, use skill conduct-experiments instead.
---

# Commanding rovers from the mainline

Work in the project's mainline checkout (the main branch). A rover is an agent that runs on its own: once it is launched,
nobody approves its steps, and it submits jobs and spends its budget by itself. So the care goes into the mission before
launch and into the review after landing.

## Ground rules

1. **Get the user's explicit agreement first** for: launching, leaving a message, changing a protocol, calling a rover
   back, catch, salvage, extend, endorsing experiments and lessons, and deleting. Looking at progress needs none.
2. **Report facts and cite the file they come from**; compute numbers from the records with a few lines of Python. Do not
   judge the research direction for the user. If they ask what you think, answer with your evidence.
3. **Do not do the rover's experiments or edit its code or records.** If it should change something, leave it a message
   with `cape tell`.

## Launch

1. **Read the history**: `exps/INDEX.md`, `exps/LESSONS.md` and the conclusions of related experiments. Tell the user
   what is already known. If something similar was done, ask why it is worth doing again.
2. **One rover, one question or one piece of work**: a question that experiments can answer ("can X bring Y below Z",
   not "look into X"), or a result whose acceptance can be written down as checks. If it is too big, suggest splitting it.
3. **Choose the research loop** by what the user wants back, and tell them which and why: a better method and why it is
   better, `improve_method`; something already specified, delivered and proven, `meet_spec`. The start of each loop's README
   says when it fits. Name the loop at launch: `cape launch <slug> --research-loop <loop>`. Read "Protocol fields" in its README, at `research_loops/<loop>/README.md` in the cape repository: it lists the header fields this
   loop needs besides cape's own. This prints where the cape repository is:
   `dirname "$(dirname "$(realpath "$(command -v cape)")")"`.
4. **Check the resources**:
   - `cape tower`: if NEEDS YOU says the Job Pool is not running on its timer, have the user run `install.sh` in the
     cape repository again. Without the timer, nothing wakes the rover when its jobs end.
   - `cape cluster show <cluster>`: the budget is in this cluster's cost unit.
   - `exps/ENV.md` must have an environment validated on this cluster, and `clusters:` in `exps/project.yaml` must list
     the cluster. If either is missing, use skill `onboard-projects` first.
   - Together, rovers can use all but one of a cluster's slots; the last is kept for the mainline. Ask the user whether
     the mainline will need this cluster during the flight. If not, write `use_mainline_slot: true`. The mainline's
     jobs still go first in the queue, but a rover's job that is already running is not stopped for them, so the
     mainline may wait up to one run's `--time`.
5. **Write the protocol**: copy `templates/protocol.md` to `rovers/<slug>/protocol.md`, fill in cape's fields and the
   loop's fields, and leave no `<...>` behind.
   - `budget.cost`: estimate it from the cost of several rounds of experiments. At each submission cape counts the job as
     if it ran for its whole `--time`, and refuses it if that goes over.
   - `scope`: make `allow` wide enough for all the code the rover may change (`"*"` is fine). In `deny`, put the files
     that would make its conclusions untrustworthy if changed: evaluation, data loading, metrics, `exps/project.yaml`.
     cape does not enforce scope during the flight. At the review, `cape inspect` lists the changes outside `allow` or
     inside `deny`, and the user decides on each.
   - The body is what the user knows and passes on to the rover. Copy the relevant lessons from LESSONS word for word,
     with their source. A rover never logs in to a cluster, so turn advice like "log in and check" into "check it in a
     job on a compute node and print the result to `log.txt`".
   - "Verified way to run": the full `cape submit` command of the mainline's latest successful run of this kind, copied
     exactly from the implementation record in its plan.md and from its `run_manifest.json`, with its exp_id and run_id.
     Take out assignments of the variables in `rover_env:` and of the tracker's switch, because an assignment in the
     command would override them. If there is no such run, write "None".
6. **Show the user the whole protocol.** When they say it can fly, commit, push, and launch it with
   the loop chosen in step 3. If cape refuses, fix the protocol for the reason it gives, show the user what changed, commit, push and launch again.

## In flight

- **Progress**: look at `cape tower`, `cape inspect <slug>` and the rover's `rovers/<slug>/journal.md` (the first line
  of inspect gives its worktree). Tell the user in a few sentences: the question it is on, how far it is, what it has
  spent out of its budget, any failures or changes outside its scope, and what it decided on the user's behalf.
- **Leave a message**: write the full text with the user. When they agree, `cape tell <slug> "<message>"`.
- **Change the mission**: edit only the copy on main. If the header changed, raise the first number of `version` by 1; if
  only the body changed, raise the second. When the user agrees, commit and push, then tell the rover the new version and
  what changed with `cape tell`. A new `budget.cost` counts as soon as it is pushed; everything else counts once the
  rover has read the message.
- **Call it back**: `cape abort <slug> --reason "<reason>"`, then review it for salvage.

## Review a rover that landed or was aborted

1. **Prepare the review as its loop asks.** Run `cape inspect <slug>`, then the command on its `read:` line. That prints
   the loop's README as it was **when this rover set out**; the current one may differ. Follow its section on how to
   read a returned rover ("回收时怎么读" in rovers launched with an older, Chinese loop). The rover's own files use the
   section names of that version.
2. **Add its path.** Tell the user they can see every step it took in the monitor: `python3 -m monitor`, run in the cape
   repository (Launch, step 3, shows how to find it). If inspect shows an `extension` line, go through every extension in main's protocol: does the report answer each
   question asked there, and respond to each point of feedback? Point out what is missing.
3. **Changes outside the scope.** For each file under OUTSIDE SCOPE, give the rover's reason and ask the user to accept
   or reject it. For IGNORED BY GIT: tell the user that a catch will not bring source files listed there; data files
   listed there belong in `$DATA_ROOT/data/`, so the user decides whether to move or delete them.
4. **Suggest one of the three, with a one-sentence reason. The user decides.**
   - **catch** (code and records): `cape catch <slug> --allow-outside <path> ...`, one `--allow-outside` for each
     outside file the user accepted. For each one they rejected, first restore it in the rover's worktree to its version
     at the common ancestor with main, commit and push.
   - **salvage** (records only): `cape salvage <slug>`. The code stays on the rover's branch.
   - **extend** (it goes on working): see "Extend a landed rover" below, and stop here for now.

   Merge a rover only with `cape catch` or `cape salvage`, never with git by hand: they also keep the records straight.
5. **Endorse.** For each experiment the rover `concluded`, ask the user. Endorsed:
   `cape exps set --exp <id> endorsement=human`. Not endorsed: `cape exps archive`. For one without a conclusion, ask
   whether to mark it `abandoned`.
6. **Lessons.** Ask the user about each lesson the report proposes. Write the endorsed ones into `exps/LESSONS.md`:
   `- **<lesson>** (source: <exp_id>, rover <slug>)`. List the new questions the rover raised.
7. **Clean up.** For each experiment, follow "Clean up" in skill `conduct-experiments`. List every data directory the
   rover created with its full path and whether the user wants to keep it. cape never deletes data, so the user deletes
   those themselves.

## Extend a landed rover

An extension makes sense when the user believes in the rover's direction and wants it to go deeper, or has a new direction
that can start from what it built. Whether to extend, and where to, is the user's decision. Give them the evidence and
leave the judgement to them: what the report says it would do with more budget, each experiment's conclusion, and the
costs. Only a rover that has landed and has not been caught or salvaged can be extended.

1. Fill in `templates/extension.md` with the user and append it to `rovers/<slug>/protocol.md` on main. If you change the
   header (more budget), raise the first number of `version` by 1; otherwise raise the second.
2. When the user agrees, commit, push and run `cape extend <slug>`, with a message if the user has more to say.
3. The rover is active again: look after it as in "In flight". When it lands again, review it from step 1.
