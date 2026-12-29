"""`stack-worktrees configure`: set this checkout's .env for its name."""

import argparse
from typing import final

from cli_kit import cli
from cli_kit.outcome import Done, NothingToDo, Precondition

from stack_worktrees import context, envfile, names, settings
from stack_worktrees.context import Context

_DESCRIPTION = """\
Sets the variables in this checkout's .env file for its name: its URL, its compose project and
whatever else the project's .config/ianf-stack-worktrees.toml lists. Every other line is kept.
Run it once in the main checkout; `stack-worktrees new` runs it for each new worktree.

The name is the checkout's own: the main checkout is main, and a sibling named <main>-wt<n> is
wt<n>. It refuses a checkout laid out any other way.
"""


@final
class _Arguments(argparse.Namespace):
    """The command takes no arguments."""


def register(subparsers: cli.Subparsers) -> None:
    _ = subparsers.add_command(
        "configure",
        "set this checkout's .env for its name",
        _DESCRIPTION,
        _Arguments,
        lambda _: configure(context.load()),
    )


def configure(ctx: Context) -> Done | NothingToDo:
    name = ctx.name_of(ctx.here)
    if name is None:
        raise Precondition(
            f"{ctx.here} isn't a stack worktree.",
            f"Stack worktrees are the main checkout and its siblings {ctx.main.name}-wt1 to"
            + f" {ctx.main.name}-wt{ctx.project.max_worktrees}.",
        )
    path = ctx.here / ctx.project.env_file
    if not path.is_file():
        raise Precondition(f"No {ctx.project.env_file} in {ctx.here}.", "Create it first.")
    text = path.read_text()
    values = settings.values(ctx.project, name, ctx.machine.domain, ctx.here.name)
    updated = envfile.apply(text, values)
    if updated == text:
        return NothingToDo(f"{ctx.project.env_file} is already set for {name}.")
    _ = path.write_text(updated)
    return Done(
        f"Set {ctx.project.env_file} for {name}.",
        f"https://{names.host(name, ctx.project.name, ctx.machine.domain)}",
        "Restart its stack for it to take effect.",
    )
