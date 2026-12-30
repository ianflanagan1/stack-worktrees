"""The configs: a project's and each of its worktrees', both in its .config/stack-worktrees.toml,
and this machine's, in the tool's config.toml. Each is read from a parsed TOML table into a value,
or an Invalid saying what's wrong.

The file's [worktree] and [commands] tables go with the code, whose variables and tasks they name,
so each main or stack worktree goes by its own copy. The rest is the project's, which they all must
agree on."""

import re
import string
from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import final

import msgspec

FILE = ".config/stack-worktrees.toml"
PLACEHOLDERS = ("worktree", "host", "dir")
LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
_MOST_STACK_WORKTREES = 99
_WORKTREE = "worktree"
_COMMANDS = "commands"
_PROJECT_KEYS = {"name", "max-stack-worktrees", "base-branch", _WORKTREE, _COMMANDS}
_WORKTREE_KEYS = {"env-file", "env"}
_COMMANDS_KEYS = {"up", "refresh", "down"}
_TABLES = {_WORKTREE: _WORKTREE_KEYS, _COMMANDS: _COMMANDS_KEYS}


@final
@dataclass(frozen=True)
class Invalid:
    message: str
    details: tuple[str, ...] = ()

    def __init__(self, message: str, *details: str) -> None:
        object.__setattr__(self, "message", message)
        object.__setattr__(self, "details", details)


class Version(IntEnum):
    """The versions of stack-worktrees.toml's format stack-worktrees reads."""

    V3 = 3


@final
@dataclass(frozen=True)
class Project:
    """What the project's main worktree and stack worktrees all go by."""

    name: str | None  # the DNS label in <worktree>.<name>.<domain>; None for no hostnames
    max_stack_worktrees: int  # how many stack worktrees it may have
    base_branch: (
        str | None
    )  # the branch a new stack worktree starts from; None for the default branch


@final
@dataclass(frozen=True)
class Commands:
    """What to run in one main or stack worktree, and what to set in its .env file. A command is ()
    when it's not set."""

    env_file: Path | None  # relative to the worktree; None when configure has nothing to set
    env: dict[str, str]  # variables to set in env_file, with {worktree}, {host} and {dir}
    up: tuple[str, ...]  # run in a new stack worktree, to set it up and start its stack
    refresh: tuple[
        str, ...
    ]  # run in a main or stack worktree, to bring its stack up to date with its code
    down: tuple[
        str, ...
    ]  # run before removing a stack worktree, to stop its stack and delete its data


@final
@dataclass(frozen=True)
class Machine:
    domain: str  # dev names go under it, such as dev.example.com


def project(table: Mapping[str, object]) -> Project | Invalid:
    """A project from the settings in version 3 of its file, those of [worktree] and
    [commands] aside."""
    if unknown := _unknown_key(table, _PROJECT_KEYS):
        return unknown
    name = table.get("name")
    if name is not None and (not isinstance(name, str) or not re.fullmatch(LABEL, name)):
        return Invalid(
            "name must be a DNS label.",
            "Lowercase letters, digits and inner hyphens, at most 63 characters.",
        )
    max_stack_worktrees = table.get("max-stack-worktrees", 9)
    if (
        type(max_stack_worktrees) is not int
        or not 1 <= max_stack_worktrees <= _MOST_STACK_WORKTREES
    ):
        return Invalid(
            f"max-stack-worktrees must be a whole number from 1 to {_MOST_STACK_WORKTREES}."
        )
    base_branch = table.get("base-branch")
    if base_branch is not None and (not isinstance(base_branch, str) or not base_branch):
        return Invalid("base-branch must name a branch.")
    return Project(name, max_stack_worktrees, base_branch)


def commands(settings: Mapping[str, object]) -> Commands | Invalid:
    """A worktree's commands from the settings in version 3 of its file, those outside [worktree]
    and [commands] aside."""
    table = _table(settings, _WORKTREE)
    if isinstance(table, Invalid):
        return table
    commands_table = _table(settings, _COMMANDS)
    if isinstance(commands_table, Invalid):
        return commands_table
    env_file = table.get("env-file")
    if env_file is not None and (not isinstance(env_file, str) or not env_file):
        return Invalid("env-file must name the worktree's .env file.")
    try:
        env = msgspec.convert(table.get("env", {}), type=dict[str, str])
    except msgspec.ValidationError:
        return Invalid("env must be a table of strings.")
    if env and env_file is None:
        return Invalid("env needs env-file, which names the file to set its variables in.")
    for key, value in env.items():
        unknown = [
            field
            for _, field, _, _ in string.Formatter().parse(value)
            if field is not None and field not in PLACEHOLDERS
        ]
        if unknown:
            return Invalid(
                f"env.{key} uses an unknown placeholder: {{{unknown[0]}}}.",
                "Use {worktree}, {host} or {dir}.",
            )

    up = _command("up", commands_table.get("up"))
    if isinstance(up, Invalid):
        return up
    refresh = _command("refresh", commands_table.get("refresh"))
    if isinstance(refresh, Invalid):
        return refresh
    down = _command("down", commands_table.get("down"))
    if isinstance(down, Invalid):
        return down

    return Commands(None if env_file is None else Path(env_file), env, up, refresh, down)


def _table(settings: Mapping[str, object], name: str) -> Mapping[str, object] | Invalid:
    """The table called name, empty when it's left out."""
    try:
        table = msgspec.convert(settings.get(name, {}), type=dict[str, object])
    except msgspec.ValidationError:
        return Invalid(f"{name} must be a table.")
    return _unknown_key(table, _TABLES[name]) or table


def _unknown_key(table: Mapping[str, object], keys: set[str]) -> Invalid | None:
    unknown = sorted(set(table) - keys)
    if not unknown:
        return None
    for name, own_keys in _TABLES.items():
        if unknown[0] in own_keys:
            return Invalid(f"{unknown[0]} belongs in the [{name}] table.")
    return Invalid(f"There's no setting {unknown[0]}.", f"Use {', '.join(sorted(keys))}.")


def _command(key: str, setting: object) -> tuple[str, ...] | Invalid:
    """The command a setting gives: none when it's left out, otherwise a non-empty list of
    strings."""
    if setting is None:
        return ()
    invalid = Invalid(f"{key} must be a command as a list of strings.")
    try:
        command = msgspec.convert(setting, type=tuple[str, ...])
    except msgspec.ValidationError:
        return invalid
    return command or invalid


def machine(config: Mapping[str, object]) -> Machine | Invalid:
    domain = config.get("domain")
    if not isinstance(domain, str) or not re.fullmatch(rf"{LABEL}(\.{LABEL})+", domain):
        return Invalid(
            "domain in config.toml must be a domain name, such as dev.example.com.",
        )
    return Machine(domain)
