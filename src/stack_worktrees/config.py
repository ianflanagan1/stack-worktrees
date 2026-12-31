"""The configs: a project's and each of its worktrees', both in its .config/stack-worktrees.toml,
and this machine's, in the tool's config.toml. Each is read from a parsed TOML table into a value,
or an Invalid saying what's wrong.

Every setting is required, so a file shows all that applies: "" says there's no name or .env file,
[] no command and {} no variables.

The file's [worktree] and [commands] tables go with the code, whose variables and tasks they name,
so each main or stack worktree goes by its own copy. The rest is the project's, which they all must
agree on."""

import re
import string
from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import assert_never, final

import msgspec

FILE = ".config/stack-worktrees.toml"
PLACEHOLDERS = ("worktree", "host", "dir")
LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
_MOST_STACK_WORKTREES = 99
_WORKTREE = "worktree"
_COMMANDS = "commands"
_PROJECT_KEYS = ("hostname-label", "max-stack-worktrees", "base-branch", _WORKTREE, _COMMANDS)
_WORKTREE_KEYS = ("env-file", "env")
_COMMANDS_KEYS = (
    "on-create-stack-worktree-command",
    "on-refresh-main-or-stack-worktree-command",
    "on-remove-stack-worktree-command",
)
_TABLES = {_WORKTREE: _WORKTREE_KEYS, _COMMANDS: _COMMANDS_KEYS}
_V5_COMMANDS = {
    "on-create-command": "on-create-stack-worktree-command",
    "on-refresh-command": "on-refresh-main-or-stack-worktree-command",
    "on-remove-command": "on-remove-stack-worktree-command",
}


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

    V5 = 5
    V6 = 6


@final
@dataclass(frozen=True)
class Project:
    """What the project's main worktree and stack worktrees all go by."""

    hostname_label: str | None  # the DNS label in <worktree>.<name>.<domain>; None for no hostnames
    max_stack_worktrees: int  # how many stack worktrees it may have
    base_branch: str  # the branch a new stack worktree starts from


@final
@dataclass(frozen=True)
class Commands:
    """What to run in one main or stack worktree, and what to set in its .env file. A command is ()
    when there's none."""

    env_file: Path | None  # relative to the worktree; None when configure has nothing to set
    env: dict[str, str]  # variables to set in env_file, with {worktree}, {host} and {dir}
    on_create: tuple[str, ...]  # run in a new stack worktree, to set it up and start its stack
    on_refresh: tuple[
        str, ...
    ]  # run in a main or stack worktree, to bring its stack up to date with its code
    on_remove: tuple[
        str, ...
    ]  # run before removing a stack worktree, to stop its stack and delete its data


@final
@dataclass(frozen=True)
class Machine:
    domain: str  # dev names go under it, such as dev.example.com


def upgraded(version: Version, table: Mapping[str, object]) -> Mapping[str, object]:
    """The settings of a file in the given version, by the names they have in version 6."""
    match version:
        case Version.V5:
            commands_table = table.get(_COMMANDS)
            if not isinstance(commands_table, dict):
                return table
            own = msgspec.convert(commands_table, type=dict[str, object])
            renamed = {_V5_COMMANDS.get(key, key): value for key, value in own.items()}
            return {**table, _COMMANDS: renamed}
        case Version.V6:
            return table
        case _:
            assert_never(version)


def project(table: Mapping[str, object]) -> Project | Invalid:
    """A project from the settings in version 6 of its file, those of [worktree] and
    [commands] aside."""
    if wrong := _wrong_keys(table, _PROJECT_KEYS):
        return wrong
    label = table["hostname-label"]
    if not isinstance(label, str) or (label and not re.fullmatch(LABEL, label)):
        return Invalid(
            'hostname-label must be a DNS label, or "" for no hostnames.',
            "Lowercase letters, digits and inner hyphens, at most 63 characters.",
        )
    max_stack_worktrees = table["max-stack-worktrees"]
    if (
        type(max_stack_worktrees) is not int
        or not 1 <= max_stack_worktrees <= _MOST_STACK_WORKTREES
    ):
        return Invalid(
            f"max-stack-worktrees must be a whole number from 1 to {_MOST_STACK_WORKTREES}."
        )
    base_branch = table["base-branch"]
    if not isinstance(base_branch, str) or not base_branch:
        return Invalid("base-branch must name a branch.")
    return Project(label or None, max_stack_worktrees, base_branch)


def commands(settings: Mapping[str, object]) -> Commands | Invalid:
    """A worktree's commands from the settings in version 6 of its file, those outside [worktree]
    and [commands] aside."""
    table = _table(settings, _WORKTREE)
    if isinstance(table, Invalid):
        return table
    commands_table = _table(settings, _COMMANDS)
    if isinstance(commands_table, Invalid):
        return commands_table
    env_file = table["env-file"]
    if not isinstance(env_file, str):
        return Invalid('env-file must name the worktree\'s .env file, or be "" for none.')
    try:
        env = msgspec.convert(table["env"], type=dict[str, str])
    except msgspec.ValidationError:
        return Invalid("env must be a table of strings.")
    if env and not env_file:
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

    on_create = _command(
        "on-create-stack-worktree-command", commands_table["on-create-stack-worktree-command"]
    )
    if isinstance(on_create, Invalid):
        return on_create
    on_refresh = _command(
        "on-refresh-main-or-stack-worktree-command",
        commands_table["on-refresh-main-or-stack-worktree-command"],
    )
    if isinstance(on_refresh, Invalid):
        return on_refresh
    on_remove = _command(
        "on-remove-stack-worktree-command", commands_table["on-remove-stack-worktree-command"]
    )
    if isinstance(on_remove, Invalid):
        return on_remove

    return Commands(Path(env_file) if env_file else None, env, on_create, on_refresh, on_remove)


def _table(settings: Mapping[str, object], name: str) -> Mapping[str, object] | Invalid:
    """The table called name, which sets each of its keys."""
    if name not in settings:
        return Invalid(f"There's no [{name}] table.")
    try:
        table = msgspec.convert(settings[name], type=dict[str, object])
    except msgspec.ValidationError:
        return Invalid(f"{name} must be a table.")
    return _wrong_keys(table, _TABLES[name]) or table


def _wrong_keys(table: Mapping[str, object], keys: tuple[str, ...]) -> Invalid | None:
    """What's wrong with the keys table sets: one that isn't a setting, or one left out, as each
    is required. None when it sets them all."""
    unknown = sorted(set(table) - set(keys))
    if not unknown:
        missing = [key for key in keys if key not in table]
        if not missing:
            return None
        return Invalid(f"{', '.join(missing)} must be set: every setting is required.")
    for name, own_keys in _TABLES.items():
        if unknown[0] in own_keys:
            return Invalid(f"{unknown[0]} belongs in the [{name}] table.")
    return Invalid(f"There's no setting {unknown[0]}.", f"Use {', '.join(sorted(keys))}.")


def _command(key: str, setting: object) -> tuple[str, ...] | Invalid:
    """The command a setting gives, a program and its arguments: () when it's [], for none."""
    try:
        return msgspec.convert(setting, type=tuple[str, ...])
    except msgspec.ValidationError:
        return Invalid(f"{key} must be a command as a list of strings, or [] for none.")


def machine(config: Mapping[str, object]) -> Machine | Invalid:
    domain = config.get("domain")
    if not isinstance(domain, str) or not re.fullmatch(rf"{LABEL}(\.{LABEL})+", domain):
        return Invalid(
            "domain in config.toml must be a domain name, such as dev.example.com.",
        )
    return Machine(domain)
