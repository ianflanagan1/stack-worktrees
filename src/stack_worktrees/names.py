"""Names: the fixed set a project's stack worktrees are served under.

The main checkout is `main`. The others are `wt1` to `wt<max-worktrees>`, each in a directory beside
the main checkout named after it: `my-app` has `my-app-wt1`, `my-app-wt2` and so on. A worktree's
host is `<worktree>.<project>.<domain>`, registered in advance wherever a service needs exact URLs,
such as OAuth redirects.
"""

import re
from pathlib import Path

MAIN = "main"


def numbered(n: int) -> str:
    return f"wt{n}"


def name_of(path: Path, main: Path, max_worktrees: int) -> str | None:
    """The name of the stack worktree at path, or None if it isn't one."""
    if path == main:
        return MAIN
    if path.parent != main.parent:
        return None
    match = re.fullmatch(re.escape(main.name) + r"-wt([1-9][0-9]*)", path.name)
    if match is None or int(match[1]) > max_worktrees:
        return None
    return numbered(int(match[1]))


def path_for(name: str, main: Path) -> Path:
    return main if name == MAIN else main.parent / f"{main.name}-{name}"


def lowest_free(used: set[str], max_worktrees: int) -> str | None:
    """The name a new worktree takes, or None when all are in use."""
    candidates = (numbered(n) for n in range(1, max_worktrees + 1))
    return next((name for name in candidates if name not in used), None)


def host(name: str, project: str, domain: str) -> str:
    return f"{name}.{project}.{domain}"
