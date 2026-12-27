#!/usr/bin/env bash
# Also usable before Codex starts, when the host supports a maintenance script.
set -euo pipefail
state="$HOME/.local/share/dotfiles-cloud"
# SessionStart inherits the project's cwd. Do not load its Git configuration or Python modules.
cd "$state"
exec 9>"$state/refresh.lock"
flock -n 9 || exit 0
exec >"$state/refresh.log" 2>&1
(cd "$state/current" && sha256sum --quiet -c refresh.sha256)
mapfile -d '' -t options <"$state/current/options"
export DOTFILES_REPO=${options[0]} HARNEXUS_CREW_REPO=${options[1]}
export HARNEXUS_CREW_REV=${options[2]} HARNEXUS_CREW_PREFIX=${options[3]}
export HARNEXUS_CREW_TOOLCHAIN=${options[4]} XDG_CONFIG_HOME=${options[5]}
export GIT_TERMINAL_PROMPT=0
latest=$(git ls-remote --exit-code -- "$DOTFILES_REPO" HEAD | awk '$2 == "HEAD" { print $1 }')
if [[ $latest == "$(cat "$state/current/revision")" ]]; then
	complete=true
	[[ -x $HARNEXUS_CREW_PREFIX/codex-personal-merge ]] || complete=false
	for dir in "$state/current"/skills/*; do
		[[ -f $HOME/.agents/skills/${dir##*/}/SKILL.md ]] || complete=false
	done
	if $complete; then exit 0; fi
fi
checkout=$(mktemp -d)
trap 'rm -rf "$checkout"' EXIT
git clone --quiet --depth 1 -- "$DOTFILES_REPO" "$checkout"
DOTFILES_DIR="$checkout" bash "$checkout/scripts/codex-cloud-setup.sh"
