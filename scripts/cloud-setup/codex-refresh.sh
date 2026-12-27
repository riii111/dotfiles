#!/usr/bin/env bash
# Also usable before Codex starts, when the host supports a maintenance script.
set -euo pipefail
state="$HOME/.local/share/dotfiles-cloud"
# SessionStart inherits the project's cwd. Do not load its Git configuration or Python modules.
cd "$state"
exec 9>"$state/refresh.lock"
flock -n 9 || exit 0
exec >"$state/refresh.log" 2>&1
exec 8>"$state/setup.lock"
flock 8
(cd "$state/current" && sha256sum --quiet -c refresh.sha256)
options_hash=$(sha256sum "$state/current/options")
mapfile -d '' -t options <"$state/current/options"
export DOTFILES_REPO=${options[0]} HARNEXUS_CREW_REPO=${options[1]}
export HARNEXUS_CREW_REV=${options[2]} HARNEXUS_CREW_PREFIX=${options[3]}
export HARNEXUS_CREW_TOOLCHAIN=${options[4]} XDG_CONFIG_HOME=${options[5]}
export GIT_TERMINAL_PROMPT=0
latest=$(git ls-remote --exit-code -- "$DOTFILES_REPO" HEAD | awk '$2 == "HEAD" { print $1 }')
fingerprint() (
	cd "$state/current"
	find . -type f ! -name .digest ! -name '*.pyc' ! -path '*/__pycache__/*' -print0 |
		sort -z | xargs -0 sha256sum | sha256sum
)
check_current() {
	local previous
	previous=$(readlink "$state/current")
	if [[ ${previous%/*} != "$state" || ! ${previous##*/} =~ ^version\.[a-zA-Z0-9]{8}$ ||
		$(fingerprint) != "$(cat "$state/current/.digest")" ]]; then
		echo 'codex-cloud-setup: installation edited' >&2
		return 1
	fi
}
is_complete() {
	complete=true
	[[ -x /usr/bin/gh ]] || complete=false
	[[ -x $HARNEXUS_CREW_PREFIX/codex-personal-merge ]] || complete=false
	[[ -x $HARNEXUS_CREW_PREFIX/harnexus-crew && -x $state/current/hooks/agent-hooks ]] || complete=false
	[[ -f $XDG_CONFIG_HOME/harnexus/task.json ]] || complete=false
	for dir in "$state/current"/skills/*; do
		[[ -f $HOME/.agents/skills/${dir##*/}/SKILL.md ]] || complete=false
	done
	$complete
}
check_current
started_generation=$(readlink "$state/current")
if is_complete; then
	if [[ $latest == "$(cat "$state/current/revision")" ]]; then exit 0; fi
	if [[ -f $state/refresh-seen ]]; then
		mapfile -t seen <"$state/refresh-seen"
		if [[ ${#seen[@]} == 3 && ${seen[0]} == "$(readlink "$state/current")" &&
		${seen[1]} == "$(cat "$state/current/.digest")" && ${seen[2]} == "$latest" ]]; then
			exit 0
		fi
	fi
fi
flock -u 8
checkout=$(mktemp -d)
trap 'rm -rf "$checkout"' EXIT
git clone --quiet --depth 1 -- "$DOTFILES_REPO" "$checkout"
checkout_revision=$(git -C "$checkout" rev-parse HEAD)
deployment_key=$(python3 -I "$checkout/scripts/cloud-setup/prebuilt-key.py" --deployment)
flock 8
check_current
if [[ $(readlink "$state/current") != "$started_generation" ]]; then
	echo 'codex-cloud-setup: installation changed during refresh; retry next session' >&2
	exit 1
fi
if [[ $(sha256sum "$state/current/options") != "$options_hash" ]]; then
	echo 'codex-cloud-setup: options changed during refresh; retry next session' >&2
	exit 1
fi
if is_complete && [[ -f $state/current/deployment-key &&
	$deployment_key == "$(cat "$state/current/deployment-key")" ]]; then
	seen_tmp=$(mktemp "$state/refresh-seen.XXXXXXXX")
	printf '%s\n%s\n%s\n' "$(readlink "$state/current")" "$(cat "$state/current/.digest")" "$checkout_revision" >"$seen_tmp"
	mv -f "$seen_tmp" "$state/refresh-seen"
	exit 0
fi
flock -u 8
DOTFILES_DIR="$checkout" CODEX_CLOUD_EXPECTED_PREVIOUS="$started_generation" \
	bash "$checkout/scripts/codex-cloud-setup.sh"
