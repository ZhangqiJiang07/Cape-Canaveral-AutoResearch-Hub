"""The toy project (tests/fixtures/toy/) as a real repository with an origin, bound to the local cluster.

Used by the tests, and by the acceptance runs with a real agent (Phase 2 steps 3 and 4):
    python3 -c "from tests.toy import make_toy; print(make_toy('<dir>'))"
"""
from __future__ import annotations

import shutil
from pathlib import Path

from tests.helpers import git

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "toy"


def make_toy(base) -> Path:
    base = Path(base).resolve()
    root = base / "toy"
    shutil.copytree(FIXTURE, root)
    py = root / "exps" / "project.yaml"
    py.write_text(py.read_text().replace("{{CODE_DIR}}", str(base / "remote" / "toy"))
                  .replace("{{DATA_ROOT}}", str(base / "data")))
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "toy project")
    proto = root / "rovers" / "fit" / "protocol.md"
    proto.write_text(proto.read_text().replace("{{BASE_COMMIT}}", git(root, "rev-parse", "HEAD")))
    git(root, "commit", "-q", "-am", "protocol fit: baseline commit")
    git(base, "init", "-q", "--bare", str(base / "origin.git"))
    git(root, "remote", "add", "origin", str(base / "origin.git"))
    git(root, "push", "-q", "-u", "origin", "main")
    return root
