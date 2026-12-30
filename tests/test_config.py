import re
from pathlib import Path

import jsonschema
import msgspec

from stack_worktrees.config import (
    Commands,
    Invalid,
    Machine,
    Project,
    commands,
    machine,
    project,
)

ROOT = Path(__file__).parent.parent
SCHEMA = ROOT / "schema" / "stack-worktrees.v3.json"
PROJECT = {"name": "myapp"}
WORKTREE = {
    "env-file": "app/.env",
    "env": {"APP_URL": "https://{host}", "COMPOSE_PROJECT_NAME": "{dir}"},
}
COMMANDS = {
    "up": ["task", "setup"],
    "refresh": ["task", "refresh"],
    "down": ["task", "down:delete"],
}


def test_a_project_is_read_from_its_settings():
    assert project(PROJECT) == Project(name="myapp", max_stack_worktrees=9, base_branch=None)


def test_a_worktrees_variables_and_commands_are_read_from_their_tables():
    assert commands(PROJECT | {"worktree": WORKTREE, "commands": COMMANDS}) == Commands(
        env_file=Path("app/.env"),
        env={"APP_URL": "https://{host}", "COMPOSE_PROJECT_NAME": "{dir}"},
        up=("task", "setup"),
        refresh=("task", "refresh"),
        down=("task", "down:delete"),
    )


def test_a_project_may_set_its_max_stack_worktrees_and_base_branch():
    table: dict[str, object] = {
        "name": "myapp",
        "max-stack-worktrees": 3,
        "base-branch": "trunk",
    }
    assert project(table) == Project(name="myapp", max_stack_worktrees=3, base_branch="trunk")


def test_every_setting_may_be_left_out():
    assert project({}) == Project(name=None, max_stack_worktrees=9, base_branch=None)
    assert commands({}) == Commands(env_file=None, env={}, up=(), refresh=(), down=())


def test_a_project_name_must_be_a_dns_label():
    for name in ("My App", "my_app", "-app", "app-", "", "a" * 64):
        read = project(PROJECT | {"name": name})
        assert isinstance(read, Invalid), name


def test_variables_need_a_file_to_be_set_in():
    assert commands({"worktree": {"env": {"A": "b"}}}) == Invalid(
        "env needs env-file, which names the file to set its variables in."
    )


def test_a_worktrees_settings_must_be_a_table():
    assert commands({"worktree": "app"}) == Invalid("worktree must be a table.")
    assert commands({"commands": ["task"]}) == Invalid("commands must be a table.")


def test_max_stack_worktrees_must_be_between_1_and_99():
    for count in (0, 100, "9", True):
        read = project(PROJECT | {"max-stack-worktrees": count})
        assert isinstance(read, Invalid), count


def test_an_env_value_may_only_use_known_placeholders():
    table = {"worktree": WORKTREE | {"env": {"A": "{hots}"}}}
    assert commands(table) == Invalid(
        "env.A uses an unknown placeholder: {hots}.",
        "Use {worktree}, {host} or {dir}.",
    )


def test_commands_must_be_lists_of_strings():
    for up in ("task setup", [1], []):
        read = commands({"commands": COMMANDS | {"up": up}})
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
    assert project(PROJECT | {"up": ["task", "setup"]}) == Invalid(
        "up belongs in the [commands] table."
    )
    assert commands({"worktree": WORKTREE | {"up": ["task", "setup"]}}) == Invalid(
        "up belongs in the [commands] table."
    )
    assert project(PROJECT | {"env-file": ".env"}) == Invalid(
        "env-file belongs in the [worktree] table."
    )
