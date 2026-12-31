import re
from pathlib import Path

import jsonschema
import msgspec

from stack_worktrees.config import (
    Commands,
    Invalid,
    Machine,
    Project,
    Version,
    commands,
    machine,
    project,
    upgraded,
)

ROOT = Path(__file__).parent.parent
SCHEMA = ROOT / "schema" / "stack-worktrees.v6.json"
WORKTREE = {
    "env-file": "app/.env",
    "env": {"APP_URL": "https://{host}", "COMPOSE_PROJECT_NAME": "{dir}"},
}
COMMANDS = {
    "on-create-stack-worktree-command": ["task", "setup"],
    "on-refresh-main-or-stack-worktree-command": ["task", "refresh"],
    "on-remove-stack-worktree-command": ["task", "down:delete"],
}
PROJECT: dict[str, object] = {
    "hostname-label": "myapp",
    "max-stack-worktrees": 9,
    "base-branch": "main",
    "worktree": WORKTREE,
    "commands": COMMANDS,
}


def test_a_project_is_read_from_its_settings():
    assert project(PROJECT) == Project(
        hostname_label="myapp", max_stack_worktrees=9, base_branch="main"
    )


def test_a_worktrees_variables_and_commands_are_read_from_their_tables():
    assert commands(PROJECT) == Commands(
        env_file=Path("app/.env"),
        env={"APP_URL": "https://{host}", "COMPOSE_PROJECT_NAME": "{dir}"},
        on_create=("task", "setup"),
        on_refresh=("task", "refresh"),
        on_remove=("task", "down:delete"),
    )


def test_a_project_without_hostnames_variables_or_commands_says_so():
    no_commands: dict[str, list[str]] = {
        "on-create-stack-worktree-command": [],
        "on-refresh-main-or-stack-worktree-command": [],
        "on-remove-stack-worktree-command": [],
    }
    no_env: dict[str, str] = {}
    no_worktree: dict[str, object] = {"env-file": "", "env": no_env}
    table = PROJECT | {"hostname-label": "", "worktree": no_worktree, "commands": no_commands}
    assert project(table) == Project(hostname_label=None, max_stack_worktrees=9, base_branch="main")
    assert commands(table) == Commands(
        env_file=None, env={}, on_create=(), on_refresh=(), on_remove=()
    )


def test_a_setting_left_out_is_named():
    for key in ("hostname-label", "max-stack-worktrees", "base-branch", "worktree", "commands"):
        left_out = {k: v for k, v in PROJECT.items() if k != key}
        assert project(left_out) == Invalid(f"{key} must be set: every setting is required.")
    for table in ("worktree", "commands"):
        left_out = {k: v for k, v in PROJECT.items() if k != table}
        assert commands(left_out) == Invalid(f"There's no [{table}] table.")
    empty: dict[str, object] = {}
    assert commands(PROJECT | {"worktree": empty}) == Invalid(
        "env-file, env must be set: every setting is required."
    )
    only_up: dict[str, list[str]] = {"on-create-stack-worktree-command": []}
    assert commands(PROJECT | {"commands": only_up}) == Invalid(
        "on-refresh-main-or-stack-worktree-command, on-remove-stack-worktree-command must be set:"
        + " every setting is required."
    )


def test_version_5_is_read_by_the_names_its_commands_have_now():
    old_commands = {
        "on-create-command": ["task", "setup"],
        "on-refresh-command": ["task", "refresh"],
        "on-remove-command": ["task", "down:delete"],
    }
    assert upgraded(Version.V5, PROJECT | {"commands": old_commands}) == PROJECT
    assert upgraded(Version.V6, PROJECT) == PROJECT


def test_the_base_branch_must_name_a_branch():
    for branch in ("", 3):
        assert project(PROJECT | {"base-branch": branch}) == Invalid(
            "base-branch must name a branch."
        )


def test_a_project_name_must_be_a_dns_label():
    for name in ("My App", "my_app", "-app", "app-", "a" * 64):
        read = project(PROJECT | {"hostname-label": name})
        assert isinstance(read, Invalid), name


def test_variables_need_a_file_to_be_set_in():
    assert commands(PROJECT | {"worktree": {"env-file": "", "env": {"A": "b"}}}) == Invalid(
        "env needs env-file, which names the file to set its variables in."
    )


def test_a_worktrees_settings_must_be_a_table():
    assert commands(PROJECT | {"worktree": "app"}) == Invalid("worktree must be a table.")
    assert commands(PROJECT | {"commands": ["task"]}) == Invalid("commands must be a table.")


def test_max_stack_worktrees_must_be_between_1_and_99():
    for count in (0, 100, "9", True):
        read = project(PROJECT | {"max-stack-worktrees": count})
        assert isinstance(read, Invalid), count


def test_an_env_value_may_only_use_known_placeholders():
    table = PROJECT | {"worktree": WORKTREE | {"env": {"A": "{hots}"}}}
    assert commands(table) == Invalid(
        "env.A uses an unknown placeholder: {hots}.",
        "Use {worktree}, {host} or {dir}.",
    )


def test_commands_must_be_lists_of_strings():
    for up in ("task setup", [1]):
        read = commands(PROJECT | {"commands": COMMANDS | {"on-create-stack-worktree-command": up}})
        assert isinstance(read, Invalid), up


def test_the_machine_config_names_the_domain_dev_names_go_under():
    assert machine({"domain": "dev.example.com"}) == Machine(domain="dev.example.com")


def test_a_machine_config_without_a_valid_domain_is_invalid():
    for config in (
        {},
        {"domain": ""},
        {"domain": "dev.example.com."},
        {"domain": "a b.com"},
    ):
        assert isinstance(machine(config), Invalid), config


def test_the_readme_s_example_names_the_schema_and_meets_it():
    readme = (ROOT / "README.md").read_text()
    example = re.search(r"```toml\n(#:schema .*?)```", readme, re.DOTALL)
    assert example
    schema = msgspec.json.decode(SCHEMA.read_text(), type=dict[str, object])
    assert example[1].splitlines()[0] == f"#:schema {schema['$id']}"
    jsonschema.validate(msgspec.toml.decode(example[1], type=dict[str, object]), schema)


def test_the_readme_s_example_is_a_project():
    readme = (ROOT / "README.md").read_text()
    example = re.search(r"```toml\n(#:schema .*?)```", readme, re.DOTALL)
    assert example
    settings = msgspec.toml.decode(example[1], type=dict[str, object])
    del settings["version"]
    assert isinstance(project(settings), Project)
    assert isinstance(commands(settings), Commands)


def test_a_setting_that_does_not_exist_is_named():
    read = project(PROJECT | {"base": "develop"})
    assert isinstance(read, Invalid)
    assert read.message == "There's no setting base."


def test_a_worktrees_setting_outside_its_table_is_said_to_belong_there():
    assert project(PROJECT | {"on-create-stack-worktree-command": ["task", "setup"]}) == Invalid(
        "on-create-stack-worktree-command belongs in the [commands] table."
    )
    assert commands(
        PROJECT | {"worktree": WORKTREE | {"on-create-stack-worktree-command": ["task", "setup"]}}
    ) == Invalid("on-create-stack-worktree-command belongs in the [commands] table.")
    assert project(PROJECT | {"env-file": ".env"}) == Invalid(
        "env-file belongs in the [worktree] table."
    )
