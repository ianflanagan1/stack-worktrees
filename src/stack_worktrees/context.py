"""Gathering what every command works from: the repository's worktrees, the project's config and
this machine's."""

import os
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import assert_never, final

import msgspec
import repo_settings
from cli_kit import proc
from cli_kit.outcome import Failure, Precondition
from repo_settings import Missing, Settings, Source, Unlocatable

from stack_worktrees import config, names
from stack_worktrees.config import Commands, Invalid, Machine, Project, Version
from stack_worktrees.worktrees import Worktree, parse

# The tool's root: .venv's parent, as `uv sync` builds it there. Gitignored, as each machine has
# its own. STACK_WORKTREES_CONFIG names another file.
CONFIG = Path(os.environ.get("STACK_WORKTREES_CONFIG") or Path(sys.prefix).parent / "config.toml")


SETUP_TASK = "setup:stack-worktree"


@final
@dataclass(frozen=True)
class Context:
    main: Path  # the main worktree
    here: Path  # the worktree the command was run in
    project: Project
    domain: str | None  # what the project's hostnames go under; None when it has none
    worktrees: list[Worktree]

    def name_of(self, path: Path) -> str | None:
        return names.name_of(path, self.main, self.project.max_stack_worktrees)

    def used(self) -> dict[str, Worktree]:
        """Each name in use, with its worktree."""
        return {name: w for w in self.worktrees if (name := self.name_of(w.path)) is not None}

    def host(self, name: str) -> str | None:
        """The hostname of the main or stack worktree called name, or None when the project has
        none."""
        if self.project.name is None or self.domain is None:
            return None
        return names.host(name, self.project.name, self.domain)

    def url(self, name: str) -> str | None:
        host = self.host(name)
        return None if host is None else f"https://{host}"


def load() -> Context:
    if not proc.succeeds("git", "rev-parse", "--show-toplevel"):
        raise Precondition("Not in a git repository.")
    here = Path(proc.output("git", "rev-parse", "--show-toplevel")).resolve()
    worktrees = parse(proc.output("git", "worktree", "list", "--porcelain"))
    main = worktrees[0].path.resolve()  # git always lists the main worktree first
    worktrees = [Worktree(w.path.resolve(), w.head, w.branch) for w in worktrees]
    project = _project(here)
    domain = None if project.name is None else _machine().domain
    return Context(main, here, project, domain, worktrees)


def _project(here: Path) -> Project:
    """The project's settings as committed on the default branch, which every new stack
    worktree starts from, so they all go by the same names. The defaults when it has no file. Says
    so on stderr when this worktree's own copy sets them otherwise, as it isn't used for them."""
    settings = repo_settings.read(Source.LOCAL_DEFAULT_BRANCH, here, config.FILE, Version)
    match settings:
        case Settings():
            pass
        case Missing():
            return _valid(config.project({}), settings.where)
        case Unlocatable() | repo_settings.Invalid():
            raise Precondition(settings.message, *settings.details)
        case _:
            assert_never(settings)
    project = _valid(config.project(settings.table), settings.where)
    if settings.ignored is not None:
        own = repo_settings.read_file(settings.ignored, Version)
        if isinstance(own, Settings) and config.project(own.table) != project:
            print(
                f"{own.where} isn't used for name, max-stack-worktrees and base-branch:"
                + f" {settings.where} is.",
                file=sys.stderr,
            )
    return project


def commands(worktree: Path) -> Commands | Invalid:
    """What the worktree's own copy of the settings says to run in it, which goes with the tasks and
    variables of the code beside it. Without an up command, new runs the project's
    setup:stack-worktree task."""
    settings = repo_settings.read_directory(worktree, config.FILE, Version)
    match settings:
        case Settings():
            read = config.commands(settings.table)
        case Missing():
            read = config.commands({})
        case repo_settings.Invalid():
            return Invalid(settings.message, *settings.details)
        case _:
            assert_never(settings)
    if isinstance(read, Invalid):
        return Invalid(read.message, *read.details, f"In {settings.where}.")
    if read.up:
        return read
    in_devbox = ("devbox", "run", "--") if (worktree / "devbox.json").is_file() else ()
    return replace(read, up=(*in_devbox, "task", SETUP_TASK))


def commands_here(worktree: Path) -> Commands:
    """commands, or a Precondition when the worktree's settings can't be read."""
    read = commands(worktree)
    if isinstance(read, Invalid):
        raise Precondition(read.message, *read.details)
    return read


def _valid(read: Project | Invalid, where: str) -> Project:
    if isinstance(read, Invalid):
        raise Precondition(read.message, *read.details, f"In {where}.")
    return read


def _machine() -> Machine:
    read = config.machine(
        _toml(
            CONFIG,
            f"No {CONFIG}.",
            "Copy config.example.toml there and set your domain.",
        )
    )
    if isinstance(read, Invalid):
        raise Precondition(read.message, f"In {CONFIG}.")
    return read


def _toml(path: Path, missing: str, *details: str) -> Mapping[str, object]:
    try:
        return msgspec.toml.decode(path.read_text(), type=dict[str, object])
    except FileNotFoundError:
        raise Precondition(missing, *details) from None
    except msgspec.DecodeError as error:
        raise Precondition(f"{path} isn't valid TOML.", str(error)) from None


def run_in(ctx: Context, name: str, directory: Path, command: tuple[str, ...]) -> None:
    """Runs a project's command in the main or stack worktree called name, with its output shown
    and these set:

        STACK_WORKTREE_NAME   its name: main, or stack-worktree-1, say
        STACK_WORKTREE_PATH   its directory
        STACK_WORKTREE_HOST   its hostname, empty when the project has none
        STACK_MAIN_WORKTREE   the main worktree's directory, to copy files from

    Raises Failure when it can't be started or exits non-zero."""
    env = os.environ | {
        "STACK_WORKTREE_NAME": name,
        "STACK_WORKTREE_PATH": str(directory),
        "STACK_WORKTREE_HOST": ctx.host(name) or "",
        "STACK_MAIN_WORKTREE": str(ctx.main),
    }
    try:
        status = subprocess.run(command, cwd=directory, env=env, check=False).returncode
    except FileNotFoundError:
        raise Failure(f"There's no {command[0]} to run {' '.join(command)}.") from None
    if status != 0:
        raise Failure(f"{' '.join(command)} failed in {directory}.")
