"""Gathering what every command works from: the repository's worktrees, the project's config and
this machine's."""

import os
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import assert_never, final

import msgspec
import repo_settings
from cli_kit import proc
from cli_kit.outcome import Failure, Precondition
from repo_settings import Missing, Settings, Source, Unlocatable

from stack_worktrees import config, names
from stack_worktrees.config import Invalid, Machine, Project, Version
from stack_worktrees.worktrees import Worktree, parse

# The tool's root: .venv's parent, as `uv sync` builds it there. Gitignored, as each machine has
# its own. STACK_WORKTREES_CONFIG names another file.
CONFIG = Path(os.environ.get("STACK_WORKTREES_CONFIG") or Path(sys.prefix).parent / "config.toml")


@final
@dataclass(frozen=True)
class Context:
    main: Path  # the main worktree
    here: Path  # the worktree the command was run in
    project: Project
    machine: Machine
    worktrees: list[Worktree]

    def name_of(self, path: Path) -> str | None:
        return names.name_of(path, self.main, self.project.max_worktrees)

    def used(self) -> dict[str, Worktree]:
        """Each name in use, with its worktree."""
        return {name: w for w in self.worktrees if (name := self.name_of(w.path)) is not None}


def load() -> Context:
    if not proc.succeeds("git", "rev-parse", "--show-toplevel"):
        raise Precondition("Not in a git repository.")
    here = Path(proc.output("git", "rev-parse", "--show-toplevel")).resolve()
    worktrees = parse(proc.output("git", "worktree", "list", "--porcelain"))
    main = worktrees[0].path.resolve()  # git always lists the main worktree first
    worktrees = [Worktree(w.path.resolve(), w.head, w.branch) for w in worktrees]
    return Context(main, here, _project(here), _machine(), worktrees)


def _project(here: Path) -> Project:
    """The project's settings as committed on the default branch, which every new worktree starts
    from, so every worktree goes by the same names. Says so on stderr when this worktree's own copy
    differs, as its edits aren't used until they're committed there."""
    settings = repo_settings.read(Source.LOCAL_DEFAULT_BRANCH, here, config.FILE, Version)
    match settings:
        case Settings():
            pass
        case Missing():
            raise Precondition(
                f"No {settings.where}.", "Add one, as stack-worktrees's README shows."
            )
        case Unlocatable() | repo_settings.Invalid():
            raise Precondition(settings.message, *settings.details)
        case _:
            assert_never(settings)
    if note := repo_settings.notice(settings):
        print(note, file=sys.stderr)
    match settings.version:
        case Version.V1:
            read = config.project(settings.table)
        case _:
            assert_never(settings.version)
    if isinstance(read, Invalid):
        raise Precondition(read.message, *read.details, f"In {settings.where}.")
    return read


def _machine() -> Machine:
    read = config.machine(
        _toml(CONFIG, f"No {CONFIG}.", "Copy config.example.toml there and set your domain.")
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


def run_in(directory: Path, command: tuple[str, ...]) -> None:
    """Runs a project's command in a worktree, with its output shown. Raises Failure when it
    exits non-zero."""
    if subprocess.run(command, cwd=directory, check=False).returncode != 0:
        raise Failure(f"{' '.join(command)} failed in {directory}.")
