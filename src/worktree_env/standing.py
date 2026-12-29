"""How a branch's local copy stands to its remote's."""

from enum import Enum, auto


class Standing(Enum):
    NOWHERE = auto()  # no branch of that name, here or on the remote
    ONLY_LOCAL = auto()
    ONLY_REMOTE = auto()
    LEVEL = auto()
    AHEAD = auto()
    BEHIND = auto()
    DIVERGED = auto()


def compared(ahead: int, behind: int) -> Standing:
    """The standing of a local copy with ahead commits its remote's lacks, and without behind
    commits its remote's has."""
    if ahead and behind:
        return Standing.DIVERGED
    if ahead:
        return Standing.AHEAD
    return Standing.BEHIND if behind else Standing.LEVEL
