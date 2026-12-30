from pathlib import Path

from stack_worktrees.names import MAIN, host, lowest_free, name_of, path_for

PROJECTS = Path("/home/me/projects")
MAIN_WORKTREE = PROJECTS / "my-app"


def test_the_main_worktree_is_named_main():
    assert name_of(MAIN_WORKTREE, MAIN_WORKTREE, 9) == MAIN


def test_a_numbered_sibling_of_the_main_worktree_is_that_stack_worktree():
    assert name_of(PROJECTS / "my-app-stack-worktree-1", MAIN_WORKTREE, 9) == "stack-worktree-1"
    assert name_of(PROJECTS / "my-app-stack-worktree-9", MAIN_WORKTREE, 9) == "stack-worktree-9"


def test_a_worktree_anywhere_else_or_numbered_outside_the_range_has_no_name():
    for path in (
        PROJECTS / "elsewhere",
        PROJECTS / "my-app-stack-worktree-0",
        PROJECTS / "my-app-stack-worktree-10",
        PROJECTS / "my-app-stack-worktree-01",
        PROJECTS / "my-app-stack-worktree-",
        PROJECTS / "nested" / "my-app-stack-worktree-1",
        PROJECTS / "other-app-stack-worktree-1",
    ):
        assert name_of(path, MAIN_WORKTREE, 9) is None, path


def test_a_stack_worktree_lives_beside_the_main_worktree():
    assert path_for("stack-worktree-3", MAIN_WORKTREE) == PROJECTS / "my-app-stack-worktree-3"
    assert path_for(MAIN, MAIN_WORKTREE) == MAIN_WORKTREE


def test_the_lowest_unused_name_is_taken_next():
    assert lowest_free({MAIN}, 9) == "stack-worktree-1"
    assert (
        lowest_free({MAIN, "stack-worktree-1", "stack-worktree-2", "stack-worktree-4"}, 9)
        == "stack-worktree-3"
    )
    assert lowest_free(set(), 9) == "stack-worktree-1"


def test_there_is_no_free_name_when_every_one_is_in_use():
    assert lowest_free({MAIN, "stack-worktree-1", "stack-worktree-2"}, 2) is None


def test_a_host_is_the_name_under_the_project_under_the_domain():
    assert (
        host("stack-worktree-3", "myapp", "dev.example.com")
        == "stack-worktree-3.myapp.dev.example.com"
    )
    assert host(MAIN, "myapp", "dev.example.com") == "main.myapp.dev.example.com"
