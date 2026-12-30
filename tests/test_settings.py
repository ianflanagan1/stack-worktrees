from pathlib import Path

from stack_worktrees.config import Commands, Invalid
from stack_worktrees.settings import values

COMMANDS = Commands(
    env_file=Path("app/.env"),
    env={
        "COMPOSE_PROJECT_NAME": "{dir}",
        "APP_URL": "https://{host}",
        "SESSION_DOMAIN": "{host}",
        "NAME": "{worktree}",
        "SECURE": "true",
    },
    up=(),
    refresh=(),
    down=(),
)


def test_each_value_fills_in_the_slot_its_host_and_its_directory():
    assert values(COMMANDS, "wt3", "wt3.myapp.dev.example.com", "my-app-wt3") == {
        "COMPOSE_PROJECT_NAME": "my-app-wt3",
        "APP_URL": "https://wt3.myapp.dev.example.com",
        "SESSION_DOMAIN": "wt3.myapp.dev.example.com",
        "NAME": "wt3",
        "SECURE": "true",
    }


def test_a_value_that_uses_the_host_needs_the_project_to_have_hostnames():
    assert values(COMMANDS, "wt3", None, "my-app-wt3") == Invalid(
        "env.APP_URL uses {host}, but the project sets no name."
    )
