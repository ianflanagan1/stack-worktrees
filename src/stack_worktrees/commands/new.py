"""`stack-worktrees new <branch>`: create a worktree for a branch in the lowest free name and start
its stack."""

import argparse
import sys
from pathlib import Path
from typing import assert_never, final

from cli_kit import cli, proc
from cli_kit.outcome import Done, Precondition, changed, starting
from git_default_branch import default_branch

from stack_worktrees import branches, context, envfile, made_for, names, settings
from stack_worktrees.context import Context
from stack_worktrees.standing import Standing

_DESCRIPTION = """\
Creates a worktree for a branch in the lowest free name, beside the main checkout as <main>-wt<n>.

It fetches first. A branch that exists, here or on the remote, is checked out, and fast-forwarded
when it's only behind the remote's. Any other name makes a new branch, from the project's base
branch, or the repository's default branch when it sets none: from the local copy, or the remote's
when the local one is behind it. The base branch itself is never moved.

The worktree's .env file starts as a copy of the main checkout's, so it has the same secrets, with
its own URL and compose project set. Then it runs the project's up command there, to start
the stack.

Keep a worktree on its branch. For another branch, make another worktree.
"""


@final
class _Arguments(argparse.Namespace):
    """new's one argument, the branch, which argparse always gives as it's required."""

    branch: str

    def __init__(self, *, branch: str, **parsed: object) -> None:
        super().__init__(**parsed)
        self.branch = branch


def register(subparsers: cli.Subparsers) -> None:
    parser = subparsers.add_command(
        "new",
        "create a worktree for a branch and start its stack",
        _DESCRIPTION,
        _Arguments,
        lambda args: new(context.load(), args.branch),
    )
    _ = parser.add_argument("branch", help="the branch to work on, existing or new")


def new(ctx: Context, branch: str) -> Done:
    project = ctx.project
    used = ctx.used()
    name = names.lowest_free(set(used) | {names.MAIN}, project.max_worktrees)
    if name is None:
        raise Precondition(
            f"All {project.max_worktrees} stack worktrees are in use.",
            *(f"{s}  {w.path}" for s, w in sorted(used.items()) if s != names.MAIN),
            "Remove one with `stack-worktrees rm <name>`.",
        )
    path = names.path_for(name, ctx.main)
    if path.exists():
        raise Precondition(f"{path} already exists, but isn't a worktree.", "Move it away first.")
    main_env = ctx.main / project.env_file
    if not main_env.is_file():
        raise Precondition(f"No {project.env_file} in the main checkout to copy.")
    if not proc.succeeds("git", "check-ref-format", branches.local_ref(branch)):
        raise Precondition(f"{branch} isn't a valid branch name.")
    for worktree in ctx.worktrees:
        if worktree.branch == branch:
            raise Precondition(f"{branch} is already checked out in {worktree.path}.")

    how = _add_worktree(ctx, path, branch)
    changed(f"Created {path}. {how}")
    made_for.record(path, branch)

    values = settings.values(project, name, ctx.machine.domain, path.name)
    env = path / project.env_file
    env.parent.mkdir(parents=True, exist_ok=True)
    _ = env.write_text(envfile.apply(main_env.read_text(), values))
    changed(f"Wrote {project.env_file} for {name}.")

    if project.up:
        context.run_in(path, project.up)
        changed(f"Ran {' '.join(project.up)}.")

    return Done(
        f"Created {name}.",
        how,
        f"https://{names.host(name, project.name, ctx.machine.domain)}",
        str(path),
    )


def _add_worktree(ctx: Context, path: Path, branch: str) -> str:
    """Creates the worktree on branch, and says whether the branch is new, and where it starts."""
    remote = branches.remote_of(ctx.main)
    fetched = remote is not None and _fetch(ctx.main, remote)
    standing = branches.standing(ctx.main, branch, remote, fetched=fetched)
    match standing:
        case Standing.ONLY_LOCAL | Standing.LEVEL | Standing.AHEAD:
            _git_worktree_add(ctx.main, str(path), branch)
            return f"Checked out the existing branch {branch}."
        case Standing.BEHIND:
            _git_worktree_add(ctx.main, str(path), branch)
            upstream = branches.remote_ref(str(remote), branch)
            _ = proc.output("git", "-C", str(path), "merge", "--quiet", "--ff-only", upstream)
            return f"Checked out the existing branch {branch}, fast-forwarded to {remote}'s."
        case Standing.DIVERGED:
            _git_worktree_add(ctx.main, str(path), branch)
            _warn(f"{branch} and {remote}/{branch} have diverged. Rebase or merge before you push.")
            return f"Checked out the existing branch {branch}, which has diverged from {remote}'s."
        case Standing.ONLY_REMOTE:
            upstream = f"{remote}/{branch}"
            _git_worktree_add(ctx.main, "--track", "-b", branch, str(path), upstream)
            return f"Checked out the existing branch {branch} from {remote}."
        case Standing.NOWHERE:
            start, name = _start(ctx, remote, fetched=fetched)
            _git_worktree_add(ctx.main, "--no-track", "-b", branch, str(path), start)
            return f"Created the new branch {branch} from {name}."
        case _:
            assert_never(standing)


def _start(ctx: Context, remote: str | None, *, fetched: bool) -> tuple[str, str]:
    """The ref a new branch starts from, and its name for a person."""
    base = ctx.project.base_branch or default_branch(ctx.main, ask_remote=True)
    if base is None:
        raise Precondition(
            "Can't tell which branch to start the worktree from.",
            "Set base-branch in .config/ianf-stack-worktrees.toml, or the repository's default"
            + " branch with: git config default-branch.name <branch>",
        )
    standing = branches.standing(ctx.main, base, remote, fetched=fetched)
    match standing:
        case Standing.ONLY_LOCAL | Standing.LEVEL | Standing.AHEAD:
            return branches.local_ref(base), base
        case Standing.BEHIND | Standing.ONLY_REMOTE:
            return branches.remote_ref(str(remote), base), f"{remote}/{base}"
        case Standing.DIVERGED:
            raise Precondition(
                f"{base} and {remote}/{base} have diverged, so there's no telling which to"
                + " start from.",
                f"Bring {base} up to date first, by a rebase or a merge.",
            )
        case Standing.NOWHERE:
            raise Precondition(f"There's no branch {base} to start from.")
        case _:
            assert_never(standing)


def _fetch(repo: Path, remote: str) -> bool:
    starting(f"Fetching from {remote}")
    fetched = branches.fetch(repo, remote)
    if not fetched:
        _warn(f"Couldn't fetch from {remote}, so what's here may be out of date.")
    return fetched


def _warn(message: str) -> None:
    print(f"⚠️ {message}", file=sys.stderr)


def _git_worktree_add(main: Path, *args: str) -> None:
    _ = proc.output("git", "-C", str(main), "worktree", "add", *args)
