"""`worktree-env refresh`: bring this checkout's stack up to date with its code."""

import argparse
from typing import final

from cli_kit import cli
from cli_kit.outcome import Done, Precondition

from worktree_env import context, slots
from worktree_env.context import Context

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
    slot = ctx.slot_of(ctx.here)
    if slot is None:
        raise Precondition(f"{ctx.here} isn't in a slot, so it has no stack.")
    if not ctx.project.refresh:
        raise Precondition(
            "The project sets no refresh command.",
            "Set refresh in .config/ianf-worktree-env.toml.",
        )
    context.run_in(ctx.here, ctx.project.refresh)
    return Done(
        f"Refreshed {slot}.",
        f"https://{slots.host(slot, ctx.project.name, ctx.machine.domain)}",
    )
