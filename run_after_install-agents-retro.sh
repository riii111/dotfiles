#!/bin/sh
set -eu

repo="${HOME}/ghq/github.com/riii111/agents-retro"
install_root="${HOME}/.local"

[ -d "$repo" ] || exit 0
command -v nix >/dev/null 2>&1 || exit 0

# A git hook that runs the apply passes on GIT_DIR, which would point these at its own checkout.
# shellcheck disable=SC2046
unset $(git rev-parse --local-env-vars)
record=$(git -C "$repo" rev-parse --path-format=absolute --git-path dotfiles-installed)
current="$(git -C "$repo" rev-parse HEAD) $(cksum <"$0")"
# The build takes uncommitted edits too, so only a clean checkout can match the record.
edits=$(git -C "$repo" status --porcelain --untracked-files=normal)

if [ -z "$edits" ] && [ -x "${install_root}/bin/agents-retro" ] &&
	[ "$(cat "$record" 2>/dev/null)" = "$current" ]; then
	exit 0
fi

rm -f "$record"
nix develop "$repo" --command moon -C "$repo" build --target native --release
mkdir -p "${install_root}/bin"
install -m 755 "${repo}/_build/native/release/build/cmd/main/main.exe" "${install_root}/bin/agents-retro"
[ -n "$edits" ] || printf '%s\n' "$current" >"$record"
