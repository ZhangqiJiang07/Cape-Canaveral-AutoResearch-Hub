# Environments

<!-- The environments this project's jobs run in, one section each (format: cape/lab_infra/records/envledger.py). Written by
`cape init`. Replace every value that says "FILL: ..." with the real one.

Skill `onboard-projects` does all of this with you. Activation is one of conda / venv / modules / container. With none of them, a job uses the machine's own python.
To fill in `validated`: once every other field is filled in, committed and pushed, create an experiment (for example
`cape exps new --slug env-check --question "Does the environment {{env}} work on {{cluster}}?"`), run the witness command once
with `cape submit --env {{env}}`, `cape collect` it, check that the output matches `expect`, then write the date and the job id here.
Without a date in `validated`, `cape launch` does not let a rover use the environment. -->

### env: {{env}}
where: {{cluster}}
conda: FILL: path of the conda environment; for venv / modules / container, use that field instead; for the machine's own python, delete this line
how: FILL: in one sentence, what this environment is and how it was built
versions: FILL: the main versions, such as python 3.11, torch 2.5+cu124
witness: FILL: a one-line command that proves the environment works, such as python -c "import torch; print('WITNESS', torch.__version__, torch.cuda.is_available())"
expect: FILL: a regular expression the witness output must match, such as ^WITNESS 2\..* True$
validated: FILL: after running the witness, the date and job id, such as 2026-12-20 (job 1800000)
