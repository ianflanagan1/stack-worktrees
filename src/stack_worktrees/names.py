"""Names: the fixed set a project's main worktree and stack worktrees are served under.

The main worktree is `main`. Stack worktrees are `stack-worktree-1` to
`stack-worktree-<max-stack-worktrees>`, each in a directory beside the main worktree named after
it: `my-app` has `my-app-stack-worktree-1`, `my-app-stack-worktree-2` and so on. The host of each
is `<worktree>.<project>.<domain>`, registered in advance wherever a service needs exact URLs, such
as OAuth redirects.
"""

import re
from pathlib import Path

MAIN = "main"


def numbered(n: int) -> str:
    return f"stack-worktree-{n}"


def name_of(path: Path, main: Path, max_stack_worktrees: int) -> str | None:
    """The name of the main or stack worktree at path, or None if it's neither."""
    if path == main:
        return MAIN
    if path.parent != main.parent:
        return None
    match = re.fullmatch(re.escape(main.name) + r"-stack-worktree-([1-9][0-9]*)", path.name)
    if match is None or int(match[1]) > max_stack_worktrees:
        return None
    return numbered(int(match[1]))


def path_for(name: str, main: Path) -> Path:
    return main if name == MAIN else main.parent / f"{main.name}-{name}"


def lowest_free(used: set[str], max_stack_worktrees: int) -> str | None:
    """The name a new stack worktree takes, or None when all are in use."""
    candidates = (numbered(n) for n in range(1, max_stack_worktrees + 1))
    return next((name for name in candidates if name not in used), None)


def host(name: str, project: str, domain: str) -> str:
    return f"{name}.{project}.{domain}"
