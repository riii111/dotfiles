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
For Finder file associations, run [build-open-apps.sh](scripts/build-open-apps.sh) and [setup-default-apps.sh](scripts/setup-default-apps.sh).

## Update

```bash
~/bin/dotctl sync-nix-profile
exec zsh
```

Nix and Neovim plugin updates arrive as Draft PRs.
Mark one ready for review to run CI, merge it, then apply.

To pull dotfiles, [harnexus](https://github.com/riii111/harnexus) and [harnexus-crew](https://github.com/riii111/harnexus-crew) and set them up in one run:

```bash
~/bin/dotctl sync-agent-tools
```

Dotfiles get `chezmoi apply` only, so a Nix update still needs `sync-nix-profile`.
It clones a missing checkout with `ghq`, and changes nothing while a checkout is on a branch other than `main`.
harnexus and harnexus-crew are set up once per commit; `--force` sets them up again, for example after an installed command was removed.

## Test

From the repository root on Apple Silicon macOS or x86-64 Linux, run the repository tests and agent-hook integration tests with the same tools as CI.

```bash
nix develop .#test -c ./bin/executable_dotctl test
```
