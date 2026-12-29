#!/usr/bin/env bash
# shellcheck disable=SC2154 # The sourced installers supply these values.
# Install once per Cloud HOME. Older refresh scripts pass a checkout argument.
set -euo pipefail

dotfiles=${DOTFILES_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
own="$dotfiles/scripts/cloud-setup"
# shellcheck source=/dev/null
. "$own/crew.sh"
# shellcheck source=/dev/null
. "$own/stage-skill.sh"
skills="$HOME/.agents/skills"
config="${XDG_CONFIG_HOME:-$HOME/.config}/harnexus"
state="$HOME/.local/share/dotfiles-cloud"
current="$state/current"
prefix=${HARNEXUS_CREW_PREFIX:-$HOME/.local/bin}
if ! command -v codex >/dev/null; then
	echo 'codex-cloud-setup: codex CLI is required for hook trust' >&2
	exit 1
fi
mkdir -p "$state"
exec 8>"$state/setup.lock"
flock 8
stage=$(mktemp -d "$state/version.XXXXXXXX")
created=()
cleanup() {
	if [[ $(readlink "$current") == "$stage" ]]; then return; fi
	for path in "${created[@]}"; do
		if [[ $(readlink "$path") == "$current/${links[$path]}" ]]; then unlink "$path"; fi
	done
	rm -rf "$stage"
}
trap cleanup EXIT
task_prefix="$stage/bin"
mkdir -p "$stage/skills" "$stage/config/harnexus" "$stage/hooks" "$task_prefix"
discover_cloud_skills

# Only replace links pointing to our own generation. Leave personal skills alone.
declare -A links=()
for name in "${cloud_skills[@]}"; do
	links["$skills/$name"]="skills/$name"
done
links["$prefix/agent-hooks"]=hooks/agent-hooks
links["$prefix/codex-personal-merge"]=hooks/codex-personal-merge
links["$HOME/.codex/AGENTS.md"]=AGENTS.md
links["$HOME/.codex/hooks.json"]=hooks.json
links["$HOME/.codex/rules/command-constraints.rules"]=command-constraints.rules
links["$config/task.json"]=config/harnexus/task.json
if [[ ! -e $config/models.json && ! -L $config/models.json ]] ||
	[[ $(readlink "$config/models.json") == "$current/models.json" ]]; then
	links["$config/models.json"]=models.json
fi
# A matching external crew can be reused but must never be replaced.
if [[ -x $prefix/harnexus-crew && ! -L $prefix/harnexus-crew &&
	$(cat "$prefix/.harnexus-crew.commit" 2>/dev/null) == "$crew_rev" ]]; then
	task_prefix=$prefix
else
	links["$prefix/harnexus-crew"]=bin/harnexus-crew
	links["$prefix/.harnexus-crew.commit"]=bin/.harnexus-crew.commit
fi
# Preserve edits made through the installed links instead of silently discarding them.
fingerprint() (
	cd "$1"
	find . -type f ! -name .digest ! -name '*.pyc' ! -path '*/__pycache__/*' -print0 |
		sort -z | xargs -0 sha256sum | sha256sum
)
previous=$(readlink "$current" || :)
if [[ ${CODEX_CLOUD_EXPECTED_PREVIOUS+x} && $previous != "$CODEX_CLOUD_EXPECTED_PREVIOUS" ]]; then
	echo 'codex-cloud-setup: installation changed during refresh; retry next session' >&2
	exit 1
fi
if [[ -e $current || -L $current ]]; then
	if [[ ${previous%/*} != "$state" || ! ${previous##*/} =~ ^version\.[a-zA-Z0-9]{8}$ ||
		$(fingerprint "$current") != "$(cat "$current/.digest")" ]]; then
		echo 'codex-cloud-setup: installation edited' >&2
		exit 1
	fi
elif [[ -e $state/hooks/agent-hooks ]]; then
	echo 'codex-cloud-setup: legacy installation, use a fresh environment' >&2
	exit 1
fi
for path in "${!links[@]}"; do
	if [[ -e $path || -L $path ]] && [[ -z $previous || $(readlink "$path") != "$current/${links[$path]}" ]]; then
		echo "codex-cloud-setup: $path already exists" >&2
		exit 1
	fi
done
if [[ -n $previous ]]; then
	cp -a "$current/hooks/." "$stage/hooks/"
	cp -a "$current/bin/." "$stage/bin/"
fi
for name in "${cloud_skills[@]}"; do
	stage_skill "$name"
done
task_json() {
	python3 -I - "$1" <<'PY'
import json
import sys
from pathlib import Path

skills = Path(sys.argv[1])
print(json.dumps({"templates": {
    "worker": str(skills / "task-session-launch/references/worker.md"),
    "reviewer": str(skills / "task-review-cycle/references/reviewer.md"),
}}, indent=2))
PY
}
task_json "$stage/skills" >"$stage/config/harnexus/task.json"
expected_crew=$(
	unset HARNEXUS_CREW_REPO HARNEXUS_CREW_REV
	# shellcheck source=/dev/null
	. "$own/crew.sh"
	printf '%s\n%s' "$crew_repo" "$crew_rev"
)
if [[ $(printf '%s\n%s' "$crew_repo" "$crew_rev") != "$expected_crew" || ${HARNEXUS_CREW_TOOLCHAIN:-moon} != moon ]]; then
	echo 'codex-cloud-setup: prebuilt binaries require the pinned Crew revision and repository' >&2
	exit 1
fi
key=$(python3 -I "$own/prebuilt-key.py")
if [[ -n $previous && $(cat "$current/prebuilt-key" 2>/dev/null) == "$key" &&
-x $stage/hooks/agent-hooks && -x $stage/hooks/codex-personal-merge && -x $stage/bin/harnexus-crew ]]; then
	printf '%s\n' "$key" >"$stage/prebuilt-key"
	echo 'codex-cloud-setup: reused prebuilt binaries'
else
	bash "$own/install-prebuilt.sh" "$stage" "$key"
	echo 'codex-cloud-setup: downloaded prebuilt binaries'
fi
printf '%s\n' "$crew_rev" >"$stage/bin/.harnexus-crew.commit"
[[ -x /usr/bin/gh ]] || {
	echo 'codex-cloud-setup: /usr/bin/gh is required' >&2
	exit 1
}
XDG_CONFIG_HOME="$stage/config" "$task_prefix/harnexus-crew" check >/dev/null
for name in pre-tool-use permission-request; do
	printf '{}' | "$stage/hooks/agent-hooks" "$name" >/dev/null
done
task_json "$skills" >"$stage/config/harnexus/task.json"
install -m 0600 "$dotfiles/private_dot_config/private_harnexus/models.json" "$stage/models.json"
install -m 0644 "$dotfiles/dot_codex/rules/command-constraints.rules" "$stage/command-constraints.rules"
python3 -I - "$prefix/codex-personal-merge" >>"$stage/command-constraints.rules" <<'PYRULE'
import json
import sys

print(f'prefix_rule(pattern=[{json.dumps(sys.argv[1])}], decision="allow", justification="Explicitly scoped personal pull request merge")')
PYRULE
cat "$dotfiles/.chezmoitemplates/persona-codex.md" "$dotfiles/.chezmoitemplates/agents-common.md" "$own/codex-instructions.md" "$dotfiles/.chezmoitemplates/agents-issue.md" >"$stage/AGENTS.md"
python3 -I "$own/codex-settings.py" "$stage/hooks.json"
install -m 0755 "$own/codex-refresh.sh" "$stage/refresh.sh"
install -m 0755 "$own/codex-check.py" "$stage/check"
printf '%s\0' "${DOTFILES_REPO:-https://github.com/riii111/dotfiles.git}" "$crew_repo" \
	"${HARNEXUS_CREW_REV:-}" "$prefix" "${HARNEXUS_CREW_TOOLCHAIN:-moon}" \
	"${XDG_CONFIG_HOME:-$HOME/.config}" >"$stage/options"
# shellcheck source=/dev/null
. "$own/pr-language.sh"
revision=$(git -C "$dotfiles" rev-parse HEAD)
if [[ -n $(git -C "$dotfiles" status --porcelain) ]]; then revision+=-dirty; fi
printf '%s\n' "$revision" >"$stage/revision"
python3 -I "$own/prebuilt-key.py" --deployment >"$stage/deployment-key"
(cd "$stage" && sha256sum options revision >refresh.sha256)
fingerprint "$stage" >"$stage/.digest"
for path in "${!links[@]}"; do
	mkdir -p "$(dirname "$path")"
	if [[ ! -L $path ]]; then
		ln -sT "$current/${links[$path]}" "$path"
		created+=("$path")
	fi
done
ln -s "$stage" "$stage/next"
mv -Tf "$stage/next" "$current"
# Codex discovers user hooks only through the published ~/.codex/hooks.json.
if ! python3 -I "$own/codex-settings.py" --trust-only "$state"; then
	if [[ -n $previous ]]; then
		ln -s "$previous" "$stage/rollback"
		mv -Tf "$stage/rollback" "$current"
	else
		unlink "$current"
	fi
	exit 1
fi
if [[ -n $previous ]]; then
	# Migrate the original checkout-scoped links only after the new hooks are verified.
	legacy=
	if [[ -f $previous/project ]]; then legacy=$(cat "$previous/project"); fi
	for dir in "$previous"/skills/*; do
		name=${dir##*/}
		if [[ -n $legacy && ! $legacy/.agents/skills -ef $skills && $(readlink "$legacy/.agents/skills/$name") == "$current/skills/$name" ]]; then
			unlink "$legacy/.agents/skills/$name" ||
				echo "codex-cloud-setup: updated, but could not remove legacy link $legacy/.agents/skills/$name" >&2
		fi
		if [[ ! -d $current/skills/$name && $(readlink "$skills/$name") == "$current/skills/$name" ]]; then
			unlink "$skills/$name"
		fi
	done
	# skills/list resolves symlinks before SessionStart. Keep the last paths readable.
	for old in "$state"/version.????????; do
		if [[ $old != "$previous" && $old != "$stage" && -f $old/.digest ]]; then
			rm -rf "$old"
		fi
	done
fi
printf 'dotfiles: %s\nharnexus-crew: %s\nskills: %s\n' "$revision" "$crew_rev" "$skills"
