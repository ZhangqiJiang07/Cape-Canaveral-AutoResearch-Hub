"""python3 -m monitor [--port N] [--app]: serve the read-only monitor on 127.0.0.1 until Ctrl-C."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))    # the cape package of this checkout

from monitor import server  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(prog="python3 -m monitor",
                                 description="A read-only local web page of the lab (Job Pool, projects, experiments) "
                                             "and every rover's state-action trajectory. "
                                             "Listens on 127.0.0.1 only; writes nothing.")
    ap.add_argument("--port", type=int, default=8765, help="the port on 127.0.0.1 (default 8765; 0 picks a free one)")
    ap.add_argument("--app", action="store_true",
                    help="open in a chromeless standalone browser window (--app=URL) with no tab/bookmark bars")
    args = ap.parse_args()
    server.serve(args.port, app_window=args.app)


if __name__ == "__main__":
    main()
