from pathlib import Path

from stack_worktrees.config import Project
from stack_worktrees.settings import values

PROJECT = Project(
    name="myapp",
    max_worktrees=9,
    base_branch="main",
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
    assert values(PROJECT, "wt3", "dev.example.com", "my-app-wt3") == {
        "COMPOSE_PROJECT_NAME": "my-app-wt3",
        "APP_URL": "https://wt3.myapp.dev.example.com",
        "SESSION_DOMAIN": "wt3.myapp.dev.example.com",
        "NAME": "wt3",
        "SECURE": "true",
    }
