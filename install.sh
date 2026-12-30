#!/bin/bash
# Install Cape Canaveral for this user, on macOS or Linux. Run it from the cloned repository: ./install.sh
#
# It does three things, and nothing else:
#   1. links bin/cape to ~/.local/bin/cape
#   2. links the skills in skills/ into the skill folder of each coding agent it finds
#   3. runs `cape job-pool tick` every 60 seconds (launchd on macOS, cron on Linux)
# It needs no root, installs no package and does not change your shell's settings. Run it again at any time: after
# `git pull` brought new skills, or after your PATH or your python3 changed (the timer keeps those of this moment).
set -u

REPO="$(cd "$(dirname "$0")" && pwd -P)"
LABEL=lab.canaveral.cape.tick
TICK="$HOME/.cape/tick.sh"
LOG="$HOME/.cape/logs/tick.log"
RAN="$HOME/.cape/logs/last_scheduled_tick"           # cape writes it when the timer's tick ran

if [ -t 1 ]; then B=$'\033[1m' G=$'\033[32m' Y=$'\033[33m' R=$'\033[31m' C=$'\033[36m' N=$'\033[0m'
else B='' G='' Y='' R='' C='' N=''; fi
step() { printf '\n%s%s%s\n' "$B" "$1" "$N"; }
ok()   { printf '  %s✓%s %s\n' "$G" "$N" "$1"; }
note() { printf '  %s!%s %s\n' "$Y" "$N" "$1"; }
die()  { printf '  %s✗ %s%s\n' "$R" "$1" "$N" >&2; exit 1; }
has()  { command -v "$1" >/dev/null 2>&1; }

# link <target> <link>: make the link; replace an older link to a cape repository, never anything else.
link() {
    if [ -L "$2" ]; then
        local old; old="$(readlink "$2")"
        [ "$old" = "$1" ] && return 0
        case "$old" in */"${1#"$REPO"/}") ;; *) note "$2 links to $old: left as it is"; return 1 ;; esac
    elif [ -e "$2" ]; then
        note "$2 exists and is not a link: left as it is"; return 1
    fi
    ln -sfn "$1" "$2"
}

# ---------------------------------------------------------------- what is needed
step "Checking this computer"
case "$(uname -s)" in
    Darwin) OS=macos ;;
    Linux)  OS=linux ;;
    *)      die "$(uname -s) is not supported: cape runs on macOS and Linux" ;;
esac
has git || die "git not found: install it first"
has python3 || die "python3 not found: install Python 3.9 or newer first"
PY="$(python3 -c 'import sys; print(sys.executable if sys.version_info >= (3, 9) else "")')"
[ -n "$PY" ] || die "$(python3 --version) is too old: cape needs Python 3.9 or newer"
[ "$OS" = macos ] || has crontab || die "crontab not found: install cron first (such as the package cron or cronie)"
[ -z "${CAPE_HOME:-}" ] || die "CAPE_HOME is set: it is only for tests. Unset it and run this again"
ok "$OS, $(python3 --version), $(git --version | cut -d' ' -f1-3)"

# ---------------------------------------------------------------- 1. the command
step "1. The cape command"
mkdir -p "$HOME/.local/bin" "$HOME/.cape/logs"
link "$REPO/bin/cape" "$HOME/.local/bin/cape" || die "cape is not installed: move that file away and run this again"
ok "$HOME/.local/bin/cape ($("$REPO/bin/cape" --version))"
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) export PATH="$HOME/.local/bin:$PATH"
       note "~/.local/bin is not on your PATH. Add this line to your shell's startup file (~/.zshrc, ~/.bashrc):"
       printf '      export PATH="$HOME/.local/bin:$PATH"\n' ;;
esac

# ---------------------------------------------------------------- 2. the skills
step "2. The skills"
FOUND=0
# skills_for <agent> <its skill folder> <yes if the agent is here>
skills_for() {
    if [ "$3" != yes ]; then printf '  - %s: not found, skipped\n' "$1"; return; fi
    local s l names='' skipped=0
    mkdir -p "$2"
    for l in "$2"/*; do                                  # a skill that this repository no longer has
        if [ -L "$l" ] && [ ! -e "$l" ]; then
            case "$(readlink "$l")" in "$REPO"/skills/*) rm "$l" ;; esac
        fi
    done
    for s in "$REPO"/skills/*/; do
        s="${s%/}"
        if link "$s" "$2/${s##*/}"; then names="$names${names:+, }${s##*/}"; else skipped=1; fi
    done
    FOUND=$((FOUND + 1))
    [ -z "$names" ] || ok "$1: $names"
    [ "$skipped" = 0 ] || note "$1: some skills were not linked (see above)"
}
here() { if has "$1" || [ -d "$2" ]; then echo yes; fi; }
skills_for "Claude Code" "$HOME/.claude/skills" "$(here claude "$HOME/.claude")"
skills_for "Codex" "$HOME/.codex/skills" "$(here codex "$HOME/.codex")"
skills_for "Antigravity" "$HOME/.gemini/config/skills" "$(here agy "$HOME/.gemini/config")"
[ "$FOUND" -gt 0 ] || note "No coding agent found. Install one (Claude Code, Codex, Antigravity), then run this again"
has codex || note "Rovers run on the Codex CLI, which was not found. Install it and log in before you launch one"

# ---------------------------------------------------------------- 3. the timer
step "3. The Job Pool's timer"
{
    printf '#!/bin/bash\n# One round of the Job Pool. Written by %q; the timer runs it every 60 seconds.\n' "$REPO/install.sh"
    printf 'export PATH=%q\n' "$PATH"                    # so that a rover it wakes finds its agent
    printf 'export PYTHONPATH=%q\n' "$REPO"
    printf 'cd %q && exec %q -m cape job-pool tick >> %q 2>&1\n' "$REPO" "$PY" "$LOG"
} > "$TICK.new" && chmod 700 "$TICK.new" && mv "$TICK.new" "$TICK" || die "could not write $TICK"
BEFORE="$(cat "$RAN" 2>/dev/null)"

if [ "$OS" = macos ]; then
    PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
    mkdir -p "${PLIST%/*}"
    XTICK="$(printf '%s' "$TICK" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g')"
    cat > "$PLIST" <<END
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$XTICK</string></array>
  <key>StartInterval</key><integer>60</integer>
  <key>RunAtLoad</key><true/>
</dict></plist>
END
    DOMAIN="gui/$(id -u)"
    launchctl bootout "$DOMAIN/$LABEL" >/dev/null 2>&1
    for i in 1 2 3 4 5 6; do                             # the old one takes a moment to go
        ERR="$(launchctl bootstrap "$DOMAIN" "$PLIST" 2>&1)" && ERR='' && break
        sleep 1
    done
    [ -z "$ERR" ] || die "launchd refused the timer: $ERR"
    WAIT=20; WHERE="$PLIST"
else
    OLD="$(LC_ALL=C crontab -l 2>&1)" || case "$OLD" in  # an empty crontab is fine; any other failure is not
        *"no crontab"*) OLD='' ;;
        *) die "could not read your crontab: $OLD" ;;
    esac
    {
        [ -z "$OLD" ] || printf '%s\n' "$OLD" | grep -vF -e '-m cape job-pool tick' -e '# cape: Job Pool timer'
        printf '* * * * * /bin/bash "$HOME/.cape/tick.sh" # cape: Job Pool timer\n'
    } | crontab - || die "could not write your crontab"
    WAIT=75; WHERE="your crontab"
fi
printf '  waiting for its first run (up to %s s) ' "$WAIT"
i=0
while [ "$(cat "$RAN" 2>/dev/null)" = "$BEFORE" ]; do
    i=$((i + 1))
    if [ "$i" -gt "$WAIT" ]; then
        printf '\n'
        [ "$OS" = macos ] || note "Is the cron service running?"
        die "the timer is set in $WHERE, but it has not run. Its output: $LOG"
    fi
    printf '.'; sleep 1
done
printf '\n'
ok "running every 60 seconds ($WHERE)"

# ---------------------------------------------------------------- done
printf '%s' "$C"
cat <<'END'

 ██████╗ █████╗ ██████╗ ███████╗
██╔════╝██╔══██╗██╔══██╗██╔════╝
██║     ███████║██████╔╝█████╗
██║     ██╔══██║██╔═══╝ ██╔══╝
╚██████╗██║  ██║██║     ███████╗
 ╚═════╝╚═╝  ╚═╝╚═╝     ╚══════╝
 ██████╗ █████╗ ███╗   ██╗ █████╗ ██╗   ██╗███████╗██████╗  █████╗ ██╗
██╔════╝██╔══██╗████╗  ██║██╔══██╗██║   ██║██╔════╝██╔══██╗██╔══██╗██║
██║     ███████║██╔██╗ ██║███████║██║   ██║█████╗  ██████╔╝███████║██║
██║     ██╔══██║██║╚██╗██║██╔══██║╚██╗ ██╔╝██╔══╝  ██╔══██╗██╔══██║██║
╚██████╗██║  ██║██║ ╚████║██║  ██║ ╚████╔╝ ███████╗██║  ██║██║  ██║███████╗
 ╚═════╝╚═╝  ╚═╝╚═╝  ╚═══╝╚═╝  ╚═╝  ╚═══╝  ╚══════╝╚═╝  ╚═╝╚═╝  ╚═╝╚══════╝
END
printf '%s\n%s is installed. Keep this folder: everything runs from it.%s\n' "$N" "${B}Cape Canaveral" "$N"
cat <<END

  Next
    the quick start: $REPO/README.md

  To see what is going on
    cape tower                                  what needs you, jobs, rovers
    (cd $REPO && python3 -m monitor)
                                                the same in a browser, with every step of each rover
  Optional
    notifications in Feishu when something needs you: README, "Notifications"
END
