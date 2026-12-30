"""Local git operations."""
from __future__ import annotations

import subprocess
from pathlib import Path

from cape.errors import CapeError


def git(cwd: Path, *args, check: bool = True, strip: bool = True) -> str:
    """Run git; its stdout, stripped unless strip=False (porcelain output starts with a significant space)."""
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise CapeError(f"git {' '.join(args)} failed in {cwd}:\n{(p.stderr or p.stdout).strip()}")
    return p.stdout.strip() if strip else p.stdout


def ok(cwd: Path, *args) -> bool:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True).returncode == 0


def not_a_repository(start) -> CapeError:
    return CapeError(f"{start} is not inside a git repository: run cape inside the project's repository "
                     "(its main checkout, or a rover's worktree)")


def main_checkout(start: Path) -> Path:
    """The project's main checkout, also when called from inside one of its worktrees (e.g. a rover's)."""
    p = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir"],
                       cwd=start, capture_output=True, text=True)
    if p.returncode != 0:
        raise not_a_repository(start)
    top, common = (Path(x) for x in p.stdout.strip().splitlines()[:2])
    return common.parent if common.name == ".git" else top


def toplevel(start: Path) -> Path:
    """The checkout `start` is in: the main checkout or a worktree."""
    p = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--show-toplevel"], cwd=start, capture_output=True, text=True)
    if p.returncode != 0:
        raise not_a_repository(start)
    return Path(p.stdout.strip())


def current_branch(cwd: Path) -> str:
    """The branch checked out (also before its first commit); "HEAD" when detached."""
    p = subprocess.run(["git", "symbolic-ref", "--short", "-q", "HEAD"], cwd=cwd, capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else git(cwd, "rev-parse", "--abbrev-ref", "HEAD")


def head(cwd: Path) -> str:
    return git(cwd, "rev-parse", "HEAD")


def tracked_changes(cwd: Path) -> list[str]:
    out = git(cwd, "status", "--porcelain", "--untracked-files=no", strip=False)
    return [l for l in out.splitlines() if l.strip()]


def branch_exists(cwd: Path, branch: str) -> bool:
    return ok(cwd, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")


def remote_branch_exists(cwd: Path, branch: str) -> bool:
    return bool(git(cwd, "ls-remote", "--heads", "origin", branch))


def commit(cwd: Path, paths: list[str], message: str) -> str | None:
    """Commit exactly these paths; returns the new sha, or None if they had no changes."""
    git(cwd, "add", "--", *paths)
    if not git(cwd, "diff", "--cached", "--name-only", "--", *paths):
        return None
    git(cwd, "commit", "-q", "-m", message, "--", *paths)
    return head(cwd)
