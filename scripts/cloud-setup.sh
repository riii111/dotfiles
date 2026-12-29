#!/usr/bin/env bash
# Installs the Claude Code hooks and task skills of these dotfiles into a Claude Code cloud environment.
# Environment settings, the same on every account:
#
# Network access (Limited), allowed domains:
#   chatgpt.com
#   *.chatgpt.com
#   auth.openai.com
#   api.openai.com
#   cli.moonbitlang.com
#   download.mooncakes.io
#   github.com
#   release-assets.githubusercontent.com
#   d251robtodj7m8.cloudfront.net
# The last is where download.mooncakes.io redirects; if the agent-hooks build cannot resolve a new host, add it.
#
# Setup script (downloaded first, since a failed download piped into bash exits 0):
#   curl -fsSLo /tmp/cloud-setup.sh https://raw.githubusercontent.com/riii111/dotfiles/main/scripts/cloud-setup.sh && PR_LANGUAGE=ja PR_LANGUAGES='riii111=en' HARNEXUS_CREW=1 bash /tmp/cloud-setup.sh
#   npm install -g @openai/codex || true
#   mkdir -p ~/.codex && printf 'forced_login_method = "chatgpt"\n' > ~/.codex/config.toml
#
# PR_LANGUAGE is the default language of pull requests.
# PR_LANGUAGES overrides it with space-separated OWNER=LANG or OWNER/REPO=LANG entries, since cloud sessions have no ghq checkout whose own setting the PR hook could read.
#
# HARNEXUS_CREW=1 installs harnexus-crew from HARNEXUS_CREW_REPO at HARNEXUS_CREW_REV.
#
# Environment variables:
#   CODEX_AUTH_B64=      output of: base64 < ~/.codex/auth.json | tr -d '\n'
#   GIT_AUTHOR_NAME=
#   GIT_AUTHOR_EMAIL=
#   GIT_COMMITTER_NAME=
#   GIT_COMMITTER_EMAIL=
set -euo pipefail

dotfiles_repo=${DOTFILES_REPO:-https://github.com/riii111/dotfiles.git}

script=${BASH_SOURCE[0]:-}
dotfiles=${DOTFILES_DIR:-}
if [[ -z $dotfiles && -n $script && -f $(dirname "$script")/cloud-setup/claude-settings.py ]]; then
	dotfiles=$(cd "$(dirname "$script")/.." && pwd)
fi
state="$HOME/.cache/cloud-setup"
mkdir -p "$state"
stage=$(mktemp -d "$state/stage.XXXXXX")
cloned=
trap 'rm -rf "$stage" ${cloned:+"$cloned"}' EXIT

if { [[ -f $state/options ]] && grep -q '^export HARNEXUS_TASK=' "$state/options"; } || [[ ${HARNEXUS_TASK:-} == 1 ]]; then
	echo "cloud-setup: legacy task options detected; recreate the Cloud environment with HARNEXUS_CREW configured" >&2
	exit 1
fi
task_prefix=${HARNEXUS_CREW_PREFIX:-/usr/local/bin}
if [[ -z $dotfiles ]]; then
	dotfiles=$(mktemp -d)
	cloned=$dotfiles
	git clone --quiet --depth 1 "$dotfiles_repo" "$dotfiles"
fi
own="$dotfiles/scripts/cloud-setup"
# shellcheck source=/dev/null
. "$own/crew.sh"
# shellcheck source=/dev/null
. "$own/stage-skill.sh"

skills="$HOME/.codex/skills"
claude_skills="$HOME/.claude/skills"
config="${XDG_CONFIG_HOME:-$HOME/.config}/harnexus"
discover_cloud_skills
# shellcheck disable=SC2154 # stage-skill.sh populates cloud_skills.
for name in "${cloud_skills[@]}"; do
	# A refresh may introduce a skill name already used by a personal installation.
	if [[ -e $skills/$name || -L $skills/$name || -e $claude_skills/$name || -L $claude_skills/$name ]]; then
		if [[ -L $skills/$name || ! -L $claude_skills/$name || $(readlink "$claude_skills/$name") != "$skills/$name" ]]; then
			echo "cloud-setup: skill $name already exists outside this setup" >&2
			exit 1
		fi
	fi
done

hooks="$HOME/.claude/hooks"
python3 "$own/claude-settings.py" --check-legacy "$HOME/.claude/settings.json" "$hooks"
mkdir -p "$hooks"
# AGENT_HOOKS_INSTALLER replaces the build in tests, which run where the Linux toolchain does not.
if ! bash "${AGENT_HOOKS_INSTALLER:-$dotfiles/scripts/install-agent-hooks.sh}" "$hooks"; then
	echo "cloud-setup: the agent-hooks build failed; a previous agent-hooks stays" >&2
fi
guards=()
missing=()
# pre-tool-use runs every PreToolUse check in one process; the separate names stay for an agent-hooks built before it.
for name in pre-tool-use github-comment-check git-force-check pr-format-check pr-state-check pr-footer-reset reply-reminder comment-review-check; do
	# A hook name that agent-hooks does not know makes it fail, while a known one lets an empty event through.
	if [[ -x $hooks/agent-hooks ]] && printf '{}' | "$hooks/agent-hooks" "$name" >/dev/null 2>&1; then
		guards+=("$name")
	elif [[ $name == pre-tool-use ]]; then
		# Without it, the separate guards are installed instead.
		continue
	elif [[ $name != pr-footer-reset && $name != reply-reminder && $name != comment-review-check ]]; then
		# These only adjust Claude's output or advise it and guard nothing, so the setup still succeeds without them.
		missing+=("$name")
	fi
done
# A later build replaces the binary by a rename, so the command is a symlink, which a copy would not follow.
command_link="$task_prefix/agent-hooks"
if [[ -x $hooks/agent-hooks ]]; then
	if ! { mkdir -p "$task_prefix" && ln -sfn "$hooks/agent-hooks" "$command_link"; }; then
		echo "cloud-setup: agent-hooks was not linked into $task_prefix; run it as $hooks/agent-hooks" >&2
	fi
elif [[ -L $command_link && $(readlink "$command_link") == "$hooks/agent-hooks" ]]; then
	# Only this setup's own link is removed, so a command installed there by other means stays.
	rm -f "$command_link"
fi
install -m 0755 "$own/codex-auth.sh" "$hooks/codex-auth.sh"
install -m 0755 "$own/refresh.sh" "$hooks/cloud-refresh.sh"
# The commits are kept only when given, so a refresh follows the pins of the latest dotfiles.
{
	printf 'export HARNEXUS_CREW=%q\n' "${HARNEXUS_CREW:-}"
	printf 'export DOTFILES_REPO=%q\n' "$dotfiles_repo"
	# shellcheck disable=SC2154 # Set by crew.sh.
	printf 'export HARNEXUS_CREW_REPO=%q\n' "$crew_repo"
	printf 'export HARNEXUS_CREW_REV=%q\n' "${HARNEXUS_CREW_REV:-}"
	printf 'export HARNEXUS_CREW_PREFIX=%q\n' "$task_prefix"
	printf 'export HARNEXUS_CREW_TOOLCHAIN=%q\n' "${HARNEXUS_CREW_TOOLCHAIN:-moon}"
} >"$stage/options"
mv -f "$stage/options" "$state/options"
python3 "$own/claude-settings.py" "$HOME/.claude/settings.json" "$hooks" "${guards[@]}"

# The skills, task.json and task CLI are switched as one set: they are prepared in $stage, and when the
# CLI cannot be built or cannot fill the staged templates, the set in place stays as it was.
mkdir -p "$stage/skills" "$stage/config/harnexus"
for name in "${cloud_skills[@]}"; do
	stage_skill "$name"
done
task_json() {
	cat <<JSON
{
  "templates": {
    "worker": "$1/task-session-launch/references/worker.md",
    "reviewer": "$1/task-review-cycle/references/reviewer.md"
  }
}
JSON
}
task_json "$stage/skills" >"$stage/config/harnexus/task.json"

switch_set=yes
if [[ ${HARNEXUS_CREW:-} == 1 ]]; then
	if ! install_crew; then
		# Keep an existing set until its replacement CLI validates, even when the install prefix changed.
		if [[ -d $skills/task-worker ]]; then
			switch_set=no
			echo "cloud-setup: the harnexus-crew set was not installed; the previous skills, task.json and task CLI stay" >&2
		else
			echo "cloud-setup: the harnexus-crew set was not installed; the hooks and skills were" >&2
		fi
	fi
fi

# Each skill is replaced whole so a file removed upstream does not linger, and linked into
# ~/.claude/skills so Claude Code finds it by the same name.
if [[ $switch_set == yes ]]; then
	mkdir -p "$skills" "$claude_skills" "$config"
	rm -rf "${skills:?}/code-review" "${claude_skills:?}/code-review"
	for name in "${cloud_skills[@]}"; do
		rm -rf "${skills:?}/$name" "${claude_skills:?}/$name"
		mv "$stage/skills/$name" "$skills/$name"
		ln -s "$skills/$name" "$claude_skills/$name"
	done
	task_json "$skills" >"$config/task.json"
	install_skill_models
fi

# The cloud harness adds attribution lines unless user instructions say otherwise; settings alone do not stop it.
cat "$dotfiles/.chezmoitemplates/persona-claude.md" "$dotfiles/.chezmoitemplates/agents-common.md" - >"$HOME/.claude/CLAUDE.md" <<'MD'

## Claude Code Cloud

- コミットメッセージとPR本文に、Co-Authored-By・Claude-Session・Generated with などの帰属行を付けない。
MD

if [[ -f $claude_skills/pr-review/references/pr-format-judge.txt ]]; then
	# shellcheck disable=SC2016 # Preserve Markdown backticks in CLAUDE.md.
	printf '%s\n' 'PR の作成・編集前は、`~/.claude/skills/pr-review/references/pr-format-judge.txt` の基準でタイトルと本文を確認する。' >>"$HOME/.claude/CLAUDE.md"
fi

# shellcheck source=/dev/null
. "$own/pr-language.sh"
git config --global commit.gpgsign false
# The rest is installed first, so the session can still start; the exit status reports the missing guards.
if ((${#missing[@]})); then
	echo "cloud-setup: the agent-hooks build failed, so these guards are not installed: ${missing[*]}" >&2
	exit 1
fi
echo "installed the dotfiles hooks into $HOME/.claude and the task skills into $skills"
