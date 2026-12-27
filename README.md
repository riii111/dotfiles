# dotfiles

Personal macOS dotfiles for Kitty, zsh, and Neovim, managed by chezmoi and Nix.

## Setup

Install [Nix](https://nixos.org/download/) and chezmoi, then run:

```bash
chezmoi init --source ~/ghq/github.com/riii111/dotfiles
chezmoi apply
~/bin/dotctl sync-nix-profile
sudo nix run --inputs-from ~/ghq/github.com/riii111/dotfiles nix-darwin#darwin-rebuild -- switch --flake ~/ghq/github.com/riii111/dotfiles#personal
exec zsh
```

Use `#work` instead of `#personal` on the work machine.
After applying Codex hooks, restart Codex and trust them with `/hooks`.

For Claude Code Cloud, see [cloud-setup.sh](scripts/cloud-setup.sh).
For Codex Cloud setup, shared skills and network requirements, see [Cloud development environments](scripts/cloud-setup/README.md).
For Finder file associations, run [build-open-apps.sh](scripts/build-open-apps.sh) and [setup-default-apps.sh](scripts/setup-default-apps.sh).

## Update

```bash
~/bin/dotctl sync-nix-profile
exec zsh
```

Nix and Neovim plugin updates arrive as Draft PRs.
Mark one ready for review to run CI, merge it, then apply.

To pull dotfiles, [harnexus](https://github.com/riii111/harnexus), [harnexus-crew](https://github.com/riii111/harnexus-crew), [pr-wake](https://github.com/riii111/pr-wake) and [harnexus-desk](https://github.com/riii111/harnexus-desk) and set them up in one run:

```bash
~/bin/dotctl sync-agent-tools
```

Dotfiles get `chezmoi apply` only, so a Nix update still needs `sync-nix-profile`.
It clones a missing checkout with `ghq`, and changes nothing while a checkout is on a branch other than `main`.
Pulls and independent setups run in parallel; a failed target is reported while the others finish.
Crew setup waits for dotfiles to finish and is skipped if dotfiles fails.
The launch and review templates require Crew with explicit link placeholders such as `{worker_skill}`.
When upgrading separately, update Crew first. After sync, run `harnexus-crew check` before launching or reviewing tasks.
The tools are set up once per commit; `--force` sets them up again, for example after an installed command was removed.
pr-wake needs Rust and an authenticated `gh` CLI; its installer builds and places the executable in `~/.local/bin`.
For initial watch configuration and installation, follow the [pr-wake watch setup](https://github.com/riii111/pr-wake#watch).
An already running watch installed as a LaunchAgent detects the replaced executable before its next poll and restarts.
On macOS, sync waits up to 45 seconds for the watch PID to change; if it cannot confirm a change, check `pr-wake watch logs` for the replacement and subsequent start.
A PID change alone does not confirm which executable is running.
Sync does not start a stopped watch or register repositories and observers.
When an older dotctl first installs this update, run `sync-agent-tools` a second time to include harnexus-desk.

## Confirm a PR

From a checkout containing the PR commits, use `~/bin/pr-confirm show OWNER/REPO 123` to see changes since your last confirmation.
After personally reviewing a specific version, record its full SHA with `~/bin/pr-confirm confirm OWNER/REPO 123 --sha SHA`.
Records are local to this machine under `XDG_STATE_HOME` (default `~/.local/state`).
The command leaves explanation comments in place because pending-only deletion cannot be guaranteed.

## Test

From the repository root on Apple Silicon macOS or x86-64 Linux, run the repository tests and agent-hook integration tests with the same tools as CI.

```bash
nix develop .#test -c ./bin/executable_dotctl test
```
