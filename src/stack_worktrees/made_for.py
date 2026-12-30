"""The branch a worktree was made for, which `stack-worktrees new` records in the worktree's own git
directory, so that git deletes the record with the worktree."""

from pathlib import Path

from cli_kit import proc

# worktree-hooks reads it too, to stop Claude switching the worktree to another branch.
_FILE = "stack-worktrees-branch"  # COUPLED:stack-worktrees-branch-file: writer


def _file(worktree: Path) -> Path:
    git_directory = proc.output("git", "-C", str(worktree), "rev-parse", "--absolute-git-dir")
    return Path(git_directory) / _FILE


def record(worktree: Path, branch: str) -> None:
    _ = _file(worktree).write_text(f"{branch}\n")


def read(worktree: Path) -> str | None:
    """The branch worktree was made for, or None when none was recorded, as for the main worktree
    and a worktree made without stack-worktrees, or its directory is gone."""
    if not worktree.is_dir():
        return None
    try:
        return _file(worktree).read_text().strip() or None
    except FileNotFoundError:
        return None
