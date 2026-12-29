"""`worktree-env rm <slot>`: stop a worktree's stack, delete its data and remove it."""

import argparse
import subprocess
from pathlib import Path
from typing import final

from cli_kit import cli, proc
from cli_kit.outcome import Done, NothingToDo, Precondition, changed
from cli_kit.terminal import ask
from git_default_branch import default_branch

from worktree_env import branches, context, slots
from worktree_env.context import Context

_DESCRIPTION = """\
Removes the worktree in a slot, such as wt3, freeing the slot: runs the project's down command
there, which stops its stack and deletes its data, then removes the worktree. The branch is kept,
and it says how many of its commits aren't on the base branch yet. It won't remove one
with uncommitted changes or commits on no branch, which removing it would lose. In a repository
in the agent worktree pool, it won't remove one on a branch that agent slots are still working for,
or when it can't tell whether any are, as removing it could strand their work. It asks you to type
the slot's name first.
"""

# A repository is in the agent worktree pool when its main checkout has one of these files.
_AGENT_POOL_SETTINGS = (".config/agent-worktrees.toml", "agent-worktrees.toml")


@final
class _Arguments(argparse.Namespace):
    """rm's one argument, the slot, which argparse always gives as it's required."""

    slot: str

    def __init__(self, *, slot: str, **parsed: object) -> None:
        super().__init__(**parsed)
        self.slot = slot


def register(subparsers: cli.Subparsers) -> None:
    parser = subparsers.add_command(
        "rm",
        "stop a worktree's stack, delete its data and remove it",
        _DESCRIPTION,
        _Arguments,
        lambda args: rm(context.load(), args.slot),
    )
    _ = parser.add_argument("slot", help="the slot to free, such as wt3")


def rm(ctx: Context, slot: str) -> Done | NothingToDo:
    if slot == slots.MAIN:
        raise Precondition("The main checkout can't be removed.")
    if slot not in {slots.numbered(n) for n in range(1, ctx.project.slots + 1)}:
        raise Precondition(f"{slot} isn't a slot.", f"Slots are wt1 to wt{ctx.project.slots}.")
    worktree = ctx.used().get(slot)
    if worktree is None:
        return NothingToDo(f"{slot} isn't in use.")
    path = str(worktree.path)

    if changes := proc.output("git", "-C", path, "status", "--porcelain"):
        raise Precondition(f"{slot} has uncommitted changes.", *changes.splitlines())
    if unreachable := proc.output(
        "git", "-C", path, "log", "--oneline", "HEAD", "--not", "--branches", "--remotes"
    ):
        raise Precondition(
            f"{slot} has commits on no branch, which removing it would lose.",
            *unreachable.splitlines(),
        )
    in_agent_pool = any((ctx.main / settings).is_file() for settings in _AGENT_POOL_SETTINGS)
    if worktree.branch is not None and in_agent_pool:
        _refuse_while_agent_slots_work_for(worktree.branch, worktree.path, slot)
    if ask(f"This stops {slot}'s stack and deletes its data. Type {slot} to remove it: ") != slot:
        raise Precondition("Not confirmed, so nothing was removed.")

    kept = () if worktree.branch is None else (_kept(ctx, worktree.branch),)
    if ctx.project.down:
        context.run_in(worktree.path, ctx.project.down)
        changed(f"Ran {' '.join(ctx.project.down)}.")
    _ = proc.output("git", "worktree", "remove", path)
    changed(f"Removed {path}.")
    return Done(f"Freed {slot}.", *kept)


def _kept(ctx: Context, branch: str) -> str:
    """Says the branch outlives its worktree, and how much of it is still to reach the base."""
    base = ctx.project.base or default_branch(ctx.main, ask_remote=False)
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


def _refuse_while_agent_slots_work_for(branch: str, directory: Path, slot: str) -> None:
    """Raises Precondition while an agent slot is working for the branch, by the pool's own
    account, or when the pool can't say. Every repository in the pool has devbox."""
    command = ("devbox", "run", "--", "task", "agent:in-use", f"BRANCH={branch}")
    result = subprocess.run(command, cwd=directory, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise Precondition(
            f"Can't tell whether agent slots are working for {branch}, so {slot} wasn't removed.",
            f"{' '.join(command)} failed:",
            *result.stderr.strip().splitlines(),
        )
    if working := [line for line in result.stdout.splitlines() if line.strip()]:
        raise Precondition(
            f"Agent slots are still working for {branch}, which removing {slot} could strand.",
            *working,
            "Land or discard their work first: `task agent:land` from inside the slot, or"
            + " `task agent:discard SLOT=slot-NN` from the main checkout.",
        )
