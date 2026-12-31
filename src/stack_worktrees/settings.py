"""What a worktree's .env file is set to for its name."""

from stack_worktrees.config import Commands, Invalid


def values(
    commands: Commands, name: str, host: str | None, directory: str
) -> dict[str, str] | Invalid:
    """Each variable the project sets, filled in for the worktree called name. Fails when one uses
    {host} and the project has no hostnames."""
    if host is None and (key := next((k for k, v in commands.env.items() if "{host}" in v), None)):
        return Invalid(f"env.{key} uses {{host}}, but the project sets no hostname-label.")
    fields = {"worktree": name, "host": host or "", "dir": directory}
    return {key: value.format_map(fields) for key, value in commands.env.items()}
