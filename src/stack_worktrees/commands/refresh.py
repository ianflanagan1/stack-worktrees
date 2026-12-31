"""`stack-worktrees refresh`: bring the stack of this main or stack worktree up to date with its
code."""

import argparse
from typing import final

from cli_kit import cli
from cli_kit.outcome import Done, Precondition

from stack_worktrees import context
from stack_worktrees.context import Context

_DESCRIPTION = """\
Runs the project's on-refresh-main-or-stack-worktree-command in this main or stack worktree, which
brings its running stack up to date with its code: whatever the project needs after new commits,
such as installing dependencies, rebuilding images and running migrations. Run it after commits
land on the worktree's branch, before testing them in the app. It keeps the stack's data.
"""


@final
class _Arguments(argparse.Namespace):
    """The command takes no arguments."""


def register(subparsers: cli.Subparsers) -> None:
    _ = subparsers.add_command(
        "refresh",
        "bring the stack of this main or stack worktree up to date with its code",
        _DESCRIPTION,
        _Arguments,
        lambda _: refresh(context.load()),
    )


def refresh(ctx: Context) -> Done:
    name = ctx.name_of(ctx.here)
    if name is None:
        raise Precondition(
            f"{ctx.here} isn't the main worktree or a stack worktree, so it has no stack."
        )
    command = context.commands_here(ctx.here).on_refresh
    if not command:
        raise Precondition(
            "The project sets no on-refresh-main-or-stack-worktree-command.",
            "Set on-refresh-main-or-stack-worktree-command under [commands] in"
            + " .config/stack-worktrees.toml.",
        )
    context.run_in(ctx, name, ctx.here, command)
    url = ctx.url(name)
    return Done(f"Refreshed {name}.", *(() if url is None else (url,)))
