"""A stand-in agent for tests: records each call, prints a thread id on start, exits as told.

    fake_agent.py start <prompt>             prints {"thread_id": "fake-thread"}
    fake_agent.py resume <thread> <prompt>

Environment: FAKE_AGENT_LOG (JSON lines: argv, cwd, its home, the first PATH entry, where `cape` resolves, the
skills it was given), FAKE_AGENT_EXIT (exit code), FAKE_AGENT_SLEEP (seconds); FAKE_HOME is its home.
"""
import json
import os
import shutil
import sys
import time

home = os.environ.get("FAKE_HOME")
skills = sorted(os.listdir(os.path.join(home, "skills"))) if home and os.path.isdir(os.path.join(home, "skills")) else None
with open(os.environ["FAKE_AGENT_LOG"], "a") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(), "home": home,
                        "path0": os.environ.get("PATH", "").split(os.pathsep)[0], "cape": shutil.which("cape"),
                        "skills": skills, "stdin_tty": sys.stdin.isatty()}) + "\n")
if sys.argv[1] == "start" and os.environ.get("FAKE_AGENT_EARLY_TID") and not os.environ.get("FAKE_AGENT_NO_TID"):
    print(json.dumps({"type": "thread.started", "thread_id": "fake-thread"}), flush=True)
if os.environ.get("FAKE_AGENT_TOUCH"):
    with open(os.environ["FAKE_AGENT_TOUCH"], "a") as tf:
        tf.write("touched\n")
time.sleep(float(os.environ.get("FAKE_AGENT_SLEEP") or 0))
if sys.argv[1] == "start" and not os.environ.get("FAKE_AGENT_EARLY_TID") and not os.environ.get("FAKE_AGENT_NO_TID"):
    print(json.dumps({"type": "thread.started", "thread_id": "fake-thread"}), flush=True)
sys.exit(int(os.environ.get("FAKE_AGENT_EXIT") or 0))
