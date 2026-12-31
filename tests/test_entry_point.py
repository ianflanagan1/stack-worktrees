"""The stack-worktrees command uv installs into .venv/bin, run against a throwaway repository."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from cli_kit.outcome import Done

from stack_worktrees import context
from stack_worktrees.commands import rm

BIN = Path(sys.prefix) / "bin" / "stack-worktrees"

SETTINGS = """\
version = 6
hostname-label = "myapp"
max-stack-worktrees = 2
base-branch = "main"

[commands]
on-create-stack-worktree-command = ["sh", "-c", \
"echo started $STACK_WORKTREE_NAME $STACK_WORKTREE_HOST > up.txt"]
on-refresh-main-or-stack-worktree-command = ["sh", "-c", "echo refreshed > up.txt"]
on-remove-stack-worktree-command = ["sh", "-c", "echo stopped"]

[worktree]
env-file = "app/.env"

[worktree.env]
COMPOSE_PROJECT_NAME = "{dir}"
APP_URL = "https://{host}"
"""

NO_HOSTNAMES = """\
version = 6
hostname-label = ""
max-stack-worktrees = 9
base-branch = "main"

[commands]
on-create-stack-worktree-command = ["sh", "-c", "echo set up > up.txt"]
on-refresh-main-or-stack-worktree-command = []
on-remove-stack-worktree-command = []

[worktree]
env-file = ""
env = {}
"""


@pytest.fixture
def main(tmp_path: Path) -> Path:
    """A main worktree, my-app, with a project config and a gitignored .env holding a secret."""
    repo = tmp_path / "my-app"
    (repo / "app").mkdir(parents=True)
    (repo / ".config").mkdir()
    _ = (repo / ".config" / "stack-worktrees.toml").write_text(SETTINGS)
    _ = (repo / ".gitignore").write_text("app/.env\nup.txt\n")
    _ = (repo / "app" / ".env").write_text("SECRET=abc\nAPP_URL=http://localhost:8080\n")
    _ = git(repo, "init", "--quiet", "--initial-branch", "main")
    _ = git(repo, "add", ".")
    _ = git(repo, "commit", "--quiet", "--message", "Start")
    return repo


@pytest.fixture(autouse=True)
def no_global_git_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Git reads none of this machine's config, such as its init.defaultBranch."""
    empty = tmp_path / "gitconfig"
    empty.touch()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


_GIT_HOOK_VARIABLES = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_PREFIX",
    "GIT_EDITOR",
    "GIT_AUTHOR_NAME",
    "GIT_AUTHOR_EMAIL",
    "GIT_AUTHOR_DATE",
    "GIT_COMMITTER_NAME",
    "GIT_COMMITTER_EMAIL",
    "GIT_COMMITTER_DATE",
)


@pytest.fixture(autouse=True)
def machine_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "config.toml"
    _ = config.write_text('domain = "dev.example.com"\n')
    monkeypatch.setenv("STACK_WORKTREES_CONFIG", str(config))
    # A git hook runs with variables that point git at the repository being committed, and fix
    # the commit's author and date. Inside the hook they would reach the tests' own repositories.
    for name in _GIT_HOOK_VARIABLES:
        monkeypatch.delenv(name, raising=False)


def git(repo: Path, *args: str) -> str:
    env = os.environ | {
        "GIT_AUTHOR_NAME": "T",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "T",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }
    return subprocess.run(
        ["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True
    ).stdout


def launch(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    # A new session has no controlling terminal, as when an agent runs the command.
    return subprocess.run(
        [BIN, *args],
        capture_output=True,
        text=True,
        cwd=cwd,
        env=os.environ | {"NO_COLOR": "1"},
        start_new_session=True,
        check=False,
    )


def test_help_lists_the_commands(main: Path):
    result = launch("--help", cwd=main)
    assert result.returncode == 0
    for command in ("list", "new", "refresh", "rm", "configure"):
        assert f"  {command}" in result.stdout


def without_settings(main: Path) -> None:
    _ = git(main, "rm", "--quiet", ".config/stack-worktrees.toml")
    _ = git(main, "commit", "--quiet", "--message", "Drop the settings")


def set_settings(main: Path, settings: str) -> None:
    _ = (main / ".config" / "stack-worktrees.toml").write_text(settings)
    _ = git(main, "commit", "--quiet", "--all", "--message", "Change the settings")


def test_a_project_without_settings_is_told_to_add_them(main: Path):
    without_settings(main)
    result = launch("list", cwd=main)
    assert result.returncode == 1
    assert "No .config/stack-worktrees.toml" in result.stderr
    assert "Add one, as stack-worktrees's README shows." in result.stderr


def test_a_branch_without_an_up_command_gets_no_worktree(main: Path):
    kept = [
        line
        for line in SETTINGS.splitlines()
        if not line.startswith("on-create-stack-worktree-command =")
    ]
    set_settings(
        main,
        "\n".join(kept).replace("[commands]", "[commands]\non-create-stack-worktree-command = []"),
    )
    result = launch("new", "feature", cwd=main)
    assert result.returncode == 1
    assert "They set no on-create-stack-worktree-command" in result.stderr
    assert not (main.parent / "my-app-stack-worktree-1").exists()


def test_a_project_without_hostnames_needs_only_an_up_command(main: Path, tmp_path: Path):
    (tmp_path / "config.toml").unlink()
    set_settings(main, NO_HOSTNAMES)
    result = launch("new", "feature", cwd=main)
    assert result.returncode == 0, result.stderr
    worktree = main.parent / "my-app-stack-worktree-1"
    assert result.stdout.splitlines()[-3:] == [
        "✅ Created stack-worktree-1.",
        "Created the new branch feature from main.",
        str(worktree.resolve()),
    ]
    assert (worktree / "up.txt").read_text() == "set up\n"
    assert not (worktree / "app" / ".env").exists()
    assert launch("list", cwd=main).stdout.splitlines()[0].split()[:2] == [
        "main",
        str(main.resolve()),
    ]


def test_configure_needs_the_project_to_name_an_env_file(main: Path):
    set_settings(main, NO_HOSTNAMES)
    result = launch("configure", cwd=main)
    assert result.returncode == 1
    assert result.stderr.startswith("⚠️ The project sets no env-file")


def test_a_branch_goes_by_its_own_commands_and_variables(main: Path):
    _ = git(main, "branch", "older")
    settings = main / ".config" / "stack-worktrees.toml"
    _ = settings.write_text(SETTINGS.replace("APP_URL", "SITE_URL").replace("started", "renamed"))
    _ = git(main, "commit", "--quiet", "--all", "--message", "Rename APP_URL")
    assert launch("new", "older", cwd=main).returncode == 0
    worktree = main.parent / "my-app-stack-worktree-1"
    assert (
        worktree / "up.txt"
    ).read_text() == "started stack-worktree-1 stack-worktree-1.myapp.dev.example.com\n"
    (worktree / "app").mkdir()
    _ = (worktree / "app" / ".env").write_text("")
    result = launch("configure", cwd=worktree)
    assert (result.returncode, result.stderr) == (0, "")
    text = (worktree / "app" / ".env").read_text()
    assert "APP_URL=https://stack-worktree-1.myapp.dev.example.com" in text
    assert "SITE_URL" not in text


def test_a_branch_whose_settings_are_in_an_older_format_gets_no_worktree(main: Path):
    settings = main / ".config" / "stack-worktrees.toml"
    _ = git(main, "switch", "--quiet", "--create", "older")
    _ = settings.write_text('version = 1\nname = "myapp"\nenv-file = "app/.env"\n')
    _ = git(main, "commit", "--quiet", "--all", "--message", "Older settings")
    _ = git(main, "switch", "--quiet", "main")
    result = launch("new", "older", cwd=main)
    assert result.returncode == 1
    assert (
        "older's settings can't be used, so stack-worktree-1 wasn't kept. The branch is."
        in result.stderr
    )
    assert "is version 1, which this tool doesn't read" in result.stderr
    assert not (main.parent / "my-app-stack-worktree-1").exists()
    assert last_subject(main, "older") == "Older settings"


def test_a_projects_task_can_copy_from_the_main_worktree(main: Path):
    copying = (
        'on-create-stack-worktree-command = ["sh", "-c",'
        + ' "mkdir app && cp $STACK_MAIN_WORKTREE/app/.env app/.env"]'
    )
    lines = [
        copying if line.startswith("on-create-stack-worktree-command =") else line
        for line in SETTINGS.splitlines()
    ]
    _ = (main / ".config" / "stack-worktrees.toml").write_text("\n".join(lines))
    _ = git(main, "commit", "--quiet", "--all", "--message", "Copy .env")
    result = launch("new", "feature", cwd=main)
    assert result.returncode == 0, result.stderr
    worktree = main.parent / "my-app-stack-worktree-1"
    assert (worktree / "app" / ".env").read_text() == (main / "app" / ".env").read_text()


def test_new_says_when_there_is_no_program_to_run_the_command(main: Path):
    settings = main / ".config" / "stack-worktrees.toml"
    _ = settings.write_text(
        SETTINGS.replace(
            'on-create-stack-worktree-command = ["sh"',
            'on-create-stack-worktree-command = ["no-such-program"',
        )
    )
    _ = git(main, "commit", "--quiet", "--all", "--message", "Mistype up")
    result = launch("new", "feature", cwd=main)
    assert result.returncode == 1
    assert "There's no no-such-program to run" in result.stderr


def test_the_projects_settings_are_read_as_committed_on_the_default_branch(main: Path):
    _ = git(main, "switch", "--quiet", "--create", "spike")
    settings = main / ".config" / "stack-worktrees.toml"
    _ = settings.write_text(SETTINGS.replace("myapp", "spike"))
    _ = git(main, "commit", "--quiet", "--all", "--message", "Rename on a branch")
    result = launch("configure", cwd=main)
    assert result.returncode == 0, result.stderr
    assert "APP_URL=https://main.myapp.dev.example.com" in (main / "app" / ".env").read_text()


def test_edits_to_a_worktrees_own_copy_are_said_to_be_unused(main: Path):
    settings = main / ".config" / "stack-worktrees.toml"
    _ = settings.write_text(SETTINGS.replace("myapp", "edited"))
    result = launch("configure", cwd=main)
    assert result.returncode == 0, result.stderr
    assert result.stderr.startswith(
        f"{settings.resolve()} isn't used for hostname-label, max-stack-worktrees and base-branch:"
        + " .config/stack-worktrees.toml on main is.\n"
    )
    assert "APP_URL=https://main.myapp.dev.example.com" in (main / "app" / ".env").read_text()


def test_configure_sets_the_main_worktrees_env_for_the_name_main(main: Path):
    result = launch("configure", cwd=main)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(
        "✅ Set app/.env for main.\nhttps://main.myapp.dev.example.com\n"
    )
    assert (main / "app" / ".env").read_text() == (
        "SECRET=abc\nAPP_URL=https://main.myapp.dev.example.com\n"
        "\n# Set by stack-worktrees\nCOMPOSE_PROJECT_NAME=my-app\n"
    )
    assert launch("configure", cwd=main).stdout == "➖ app/.env is already set for main.\n"


def test_new_creates_a_worktree_under_the_lowest_free_name_and_runs_the_projects_command(
    main: Path,
):
    result = launch("new", "feature", cwd=main)
    assert result.returncode == 0, result.stderr
    worktree = main.parent / "my-app-stack-worktree-1"
    assert result.stdout.splitlines()[-4:] == [
        "✅ Created stack-worktree-1.",
        "Created the new branch feature from main.",
        "https://stack-worktree-1.myapp.dev.example.com",
        str(worktree.resolve()),
    ]
    assert (
        worktree / "up.txt"
    ).read_text() == "started stack-worktree-1 stack-worktree-1.myapp.dev.example.com\n"
    assert git(worktree, "branch", "--show-current") == "feature\n"


def test_new_stops_when_the_base_the_project_sets_does_not_exist(main: Path):
    set_settings(main, SETTINGS.replace('base-branch = "main"', 'base-branch = "trunk"'))
    result = launch("new", "feature", cwd=main)
    assert result.returncode == 1
    assert "There's no branch trunk to start from." in result.stderr


def test_new_stops_before_changing_anything_when_it_cannot_tell_where_to_start(
    main: Path,
):
    _ = git(main, "branch", "master")
    result = launch("new", "feature", cwd=main)
    assert result.returncode == 1
    assert result.stderr.startswith("⚠️ Can't tell the default branch: there's no remote")
    assert not (main.parent / "my-app-stack-worktree-1").exists()


def test_list_shows_the_main_worktree_and_each_stack_worktree(main: Path):
    _ = launch("new", "feature", cwd=main)
    result = launch("list", cwd=main)
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[0].split()[:3] == [
        "main",
        "https://main.myapp.dev.example.com",
        str(main.resolve()),
    ]
    assert lines[1].split()[:2] == [
        "stack-worktree-1",
        "https://stack-worktree-1.myapp.dev.example.com",
    ]
    assert lines[-1] == "➖ 1 of 2 stack worktrees in use."


def test_list_lines_up_its_columns(main: Path):
    _ = launch("new", "feature", cwd=main)
    main_row, stack_row = launch("list", cwd=main).stdout.splitlines()[:2]
    assert main_row.index("https://") == stack_row.index("https://")
    assert main_row.index(str(main.resolve())) == stack_row.index(str(main.resolve()))


def test_new_stops_when_every_stack_worktree_is_in_use(main: Path):
    _ = launch("new", "one", cwd=main)
    _ = launch("new", "two", cwd=main)
    result = launch("new", "three", cwd=main)
    assert result.returncode == 1
    assert result.stderr.startswith("⚠️ All 2 stack worktrees are in use.\n")


def test_removing_a_stack_worktree_not_in_use_has_nothing_to_do(main: Path):
    result = launch("rm", "stack-worktree-1", cwd=main)
    assert (result.returncode, result.stdout) == (0, "➖ stack-worktree-1 isn't in use.\n")


def test_removing_a_worktree_needs_its_name_typed_at_a_terminal(main: Path):
    _ = launch("new", "feature", cwd=main)
    result = launch("rm", "stack-worktree-1", cwd=main)
    assert result.returncode == 1
    assert result.stderr.startswith("⚠️ No terminal to confirm at.")
    assert (main.parent / "my-app-stack-worktree-1").is_dir()


def test_a_worktree_with_uncommitted_changes_is_not_removed(main: Path):
    _ = launch("new", "feature", cwd=main)
    _ = (main.parent / "my-app-stack-worktree-1" / "draft.txt").write_text("unsaved")
    result = launch("rm", "stack-worktree-1", cwd=main)
    assert result.returncode == 1
    assert result.stderr.startswith("⚠️ stack-worktree-1 has uncommitted changes.\n?? draft.txt")


def test_a_worktree_with_commits_on_no_branch_is_not_removed(main: Path):
    _ = launch("new", "feature", cwd=main)
    worktree = main.parent / "my-app-stack-worktree-1"
    _ = git(worktree, "switch", "--quiet", "--detach")
    _ = git(worktree, "commit", "--quiet", "--allow-empty", "--message", "Work in progress")
    result = launch("rm", "stack-worktree-1", cwd=main)
    assert result.returncode == 1
    assert result.stderr.startswith(
        "⚠️ stack-worktree-1 has commits on no branch, which removing it would lose."
    )


def fake_devbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, script: str) -> Path:
    """Puts a devbox first on PATH that logs its directory and arguments, then runs script.
    Returns the log."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "devbox.log"
    devbox = bin_dir / "devbox"
    _ = devbox.write_text(f'#!/bin/sh\necho "$(pwd -P) $*" >> {log}\n{script}\n')
    devbox.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return log


def in_pool(main: Path, settings: str) -> None:
    (main / settings).parent.mkdir(exist_ok=True)
    _ = (main / settings).write_text('land_verify = "check"\n')
    _ = git(main, "add", settings)
    _ = git(main, "commit", "--quiet", "--message", "Join the worktree pool")


def on_a_branch(main: Path) -> Path:
    """Creates stack-worktree-1 on a branch, feature."""
    _ = launch("new", "feature", cwd=main)
    return main.parent / "my-app-stack-worktree-1"


@pytest.mark.parametrize("settings", [".config/pool-worktrees.toml", "pool-worktrees.toml"])
def test_a_worktree_whose_branch_pool_worktrees_still_work_for_is_not_removed(
    main: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings: str
):
    in_pool(main, settings)
    worktree = on_a_branch(main)
    log = fake_devbox(
        tmp_path,
        monkeypatch,
        "echo 'pool-worktree-01  held by a live session';"
        + " echo 'pool-worktree-03  2 commits not in feature'",
    )
    result = launch("rm", "stack-worktree-1", cwd=main)
    assert result.returncode == 1
    assert result.stderr == (
        "⚠️ Pool worktrees are still working for feature,"
        " which removing stack-worktree-1 could strand.\n"
        "pool-worktree-01  held by a live session\n"
        "pool-worktree-03  2 commits not in feature\n"
        "Land or discard their work first: `task pool:land` from inside the pool worktree, or"
        " `task pool:discard POOL_WORKTREE=pool-worktree-NN` from the main worktree.\n"
    )
    assert log.read_text() == f"{worktree.resolve()} run -- task pool:in-use BRANCH=feature\n"
    assert worktree.is_dir()


def test_a_worktree_is_not_removed_when_it_cannot_tell_which_pool_worktrees_work_for_it(
    main: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    in_pool(main, ".config/pool-worktrees.toml")
    worktree = on_a_branch(main)
    _ = fake_devbox(tmp_path, monkeypatch, "echo 'task: No tasks with name \"in-use\"' >&2; exit 1")
    result = launch("rm", "stack-worktree-1", cwd=main)
    assert result.returncode == 1
    assert result.stderr == (
        "⚠️ Can't tell whether pool worktrees are working for feature,"
        " so stack-worktree-1 wasn't removed.\n"
        "devbox run -- task pool:in-use BRANCH=feature failed:\n"
        'task: No tasks with name "in-use"\n'
    )
    assert worktree.is_dir()


def test_a_worktree_no_pool_worktree_works_for_goes_on_to_confirmation(
    main: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    in_pool(main, ".config/pool-worktrees.toml")
    worktree = on_a_branch(main)
    log = fake_devbox(tmp_path, monkeypatch, "exit 0")
    result = launch("rm", "stack-worktree-1", cwd=main)
    assert result.stderr.startswith("⚠️ No terminal to confirm at.")
    assert log.read_text() == f"{worktree.resolve()} run -- task pool:in-use BRANCH=feature\n"


def test_a_detached_worktree_skips_the_pool_worktree_check(
    main: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    in_pool(main, ".config/pool-worktrees.toml")
    worktree = on_a_branch(main)
    _ = git(worktree, "switch", "--quiet", "--detach")
    log = fake_devbox(tmp_path, monkeypatch, "exit 1")
    result = launch("rm", "stack-worktree-1", cwd=main)
    assert result.stderr.startswith("⚠️ No terminal to confirm at.")
    assert not log.exists()


def test_a_repository_outside_the_pool_skips_the_pool_worktree_check(
    main: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _ = on_a_branch(main)
    log = fake_devbox(tmp_path, monkeypatch, "exit 1")
    result = launch("rm", "stack-worktree-1", cwd=main)
    assert result.stderr.startswith("⚠️ No terminal to confirm at.")
    assert not log.exists()


def test_the_main_worktree_cannot_be_removed(main: Path):
    result = launch("rm", "main", cwd=main)
    assert (result.returncode, result.stderr) == (
        1,
        "⚠️ The main worktree can't be removed.\n",
    )


def test_a_worktree_outside_the_pool_is_not_configured(main: Path):
    elsewhere = main.parent / "elsewhere"
    _ = git(main, "worktree", "add", "--quiet", "--detach", str(elsewhere))
    result = launch("configure", cwd=elsewhere)
    assert (result.returncode, result.stderr) == (
        1,
        f"⚠️ {elsewhere.resolve()} isn't the main worktree or a stack worktree.\n"
        + f"The main worktree is {main.resolve()}. Stack worktrees are its siblings"
        + " my-app-stack-worktree-1 to my-app-stack-worktree-2.\n",
    )


def test_configure_sets_a_stack_worktrees_env_for_its_own_name(main: Path):
    worktree = main.parent / "my-app-stack-worktree-2"
    _ = git(main, "worktree", "add", "--quiet", "--detach", str(worktree))
    (worktree / "app").mkdir()
    _ = (worktree / "app" / ".env").write_text("SECRET=abc\n")
    result = launch("configure", cwd=worktree)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(
        "✅ Set app/.env for stack-worktree-2.\nhttps://stack-worktree-2.myapp.dev.example.com\n"
    )
    assert (worktree / "app" / ".env").read_text() == (
        "SECRET=abc\n"
        "\n# Set by stack-worktrees\nCOMPOSE_PROJECT_NAME=my-app-stack-worktree-2\nAPP_URL=https://stack-worktree-2.myapp.dev.example.com\n"
    )


def test_without_the_machine_config_it_says_how_to_create_it(main: Path, tmp_path: Path):
    (tmp_path / "config.toml").unlink()
    result = launch("list", cwd=main)
    assert result.returncode == 1
    assert "Copy config.example.toml there and set your domain." in result.stderr


def commit(repo: Path, message: str) -> None:
    _ = git(repo, "commit", "--quiet", "--allow-empty", "--message", message)


def last_subject(repo: Path, revision: str = "HEAD") -> str:
    return git(repo, "log", "-1", "--format=%s", revision).strip()


@pytest.fixture
def colleague(main: Path) -> Path:
    """Another clone of a remote that main is published to, so its pushes are news to main."""
    remote = main.parent / "remote.git"
    _ = git(main, "init", "--quiet", "--bare", "--initial-branch", "main", str(remote))
    _ = git(main, "remote", "add", "origin", str(remote))
    _ = git(main, "push", "--quiet", "--set-upstream", "origin", "main")
    _ = git(main, "remote", "set-head", "origin", "main")
    clone = main.parent / "colleague"
    _ = git(main, "clone", "--quiet", str(remote), str(clone))
    return clone


def push(repo: Path, branch: str, message: str) -> None:
    """Commits on branch in repo, made from what it has checked out if need be, and pushes it."""
    if git(repo, "branch", "--show-current").strip() != branch:
        _ = git(repo, "switch", "--quiet", "--create", branch)
    commit(repo, message)
    _ = git(repo, "push", "--quiet", "origin", branch)


def created(result: subprocess.CompletedProcess[str]) -> str:
    """What new says of the branch, under its status line."""
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    return lines[lines.index("✅ Created stack-worktree-1.") + 1]


def test_new_needs_a_branch(main: Path):
    result = launch("new", cwd=main)
    assert result.returncode == 2
    assert not (main.parent / "my-app-stack-worktree-1").exists()


def test_new_refuses_a_name_git_does_not_allow(main: Path):
    result = launch("new", "a..b", cwd=main)
    assert (result.returncode, result.stderr) == (
        1,
        "⚠️ a..b isn't a valid branch name.\n",
    )


def test_new_refuses_a_branch_another_worktree_has(main: Path):
    result = launch("new", "main", cwd=main)
    assert (result.returncode, result.stderr) == (
        1,
        f"⚠️ main is already checked out in {main.resolve()}.\n",
    )


def test_new_checks_out_an_existing_branch(main: Path):
    _ = git(main, "branch", "feature")
    commit(main, "Later on main")
    assert created(launch("new", "feature", cwd=main)) == "Checked out the existing branch feature."
    assert last_subject(main.parent / "my-app-stack-worktree-1") == "Start"


def test_new_starts_from_the_base_the_project_sets(main: Path):
    settings = main / ".config" / "stack-worktrees.toml"
    _ = settings.write_text(SETTINGS.replace('base-branch = "main"', 'base-branch = "develop"'))
    _ = git(main, "commit", "--quiet", "--all", "--message", "Branch from develop")
    _ = git(main, "switch", "--quiet", "--create", "develop")
    commit(main, "On develop")
    _ = git(main, "switch", "--quiet", "main")
    result = launch("new", "feature", cwd=main)
    assert created(result) == "Created the new branch feature from develop."
    assert last_subject(main.parent / "my-app-stack-worktree-1") == "On develop"


def test_a_new_branch_starts_from_the_remotes_base_when_the_local_one_is_behind(
    main: Path, colleague: Path
):
    push(colleague, "main", "From a colleague")
    result = launch("new", "feature", cwd=main)
    assert created(result) == "Created the new branch feature from origin/main."
    worktree = main.parent / "my-app-stack-worktree-1"
    assert last_subject(worktree) == "From a colleague"
    assert last_subject(main, "main") == "Start"
    assert git(worktree, "for-each-ref", "--format=%(upstream)", "refs/heads/feature").strip() == ""


@pytest.mark.usefixtures("colleague")
def test_a_new_branch_includes_the_local_bases_unpushed_commits(main: Path):
    commit(main, "Unpushed")
    result = launch("new", "feature", cwd=main)
    assert created(result) == "Created the new branch feature from main."
    assert last_subject(main.parent / "my-app-stack-worktree-1") == "Unpushed"


def test_new_stops_when_the_base_has_diverged_from_the_remotes(main: Path, colleague: Path):
    push(colleague, "main", "From a colleague")
    commit(main, "Unpushed")
    result = launch("new", "feature", cwd=main)
    assert result.returncode == 1
    assert "⚠️ main and origin/main have diverged" in result.stderr
    assert not (main.parent / "my-app-stack-worktree-1").exists()


def test_a_new_branch_starts_from_the_local_base_with_a_warning_when_it_cannot_fetch(
    main: Path, colleague: Path
):
    push(colleague, "main", "From a colleague")
    _ = git(main, "fetch", "--quiet")
    _ = git(main, "remote", "set-url", "origin", str(main.parent / "gone.git"))
    result = launch("new", "feature", cwd=main)
    assert created(result) == "Created the new branch feature from main."
    assert "⚠️ Couldn't fetch from origin, so what's here may be out of date.\n" in result.stderr
    assert last_subject(main.parent / "my-app-stack-worktree-1") == "Start"


def test_new_checks_out_a_branch_only_the_remote_has_and_tracks_it(main: Path, colleague: Path):
    push(colleague, "feature", "A colleague's feature")
    result = launch("new", "feature", cwd=main)
    assert created(result) == "Checked out the existing branch feature from origin."
    worktree = main.parent / "my-app-stack-worktree-1"
    assert last_subject(worktree) == "A colleague's feature"
    assert git(worktree, "rev-parse", "--abbrev-ref", "@{upstream}").strip() == "origin/feature"


def test_new_fast_forwards_an_existing_branch_that_is_behind(main: Path, colleague: Path):
    push(colleague, "feature", "First")
    _ = git(main, "fetch", "--quiet")
    _ = git(main, "branch", "feature", "origin/feature")
    push(colleague, "feature", "Second")
    result = launch("new", "feature", cwd=main)
    assert created(result) == (
        "Checked out the existing branch feature, fast-forwarded to origin's."
    )
    assert last_subject(main.parent / "my-app-stack-worktree-1") == "Second"


def test_new_leaves_an_existing_branch_that_has_diverged_as_it_is(main: Path, colleague: Path):
    push(colleague, "feature", "Theirs")
    _ = git(main, "switch", "--quiet", "--create", "feature")
    commit(main, "Ours")
    _ = git(main, "switch", "--quiet", "main")
    result = launch("new", "feature", cwd=main)
    assert created(result) == (
        "Checked out the existing branch feature, which has diverged from origin's."
    )
    assert "⚠️ feature and origin/feature have diverged." in result.stderr
    assert last_subject(main.parent / "my-app-stack-worktree-1") == "Ours"


def test_list_marks_a_worktree_switched_away_from_the_branch_it_was_made_for(
    main: Path,
):
    worktree = on_a_branch(main)
    assert "⚠️" not in launch("list", cwd=main).stdout
    _ = git(worktree, "switch", "--quiet", "--create", "other")
    line = launch("list", cwd=main).stdout.splitlines()[1]
    assert line.endswith("  other  ⚠️ made for feature")


def test_refresh_runs_the_projects_command_in_the_worktree_it_is_run_in(main: Path):
    worktree = on_a_branch(main)
    result = launch("refresh", cwd=worktree)
    assert (result.returncode, result.stdout) == (
        0,
        "✅ Refreshed stack-worktree-1.\nhttps://stack-worktree-1.myapp.dev.example.com\n",
    )
    assert (worktree / "up.txt").read_text() == "refreshed\n"


def test_refresh_needs_the_project_to_set_a_command(main: Path):
    settings = main / ".config" / "stack-worktrees.toml"
    kept = [
        line
        for line in SETTINGS.splitlines()
        if not line.startswith("on-refresh-main-or-stack-worktree-command")
    ]
    _ = settings.write_text(
        "\n".join([*kept, ""]).replace(
            "[commands]", "[commands]\non-refresh-main-or-stack-worktree-command = []"
        )
    )
    _ = git(main, "commit", "--quiet", "--all", "--message", "Drop refresh")
    result = launch("refresh", cwd=main)
    assert result.returncode == 1
    assert result.stderr.startswith(
        "⚠️ The project sets no on-refresh-main-or-stack-worktree-command.\n"
    )


def type_stack_worktree_1(_prompt: str) -> str:
    return "stack-worktree-1"


@pytest.fixture
def confirming(main: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Runs a command in this process from main, with stack-worktree-1 typed at its
    confirmation, as the command itself reads only a real terminal."""
    monkeypatch.chdir(main)
    monkeypatch.setattr(context, "CONFIG", tmp_path / "config.toml")
    monkeypatch.setattr(rm, "ask", type_stack_worktree_1)


def removed() -> tuple[str, ...]:
    """What rm says after removing stack-worktree-1, its status line first."""
    done = rm.rm(context.load(), "stack-worktree-1")
    assert isinstance(done, Done)
    return (done.summary, *done.details)


@pytest.mark.usefixtures("confirming")
def test_removing_a_worktree_keeps_its_branch_and_counts_what_the_base_lacks(
    main: Path,
):
    worktree = on_a_branch(main)
    commit(worktree, "One")
    commit(worktree, "Two")
    assert removed() == (
        "Freed stack-worktree-1.",
        "Kept branch feature: 2 commits aren't on main yet.",
    )
    assert not worktree.exists()
    assert last_subject(main, "feature") == "Two"


@pytest.mark.usefixtures("confirming")
def test_removing_a_worktree_says_when_its_branch_is_all_on_the_base(main: Path):
    worktree = on_a_branch(main)
    commit(worktree, "One")
    _ = git(main, "merge", "--quiet", "--ff-only", "feature")
    assert removed() == (
        "Freed stack-worktree-1.",
        "Kept branch feature: all its commits are on main.",
    )
