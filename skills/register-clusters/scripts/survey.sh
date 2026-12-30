# What a Slurm cluster says about itself. Read-only; run it once, from the user's computer:
#     ssh -o BatchMode=yes <host> bash -s < survey.sh
# A command that is missing or refused prints its error under its heading; the rest still runs.
part() { printf '\n== %s\n' "$1"; }
run()  { timeout 20 "$@" 2>&1 | head -60; }

part "login node"
echo "user $(id -un) on $(hostname)"; echo "home $HOME"
for c in python3 git sbatch squeue sacct; do printf '%s: ' "$c"; command -v "$c" || echo "not found"; done
python3 --version 2>&1; git --version 2>&1

part "partitions: name (* default) | time limit | default time | state | nodes | CPUs | MB | GPUs as gpu:<model>:<count>"
run sinfo -h -o '%P|%l|%L|%a|%D|%c|%m|%G'

part "partition settings: limits, QOS, and prices if the cluster bills (TRESBillingWeights)"
timeout 20 scontrol show partition 2>&1 \
    | grep -oE '(PartitionName|QoS|AllowQos|DefaultTime|MaxTime|MaxNodes|PreemptMode|TRESBillingWeights|DefMemPer[A-Za-z]+|MaxMemPer[A-Za-z]+)=[^ ]+' | head -80

part "this user's accounts: account | partition | QOS allowed | default QOS"
run sacctmgr -nP show assoc user="$(id -un)" format=account,partition,qos,defaultqos

part "QOS this user may use: name | max running jobs per user | max submitted | max resources per user | max time | can preempt | mode | cost factor"
allowed="$(timeout 20 sacctmgr -nP show assoc user="$(id -un)" format=qos 2>/dev/null | tr ',' '\n' | sort -u | paste -sd, -)"
run sacctmgr -nP show qos ${allowed:+where name="$allowed"} format=name,maxjobspu,maxsubmitpu,maxtrespu,maxwall,preempt,preemptmode,usagefactor

part "modules in a plain (not login) shell, as in a job"
if type module >/dev/null 2>&1; then echo "module works"
else echo "module is not defined; files that may define it:"; ls /etc/profile.d 2>/dev/null | grep -iE 'lmod|module' | sed 's|^|/etc/profile.d/|'; fi

part "storage: this user's home, and other large file systems"
df -hP "$HOME" 2>/dev/null | tail -1
df -hP 2>/dev/null | awk 'NR > 1 && $2 ~ /[TP]$/ {print $6, "size", $2, "free", $4}' | sort -u | head -20

part "cape's job runner"
ls -l "$HOME/tools/cape/cape_run.py" 2>/dev/null || echo "not installed at ~/tools/cape/cape_run.py"
