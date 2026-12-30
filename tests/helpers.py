"""Throwaway git repositories for tests."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

GIT_ID = ["-c", "user.name=cape-test", "-c", "user.email=cape-test@example.invalid", "-c", "commit.gpgsign=false"]


def git(cwd, *args) -> str:
    return subprocess.run(["git", *GIT_ID, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def make_repo(files: dict[str, str]) -> Path:
    """A new repo `<tmp>/proj` with these files committed on main."""
    root = Path(tempfile.mkdtemp(prefix="cape-test-")).resolve() / "proj"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    return root
