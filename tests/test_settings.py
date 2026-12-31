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
    on_create=(),
    on_refresh=(),
    on_remove=(),
)


def test_each_value_fills_in_the_name_its_host_and_its_directory():
    assert values(
        COMMANDS,
        "stack-worktree-3",
        "stack-worktree-3.myapp.dev.example.com",
        "my-app-stack-worktree-3",
    ) == {
        "COMPOSE_PROJECT_NAME": "my-app-stack-worktree-3",
        "APP_URL": "https://stack-worktree-3.myapp.dev.example.com",
        "SESSION_DOMAIN": "stack-worktree-3.myapp.dev.example.com",
        "NAME": "stack-worktree-3",
        "SECURE": "true",
    }


def test_a_value_that_uses_the_host_needs_the_project_to_have_hostnames():
    assert values(COMMANDS, "stack-worktree-3", None, "my-app-stack-worktree-3") == Invalid(
        "env.APP_URL uses {host}, but the project sets no hostname-label."
    )
