"""What a worktree's .env file is set to for its name."""

from stack_worktrees.config import Project
from stack_worktrees.names import host


def values(project: Project, name: str, domain: str, directory: str) -> dict[str, str]:
    fields = {"worktree": name, "host": host(name, project.name, domain), "dir": directory}
    return {key: value.format_map(fields) for key, value in project.env.items()}
