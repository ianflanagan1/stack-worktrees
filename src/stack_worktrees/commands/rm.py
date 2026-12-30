"""`stack-worktrees rm <name>`: stop a stack worktree's stack, delete its data and remove it."""

import argparse
import subprocess
from pathlib import Path
from typing import final

from cli_kit import cli, proc
from cli_kit.outcome import Done, NothingToDo, Precondition, changed
from cli_kit.terminal import ask
from git_default_branch import default_branch

from stack_worktrees import branches, context, names
from stack_worktrees.context import Context

_DESCRIPTION = """\
Removes a stack worktree, such as stack-worktree-3, freeing its name: runs the project's down
command there, which stops its stack and deletes its data, then removes the stack worktree. The
branch is kept, and it says how many of its commits aren't on the base branch yet. It won't remove
one with uncommitted changes or commits on no branch, which removing it would lose. In a repository
on the worktree pool, it won't remove one on a branch that pool worktrees are still working for, or
when it can't tell whether any are, as removing it could strand their work. It asks you to type its
name first.
"""

# A repository is in the worktree pool when its main worktree has one of these files.
_POOL_SETTINGS = (".config/pool-worktrees.toml", "pool-worktrees.toml")


@final
class _Arguments(argparse.Namespace):
    """rm's one argument, the stack worktree's name, which argparse always gives as it's
    required."""

    name: str

    def __init__(self, *, name: str, **parsed: object) -> None:
        super().__init__(**parsed)
        self.name = name


def register(subparsers: cli.Subparsers) -> None:
    parser = subparsers.add_command(
        "rm",
        "stop a stack worktree's stack, delete its data and remove it",
        _DESCRIPTION,
        _Arguments,
        lambda args: rm(context.load(), args.name),
    )
    _ = parser.add_argument("name", help="the stack worktree to remove, such as stack-worktree-3")


def rm(ctx: Context, name: str) -> Done | NothingToDo:
    if name == names.MAIN:
        raise Precondition("The main worktree can't be removed.")
    if name not in {names.numbered(n) for n in range(1, ctx.project.max_stack_worktrees + 1)}:
        raise Precondition(
            f"{name} isn't a stack worktree.",
            f"They are stack-worktree-1 to stack-worktree-{ctx.project.max_stack_worktrees}.",
        )
    worktree = ctx.used().get(name)
    if worktree is None:
        return NothingToDo(f"{name} isn't in use.")
    path = str(worktree.path)

    if changes := proc.output("git", "-C", path, "status", "--porcelain"):
        raise Precondition(f"{name} has uncommitted changes.", *changes.splitlines())
    if unreachable := proc.output(
        "git",
        "-C",
        path,
        "log",
        "--oneline",
        "HEAD",
        "--not",
        "--branches",
        "--remotes",
    ):
        raise Precondition(
            f"{name} has commits on no branch, which removing it would lose.",
            *unreachable.splitlines(),
        )
    in_pool = any((ctx.main / settings).is_file() for settings in _POOL_SETTINGS)
    if worktree.branch is not None and in_pool:
        _refuse_while_pool_worktrees_work_for(worktree.branch, worktree.path, name)
    down = context.commands_here(worktree.path).down
    if ask(f"This stops {name}'s stack and deletes its data. Type {name} to remove it: ") != name:
        raise Precondition("Not confirmed, so nothing was removed.")

    kept = () if worktree.branch is None else (_kept(ctx, worktree.branch),)
    if down:
        context.run_in(ctx, name, worktree.path, down)
        changed(f"Ran {' '.join(down)}.")
    _ = proc.output("git", "worktree", "remove", path)
    changed(f"Removed {path}.")
    return Done(f"Freed {name}.", *kept)


def _kept(ctx: Context, branch: str) -> str:
    """Says the branch outlives its stack worktree, and how much of it is still to reach the
    base."""
    base = ctx.project.base_branch or default_branch(ctx.main, ask_remote=False)
    count = None if base is None else branches.not_yet_on(ctx.main, branch, base)
    match count:
        case None:
            return f"Kept branch {branch}."
        case 0:
            return f"Kept branch {branch}: all its commits are on {base}."
        case 1:
            return f"Kept branch {branch}: 1 commit isn't on {base} yet."
        case _:
            return f"Kept branch {branch}: {count} commits aren't on {base} yet."


def _refuse_while_pool_worktrees_work_for(branch: str, directory: Path, name: str) -> None:
    """Raises Precondition while a pool worktree is working for the branch, by the pool's own
    account, or when the pool can't say. Every repository in the pool has devbox."""
    command = ("devbox", "run", "--", "task", "pool:in-use", f"BRANCH={branch}")
    result = subprocess.run(command, cwd=directory, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise Precondition(
            f"Can't tell whether pool worktrees are working for {branch}, so {name}"
            + " wasn't removed.",
            f"{' '.join(command)} failed:",
            *result.stderr.strip().splitlines(),
        )
    if working := [line for line in result.stdout.splitlines() if line.strip()]:
        raise Precondition(
            f"Pool worktrees are still working for {branch}, which removing {name} could strand.",
            *working,
            "Land or discard their work first: `task pool:land` from inside the pool worktree, or"
            + " `task pool:discard POOL_WORKTREE=pool-worktree-NN` from the main worktree.",
        )
