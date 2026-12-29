"""`stack-worktrees refresh`: bring this checkout's stack up to date with its code."""

import argparse
from typing import final

from cli_kit import cli
from cli_kit.outcome import Done, Precondition

from stack_worktrees import context, names
from stack_worktrees.context import Context

_DESCRIPTION = """\
Runs the project's refresh command in this checkout, which brings its running stack up to date with
its code: whatever the project needs after new commits, such as installing dependencies, rebuilding
images and running migrations. Run it after commits land on the checkout's branch, before testing
them in the app. It keeps the stack's data.
"""


@final
class _Arguments(argparse.Namespace):
    """The command takes no arguments."""


def register(subparsers: cli.Subparsers) -> None:
    _ = subparsers.add_command(
        "refresh",
        "bring this checkout's stack up to date with its code",
        _DESCRIPTION,
        _Arguments,
        lambda _: refresh(context.load()),
    )


def refresh(ctx: Context) -> Done:
    name = ctx.name_of(ctx.here)
    if name is None:
        raise Precondition(f"{ctx.here} isn't a stack worktree, so it has no stack.")
    if not ctx.project.refresh:
        raise Precondition(
            "The project sets no refresh command.",
            "Set refresh in .config/ianf-stack-worktrees.toml.",
        )
    context.run_in(ctx.here, ctx.project.refresh)
    return Done(
        f"Refreshed {name}.",
        f"https://{names.host(name, ctx.project.name, ctx.machine.domain)}",
    )
