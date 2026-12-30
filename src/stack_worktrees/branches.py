"""Reading a repository's branches, and fetching its remote's."""

import os
import subprocess
from pathlib import Path

from cli_kit import proc
from git_default_branch import remote_to_ask

from stack_worktrees.standing import Standing, compared

_FETCH_TIMEOUT_SECONDS = 60


def remote_of(repo: Path) -> str | None:
    """The remote to go by: the only one, or origin among several."""
    return remote_to_ask(proc.output("git", "-C", str(repo), "remote").splitlines())


def fetch(repo: Path, remote: str) -> bool:
    """Whether the remote's branches were fetched. Moves no local branch, and never asks for a
    password: a remote that wants one, or can't be reached, isn't fetched."""
    env = os.environ | {
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_SSH_COMMAND": os.environ.get("GIT_SSH_COMMAND", "ssh") + " -o BatchMode=yes",
    }
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "fetch", "--quiet", remote],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            env=env,
            timeout=_FETCH_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False
    return result.returncode == 0


def local_ref(branch: str) -> str:
    return f"refs/heads/{branch}"


def remote_ref(remote: str, branch: str) -> str:
    return f"refs/remotes/{remote}/{branch}"


def exists(repo: Path, ref: str) -> bool:
    return proc.succeeds("git", "-C", str(repo), "show-ref", "--verify", "--quiet", ref)


def standing(repo: Path, branch: str, remote: str | None, *, fetched: bool) -> Standing:
    """How branch's local copy stands to the remote's. When the remote wasn't fetched, a local
    copy counts as the only one, as what's known of the remote's may be out of date."""
    is_local = exists(repo, local_ref(branch))
    is_remote = remote is not None and exists(repo, remote_ref(remote, branch))
    if remote is None or not is_remote:
        return Standing.ONLY_LOCAL if is_local else Standing.NOWHERE
    if not is_local:
        return Standing.ONLY_REMOTE
    if not fetched:
        return Standing.ONLY_LOCAL
    sides = f"{local_ref(branch)}...{remote_ref(remote, branch)}"
    counts = proc.output("git", "-C", str(repo), "rev-list", "--left-right", "--count", sides)
    ahead, behind = counts.split()
    return compared(int(ahead), int(behind))


def not_yet_on(repo: Path, branch: str, base: str) -> int | None:
    """How many of branch's commits are on neither the local base branch nor the remote's, as last
    fetched. None when there's no such base branch."""
    remote = remote_of(repo)
    refs = [local_ref(base), *([remote_ref(remote, base)] if remote else [])]
    bases = [ref for ref in refs if exists(repo, ref)]
    if not bases:
        return None
    return int(
        proc.output(
            "git",
            "-C",
            str(repo),
            "rev-list",
            "--count",
            local_ref(branch),
            "--not",
            *bases,
        )
    )
