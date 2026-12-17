#!/bin/sh
set -eu

repo="${HOME}/ghq/github.com/riii111/git-prune-gone"
install_root="${HOME}/.local"

[ -d "$repo" ] || exit 0
command -v cargo >/dev/null 2>&1 || exit 0

# A git hook that runs the apply passes on GIT_DIR, which would point these at its own checkout.
# shellcheck disable=SC2046
unset $(git rev-parse --local-env-vars)
record=$(git -C "$repo" rev-parse --path-format=absolute --git-path dotfiles-installed)
current="$(git -C "$repo" rev-parse HEAD) $(cksum <"$0")"
# The install builds uncommitted edits too, so only a clean checkout can match the record.
edits=$(git -C "$repo" status --porcelain --untracked-files=normal)

if [ -n "$edits" ] || [ ! -x "${install_root}/bin/git-prune-gone" ] ||
	[ "$(cat "$record" 2>/dev/null)" != "$current" ]; then
	rm -f "$record"
	if command -v rustup >/dev/null 2>&1 && rustup toolchain list | grep -q '^1\.96\.0-'; then
		rustup run 1.96.0 cargo install --path "$repo" --root "$install_root" --locked --force
	else
		cargo install --path "$repo" --root "$install_root" --locked --force
	fi
	[ -n "$edits" ] || printf '%s\n' "$current" >"$record"
fi

mkdir -p "${HOME}/bin"
ln -sfn "${install_root}/bin/git-prune-gone" "${HOME}/bin/git-prune-gone"

cat >"${install_root}/bin/git-prune-gone-br" <<'EOF'
#!/bin/sh
exec git-prune-gone branch "$@"
EOF
chmod +x "${install_root}/bin/git-prune-gone-br"

cat >"${install_root}/bin/git-prune-gone-wt" <<'EOF'
#!/bin/sh
exec git-prune-gone worktree "$@"
EOF
chmod +x "${install_root}/bin/git-prune-gone-wt"

ln -sfn "${install_root}/bin/git-prune-gone-br" "${HOME}/bin/git-prune-gone-br"
ln -sfn "${install_root}/bin/git-prune-gone-wt" "${HOME}/bin/git-prune-gone-wt"
