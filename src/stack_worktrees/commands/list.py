"""`stack-worktrees list`: list the main worktree and the stack worktrees in use."""

import argparse
from typing import final

from cli_kit import cli
from cli_kit.outcome import NothingToDo

from stack_worktrees import context, made_for, names
from stack_worktrees.context import Context
from stack_worktrees.worktrees import Worktree

_DESCRIPTION = """\
Lists the project's main worktree and stack worktrees, with each one's URL, directory and what it
has checked out, then its other worktrees, such as the pool's. A stack worktree switched away from
the branch it was made for is marked ⚠️.
"""


@final
class _Arguments(argparse.Namespace):
    """The command takes no arguments."""


def register(subparsers: cli.Subparsers) -> None:
    _ = subparsers.add_command(
        "list",
        "list the main worktree and the stack worktrees in use",
        _DESCRIPTION,
        _Arguments,
        lambda _: list_worktrees(context.load()),
    )


def list_worktrees(ctx: Context) -> NothingToDo:
    used = ctx.used()
    order = [
        names.MAIN,
        *(names.numbered(n) for n in range(1, ctx.project.max_stack_worktrees + 1)),
    ]
    rows = [(name, ctx.url(name) or "", used[name]) for name in order if name in used]
    name_width = max(len(name) for name, _, _ in rows)
    url_width = max(len(url) for _, url, _ in rows)
    for name, url, worktree in rows:
        column = f"{url:<{url_width}}  " if url_width else ""
        print(f"{name:<{name_width}}  {column}{worktree.path}  {_checked_out(worktree)}")
    others = [w for w in ctx.worktrees if ctx.name_of(w.path) is None]
    if others:
        print("\nOther worktrees:")
        for worktree in others:
            print(f"  {worktree.path}  {_checked_out(worktree)}")
    print()
    return NothingToDo(
        f"{len(used) - 1} of {ctx.project.max_stack_worktrees} stack worktrees in use."
    )


def _checked_out(worktree: Worktree) -> str:
    now = worktree.branch or f"detached at {worktree.head[:7]}"
    branch = made_for.read(worktree.path)
    if branch is None or branch == worktree.branch:
        return now
    return f"{now}  ⚠️ made for {branch}"
