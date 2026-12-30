"""`stack-worktrees configure`: set this worktree's .env for its name."""

import argparse
from typing import final

from cli_kit import cli
from cli_kit.outcome import Done, NothingToDo, Precondition

from stack_worktrees import context, envfile, settings
from stack_worktrees.config import Invalid
from stack_worktrees.context import Context

_DESCRIPTION = """\
Sets the variables in this worktree's .env file for its name: its URL, its compose project and
whatever else its .config/stack-worktrees.toml lists. Every other line is kept.
Run it once in the main worktree. For a new worktree, the project's setup:stack-worktree task runs
it, once it has made the file.

The name is the worktree's own: the main worktree is main, and a sibling named
<main>-stack-worktree-<n> is stack-worktree-<n>. It refuses a worktree laid out any other way.
"""


@final
class _Arguments(argparse.Namespace):
    """The command takes no arguments."""


def register(subparsers: cli.Subparsers) -> None:
    _ = subparsers.add_command(
        "configure",
        "set this worktree's .env for its name",
        _DESCRIPTION,
        _Arguments,
        lambda _: configure(context.load()),
    )


def configure(ctx: Context) -> Done | NothingToDo:
    name = ctx.name_of(ctx.here)
    if name is None:
        raise Precondition(
            f"{ctx.here} isn't a stack worktree.",
            "Stack worktrees are the main worktree and its siblings"
            + f" {ctx.main.name}-stack-worktree-1 to"
            + f" {ctx.main.name}-stack-worktree-{ctx.project.max_worktrees}.",
        )
    commands = context.commands_here(ctx.here)
    if commands.env_file is None:
        raise Precondition(
            "The project sets no env-file, so there's nothing to configure.",
            "Set env-file under [worktree] in .config/stack-worktrees.toml.",
        )
    path = ctx.here / commands.env_file
    if not path.is_file():
        raise Precondition(f"No {commands.env_file} in {ctx.here}.", "Create it first.")
    text = path.read_text()
    values = settings.values(commands, name, ctx.host(name), ctx.here.name)
    if isinstance(values, Invalid):
        raise Precondition(values.message, *values.details)
    updated = envfile.apply(text, values)
    if updated == text:
        return NothingToDo(f"{commands.env_file} is already set for {name}.")
    _ = path.write_text(updated)
    url = ctx.url(name)
    return Done(
        f"Set {commands.env_file} for {name}.",
        *(() if url is None else (url,)),
        "Restart its stack for it to take effect.",
    )
