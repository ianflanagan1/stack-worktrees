"""`stack-worktrees <command> ...`: each branch of a project in a stack worktree, with
an HTTPS hostname and stack of its own. With no command, `stack-worktrees list`."""

import sys

from cli_kit import cli

from stack_worktrees.commands import configure, new, refresh, rm
from stack_worktrees.commands import list as list_command


def main() -> int:
    """Runs the command named on the command line, or list when none is, and returns its exit
    status."""
    return cli.run(
        "stack-worktrees",
        "Gives each branch you work on a stack worktree: a git worktree with its own HTTPS"
        + " hostname, .env file and stack.",
        [list_command, new, refresh, rm, configure],
        sys.argv[1:] or ["list"],
    )


if __name__ == "__main__":
    sys.exit(main())
