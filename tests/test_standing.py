import pytest

from stack_worktrees.standing import Standing, compared


@pytest.mark.parametrize(
    ("ahead", "behind", "standing"),
    [
        (0, 0, Standing.LEVEL),
        (2, 0, Standing.AHEAD),
        (0, 2, Standing.BEHIND),
        (1, 1, Standing.DIVERGED),
    ],
)
def test_a_local_copy_is_judged_by_the_commits_each_side_lacks(
    ahead: int, behind: int, standing: Standing
):
    assert compared(ahead, behind) is standing
