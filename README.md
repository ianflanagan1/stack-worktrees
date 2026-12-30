# stack-worktrees

`stack-worktrees` gives each branch you work on a *stack worktree*: a git worktree with a fixed HTTPS hostname, a `.env` file set for it, and its own Docker Compose stack. It creates and removes them, so you can run several copies of a project side by side, each on an origin shaped like production's.

```
$ stack-worktrees new login-form
Created /home/me/projects/my-app-wt1. Created the new branch login-form from main.
Wrote app/.env for wt1.
...
✅ Created wt1.
Created the new branch login-form from main.
https://wt1.myapp.dev.example.com
/home/me/projects/my-app-wt1

$ stack-worktrees
main  https://main.myapp.dev.example.com  /home/me/projects/my-app      main
wt1   https://wt1.myapp.dev.example.com   /home/me/projects/my-app-wt1  login-form

➖ 1 of 9 stack worktrees in use.
```

Runs on macOS and Linux. Built on [cli-kit](https://github.com/ianflanagan1/cli-kit), so its help and status lines work like those of my other command line tools. It pairs with [local-https-proxy](https://github.com/ianflanagan1/local-https-proxy), which serves each one's hostname with a real certificate.

## Why a fixed set of names

The main checkout is `main`; other stack worktrees take `wt1` to `wt9`. They're numbered rather than named after the work, because services that redirect back to your app, such as Google's and Discord's OAuth, accept only exact URLs registered in advance. A fixed set can be registered once, and every worktree's login then works just as production's does.

## Commands

`stack-worktrees help` lists them, and `stack-worktrees help <command>` shows one in full.

| Command | Does |
|---|---|
| `stack-worktrees` or `stack-worktrees list` | Lists the stack worktrees, with each one's URL, directory and what it has checked out, marking a worktree switched away from the branch it was made for |
| `stack-worktrees new <branch>` | Creates a worktree for a branch, existing or new, in the lowest free name, beside the main checkout as `<main>-wt<n>` (see [Which branch, and from where](#which-branch-and-from-where)). Copies the main checkout's `.env`, so it has the same secrets, sets the worktree's variables in it, and runs the project's `up` command |
| `stack-worktrees refresh` | Runs the project's `refresh` command in this checkout, to bring its running stack up to date with its code after commits land on its branch, keeping its data |
| `stack-worktrees rm <name>` | Runs the project's `down` command in that worktree, then removes it, freeing its name. Keeps the branch, and says how many of its commits aren't on the base branch yet. Refuses one with uncommitted changes or commits on no branch, or, in a repository in the worktree pool, one on a branch that pool worktrees are still working for (by `task pool:in-use`), and asks you to type the pool worktree's name |
| `stack-worktrees configure` | Sets this checkout's `.env` for its name: `main` in the main checkout, `wt<n>` in a sibling named `<main>-wt<n>`. Run it once in the main checkout. Refuses a checkout laid out any other way |

## One branch, one worktree

A worktree is made for one branch and stays on it until it's removed:

1. `stack-worktrees new <branch>` opens it.
2. Work reaches the branch: your own commits, or those agents land on it from the [worktree pool](https://github.com/ianflanagan1/pool-worktrees).
3. `stack-worktrees refresh` brings the running stack up to date, and you test in the app. Repeat from 2.
4. Merge the branch, or open a pull request for it. stack-worktrees does neither.
5. `stack-worktrees rm <name>` closes it. The branch stays, so `stack-worktrees new <branch>` can open it again, with a new database.

For another branch, open another worktree rather than switching this one. The database would keep the first branch's migrations and data, the dependencies and images might not match the code, and pool worktrees still working for the first branch couldn't land. git doesn't stop you switching; `list` then marks the worktree with ⚠️, and [worktree-hooks](https://github.com/ianflanagan1/worktree-hooks) stops Claude doing it.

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

Where `main` is what's in production and features branch from `develop`, set `base-branch = "develop"`. The settings file is read from the repository's default branch, so commit it there.

## Configuring a project

A project declares its stack worktrees in `.config/stack-worktrees.toml`, committed in its repository, as [repo-settings](../repo-settings) describes. stack-worktrees reads the copy committed on the default branch, which every new worktree starts from, so every checkout goes by the same names. An edit takes effect once it's committed there; until then, stack-worktrees says on stderr that your checkout's copy isn't used:

```toml
#:schema https://raw.githubusercontent.com/ianflanagan1/stack-worktrees/main/schema/stack-worktrees.v1.json
version = 1                       # the version of this file's format: see schema/
name = "myapp"                    # the DNS label: <worktree>.myapp.<domain>
max-worktrees = 9                 # stack worktrees besides the main checkout (default 9)
base-branch = "main"              # the branch new branches start from (default: the repository's default branch)
env-file = "app/.env"             # the checkout's .env, gitignored
up = ["task", "setup"]            # run in a new worktree, to start its stack (optional)
refresh = ["task", "setup"]       # run by stack-worktrees refresh, to update a running stack to its checkout's code (optional)
down = ["task", "down:delete"]    # run before removing one, to stop its stack and delete its data (optional)

[env]                             # set in env-file; {worktree}, {host} and {dir} are filled in
COMPOSE_PROJECT_NAME = "{dir}"
COMPOSE_FILE = "compose.yaml:compose.local-https-proxy.yaml"
APP_URL = "https://{host}"
```

`{worktree}` is `main` or `wt<n>`, `{host}` is `<worktree>.<name>.<domain>`, and `{dir}` is the checkout directory's name. Every other line of the `.env` file is kept as it is.

Give each one's compose project its own name, as `COMPOSE_PROJECT_NAME = "{dir}"` does, so stacks don't share containers or volumes, and publish no fixed host ports, so they don't collide.

## Setup

```sh
cd ~/projects/cli/stack-worktrees
devbox run -- task setup   # turns on the git pre-commit hook, builds .venv, creates config.toml, links stack-worktrees into ~/.local/bin, then direnv allow
```

Then set `domain` in `config.toml`: the domain every project's dev names go under, such as `dev.example.com`.

## Development

The tools, tasks and their settings come from python-preset-ianf-strict-2, which `pyproject.toml` takes as a dev dependency and `devbox.json` includes, both pinned to its release tag on GitHub.

Before each commit the hook runs `task pre-commit`: it applies ruff's fixes and formatting, then runs ruff, basedpyright, vulture, `uv audit` and the unit tests, and adds the fixers' changes to the commit. Stage everything first (`git add -A`): the hook refuses a commit that leaves changes unstaged or files untracked. `devbox run -- task check` is CI's version: it changes nothing, fails where a fixer would change a file, and runs the integration tests too. `devbox run -- task --list` lists the rest.

To run parallel Claude Code sessions, each in its own worktree, start each with `task pool:start` from the repository root. That needs the pool-worktrees repository checked out at `~/projects/go/pool-worktrees`; the other tasks work without it. A pool worktree copies the main checkout's `config.toml`. `task setup` links the commands only in the main checkout, never in a pool worktree.

## License

MIT
