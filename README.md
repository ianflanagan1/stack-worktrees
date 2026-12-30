# stack-worktrees

`stack-worktrees` gives each branch you work on a *stack worktree*: a git worktree with a fixed name, set up by the project's own task and, where the project wants them, with an HTTPS hostname and Docker Compose stack of its own. It creates and removes them, so you can run several copies of a project side by side, each on an origin shaped like production's.

```
$ stack-worktrees new login-form
Created /home/me/projects/my-app-stack-worktree-1. Created the new branch login-form from main.
...
✅ Created stack-worktree-1.
Created the new branch login-form from main.
https://stack-worktree-1.myapp.dev.example.com
/home/me/projects/my-app-stack-worktree-1

$ stack-worktrees
main              https://main.myapp.dev.example.com              /home/me/projects/my-app                   main
stack-worktree-1  https://stack-worktree-1.myapp.dev.example.com  /home/me/projects/my-app-stack-worktree-1  login-form

➖ 1 of 9 stack worktrees in use.
```

Runs on macOS and Linux. Built on [cli-kit](https://github.com/ianflanagan1/cli-kit), so its help and status lines work like those of my other command line tools. It pairs with [local-https-proxy](https://github.com/ianflanagan1/local-https-proxy), which serves each one's hostname with a real certificate.

## Why a fixed set of names

The main worktree is `main`; stack worktrees take `stack-worktree-1` to `stack-worktree-9`. They're numbered rather than named after the work, because services that redirect back to your app, such as Google's and Discord's OAuth, accept only exact URLs registered in advance. A fixed set can be registered once, and the login in each then works just as production's does.

## Commands

`stack-worktrees help` lists them, and `stack-worktrees help <command>` shows one in full.

| Command | Does |
|---|---|
| `stack-worktrees` or `stack-worktrees list` | Lists the main worktree and the stack worktrees, with each one's URL, directory and what it has checked out, marking a stack worktree switched away from the branch it was made for |
| `stack-worktrees new <branch>` | Creates a stack worktree for a branch, existing or new, in the lowest free name, beside the main worktree as `<main>-stack-worktree-<n>` (see [Which branch, and from where](#which-branch-and-from-where)). Then runs the project's `up` command there, which sets it up (see [Setting a stack worktree up](#setting-a-stack-worktree-up)) |
| `stack-worktrees refresh` | Runs the project's `refresh` command in this main or stack worktree, to bring its running stack up to date with its code after commits land on its branch, keeping its data |
| `stack-worktrees rm <name>` | Runs the project's `down` command in that stack worktree, then removes it, freeing its name. Keeps the branch, and says how many of its commits aren't on the base branch yet. Refuses one with uncommitted changes or commits on no branch, or, in a repository in the worktree pool, one on a branch that pool worktrees are still working for (by `task pool:in-use`), and asks you to type its name |
| `stack-worktrees configure` | Sets the `.env` of this main or stack worktree for its name: `main` in the main worktree, `stack-worktree-<n>` in a sibling named `<main>-stack-worktree-<n>`. Run it once in the main worktree; a new stack worktree's setup task runs it. Needs the project to set `env-file`. Refuses a worktree laid out any other way |

## One branch, one stack worktree

A stack worktree is made for one branch and stays on it until it's removed:

1. `stack-worktrees new <branch>` opens it.
2. Work reaches the branch: your own commits, or those agents land on it from the [worktree pool](https://github.com/ianflanagan1/pool-worktrees).
3. `stack-worktrees refresh` brings the running stack up to date, and you test in the app. Repeat from 2.
4. Merge the branch, or open a pull request for it. stack-worktrees does neither.
5. `stack-worktrees rm <name>` closes it. The branch stays, so `stack-worktrees new <branch>` can open it again, with a new database.

For another branch, open another stack worktree rather than switching this one. The database would keep the first branch's migrations and data, the dependencies and images might not match the code, and pool worktrees still working for the first branch couldn't land. git doesn't stop you switching; `list` then marks the stack worktree with ⚠️, and [worktree-hooks](https://github.com/ianflanagan1/worktree-hooks) stops Claude doing it.

### Which branch, and from where

`new` fetches from the remote first, and says what it did with the name you gave, so a mistyped one shows:

| The branch | `new` |
|---|---|
| exists here | checks it out, fast-forwarded when it's only behind the remote's. One that has diverged is left as it is, with a warning |
| exists only on the remote | checks it out, tracking the remote's |
| is checked out in another worktree | refuses, naming the worktree |
| doesn't exist | creates it from the base branch |

The base branch is the project's `base-branch`, or the repository's default branch (see [git-default-branch](../git-default-branch)). It's never moved:

| The local base branch | A new branch starts from |
|---|---|
| is level with the remote's, or ahead | the local one, unpushed commits included |
| is behind, or missing | the remote's |
| has diverged | nowhere: `new` stops |
| can't be compared, as the fetch failed | the local one, with a warning |

Where `main` is what's in production and features branch from `develop`, set `base-branch = "develop"`. `base-branch` is read from the repository's default branch, so commit it there.

## Setting a stack worktree up

What a new stack worktree needs is the project's choice, made in its own task. `new` runs `task setup:stack-worktree` in it, through devbox where the project has a `devbox.json`, or the `up` command its settings give. A project with that task and no hostnames or containers needs no settings file.

These variables are set for `up`, `refresh` and `down`:

| Variable | Holds |
|---|---|
| `STACK_WORKTREE_NAME` | The worktree's name: `stack-worktree-1`, say, or `main` when `refresh` runs in the main worktree |
| `STACK_WORKTREE_PATH` | Its directory |
| `STACK_WORKTREE_HOST` | Its hostname, empty when the project sets no `name` |
| `STACK_MAIN_WORKTREE` | The main worktree's directory, to copy gitignored files from |

A project whose app reads a `.env` copies the main worktree's, for its secrets, then has `configure` set the values that differ:

```yaml
setup:stack-worktree:
  cmds:
    - cp "$STACK_MAIN_WORKTREE/app/.env" app/.env
    - stack-worktrees configure
    - task: setup:once-per-main-or-stack-worktree
```

## Configuring a project

A project with more to say does so in `.config/stack-worktrees.toml`, committed in its repository, as [repo-settings](../repo-settings) describes. Every setting is optional:

```toml
#:schema https://raw.githubusercontent.com/ianflanagan1/stack-worktrees/main/schema/stack-worktrees.v3.json
version = 3                       # the version of this file's format: see schema/
name = "myapp"                    # the DNS label: <worktree>.myapp.<domain> (default: no hostnames)
max-stack-worktrees = 9           # how many stack worktrees; the main worktree isn't one (default 9)
base-branch = "main"              # the branch new branches start from (default: the repository's default branch)

[commands]                        # each a program and its arguments
up = ["task", "setup:stack-worktree", "up:detach"]   # run in a new stack worktree (default: the setup:stack-worktree task)
refresh = ["task", "up:detach"]   # run by stack-worktrees refresh, to update a running stack to the code beside it
down = ["task", "down:delete"]    # run before removing one, to stop its stack and delete its data

[worktree]
env-file = "app/.env"             # the .env, gitignored, for stack-worktrees configure

[worktree.env]                    # set in env-file; {worktree}, {host} and {dir} are filled in
COMPOSE_PROJECT_NAME = "{dir}"
COMPOSE_FILE = "compose.yaml:compose.local-https-proxy.yaml"
APP_URL = "https://{host}"
```

`{worktree}` is `main` or `stack-worktree-<n>`, `{host}` is `<worktree>.<name>.<domain>`, and `{dir}` is the worktree directory's name. Every other line of the `.env` file is kept as it is.

The settings say what to run and when, and the project's own tasks say what that does, so keep shell logic out of them. A project that runs its tasks another way names that program instead.

Give each one's compose project its own name, as `COMPOSE_PROJECT_NAME = "{dir}"` does, so stacks don't share containers or volumes, and publish no fixed host ports, so they don't collide.

### Which copy is read

| Settings | Read from | Why |
|---|---|---|
| `name`, `max-stack-worktrees`, `base-branch` | the copy committed on the default branch | the main worktree and every stack worktree must go by the same names |
| `[worktree]`, `[commands]` | the main or stack worktree's own copy | they name tasks and variables of the code beside them, so a branch that renames one takes its setting along |

An edit to the first three takes effect once it's committed on the default branch; until then, stack-worktrees says on stderr that your copy isn't used for them. A branch from before a change to the file's format gets no stack worktree: bring it up to date with the base branch first.

## Setup

```sh
cd ~/projects/cli/stack-worktrees
devbox run -- task setup   # turns on the git pre-commit hook, builds .venv, creates config.toml, links stack-worktrees into ~/.local/bin, then direnv allow
```

Then set `domain` in `config.toml`: the domain every project's dev names go under, such as `dev.example.com`. Only projects that set a `name` need it.

## Development

The tools, tasks and their settings come from python-preset-ianf-strict-2, which `pyproject.toml` takes as a dev dependency and `devbox.json` includes, both pinned to its release tag on GitHub.

Before each commit the hook runs `task pre-commit`: it applies ruff's fixes and formatting, then runs ruff, basedpyright, vulture, `uv audit` and the unit tests, and adds the fixers' changes to the commit. Stage everything first (`git add -A`): the hook refuses a commit that leaves changes unstaged or files untracked. `devbox run -- task check` is CI's version: it changes nothing, fails where a fixer would change a file, and runs the integration tests too. `devbox run -- task --list` lists the rest.

To run parallel Claude Code sessions, each in its own worktree, start each with `task pool:start` from the repository root. That needs the pool-worktrees repository cloned at `~/projects/go/pool-worktrees`; the other tasks work without it. A pool worktree copies the main worktree's `config.toml`. `task setup` links the commands only in the main worktree, never in a pool worktree.

## License

MIT
