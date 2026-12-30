---
# A rover's mission. cape reads this header (main's copy is the one that counts); the rover's agent reads the body.
# Replace every <...>. A change to the header raises version's first number by 1; a change to the body only, the second.
# cape's fields:
slug: {{slug}}
version: "1.0"
scope: {allow: ["<files, folders (ending in /) or globs the rover may change; be generous, * is fine>"], deny: ["<what would make its conclusions untrustworthy if changed: evaluation, data loading, metrics>", "exps/project.yaml"]}
cluster: <cluster name>               # must be listed under clusters in exps/project.yaml
env: <an environment in exps/ENV.md validated on that cluster>
budget: {cost: "<amount> <that cluster's cost unit>"}
use_mainline_slot: false             # true: the rover may also use the last slot, which the Job Pool keeps for the mainline
# The research loop's fields: add them here as "Protocol fields" in its README says (fields under budget go into the budget above).
---

## Background

<!-- Why this question; how it relates to where the mainline is now (cite exp_id). -->

## Known pitfalls (from LESSONS)

<!-- The entries of exps/LESSONS.md that bear on this question, word for word, with their source exp_id. If none: "None". -->

## Verified way to run

<!-- The submit command of the mainline's latest successful run of this kind, copied exactly. The rover starts from it and
     changes only what its experiment varies.
     - Source: <exp_id> / <run_id> (done, records collected)
     - Full command: `cape submit --exp <exp_id> --trial <trial> ... -- <command>`
     - Environment variables and prefixes in the command (such as `PYTHONPATH=src`), and what each is for:
     - Assignments taken out: <the variables of rover_env and of the tracker's switch>. env: and rover_env: set them; do
       not set them in the command.
     If the mainline has no successful run of this kind: "None". -->

## Possible routes (suggestions, not requirements)

<!-- A few candidate ideas. The rover may take none of them. -->

## Constraints

<!-- What it must respect: data splits that must not change, how to evaluate, limits on dependencies, ... -->

## Do not try

<!-- What is known not to work or is not allowed, with the reason. -->
