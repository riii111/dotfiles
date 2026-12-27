#!/usr/bin/env bash
# shellcheck disable=SC2154 # The sourced installers supply these values.
set -euo pipefail

dotfiles=$(cd "$(dirname "$0")/../.." && pwd)
own="$dotfiles/scripts/cloud-setup"
output=$1
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
task_prefix="$stage/bin"
mkdir -p "$task_prefix" "$stage/hooks" "$stage/skills" "$stage/config/harnexus" "$output"
unset HARNEXUS_CREW_REPO HARNEXUS_CREW_REV HARNEXUS_CREW_TOOLCHAIN
# shellcheck source=/dev/null
. "$own/crew.sh"
# shellcheck source=/dev/null
. "$own/stage-skill.sh"
discover_cloud_skills
for name in "${cloud_skills[@]}"; do stage_skill "$name"; done
python3 -I - "$stage" <<'PY'
import json
import sys
from pathlib import Path

stage = Path(sys.argv[1])
skills = stage / "skills"
(stage / "config/harnexus/task.json").write_text(json.dumps({"templates": {
    "worker": str(skills / "task-session-launch/references/worker.md"),
    "reviewer": str(skills / "task-review-cycle/references/reviewer.md"),
}}))
PY
install_crew
bash "$dotfiles/scripts/install-agent-hooks.sh" "$stage/hooks" --prebuilt-personal-merge
XDG_CONFIG_HOME="$stage/config" "$task_prefix/harnexus-crew" check
for name in pre-tool-use permission-request; do
	printf '{}' | "$stage/hooks/agent-hooks" "$name" >/dev/null
done
set +e
merge_result=$(printf 'invalid' | "$stage/hooks/codex-personal-merge" 2>&1)
merge_status=$?
set -e
if [[ $merge_status != 1 || $merge_result != 'refused or result unknown: invalid JSON' ]]; then
	echo 'cloud-prebuilt: merge command did not reject invalid input as expected' >&2
	exit 1
fi
install -m 0755 "$task_prefix/harnexus-crew" "$output/harnexus-crew"
install -m 0755 "$stage/hooks/agent-hooks" "$output/agent-hooks"
install -m 0755 "$stage/hooks/codex-personal-merge" "$output/codex-personal-merge"
(cd "$output" && sha256sum agent-hooks codex-personal-merge harnexus-crew >SHA256SUMS)
