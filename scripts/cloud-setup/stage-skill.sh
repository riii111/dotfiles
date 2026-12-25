# shellcheck shell=bash
# shellcheck disable=SC2154 # Both cloud installers provide dotfiles and stage.
discover_cloud_skills() {
	local dir name
	cloud_skills=()
	for dir in "$dotfiles"/dot_codex/skills/*; do
		[[ -d $dir && ! -L $dir ]] || continue
		name=${dir##*/}
		if grep -Fxq -- "$name" "$own/local-only-skills.list"; then
			continue
		elif [[ $? != 1 ]]; then
			return 1
		fi
		if [[ ! -f $dir/SKILL.md ]]; then
			echo "cloud-setup: $dir needs a portable SKILL.md or a local-only entry" >&2
			return 1
		fi
		cloud_skills+=("$name")
	done
}

stage_skill() {
	local name=$1 file target
	# Match chezmoi's exclusions when installing from a checkout used for tests.
	tar -C "$dotfiles/dot_codex/skills" --exclude=__pycache__ --exclude='*.pyc' -cf - "$name" |
		tar -C "$stage/skills" -xf -
	for file in "$stage/skills/$name"/scripts/executable_*; do
		[[ -f $file ]] || continue
		target="${file%/*}/${file##*/executable_}"
		mv "$file" "$target"
		chmod +x "$target"
	done
}

install_skill_models() {
	if [[ ! -e $config/models.json && ! -L $config/models.json ]]; then
		install -m 0600 "$dotfiles/private_dot_config/private_harnexus/models.json" "$config/models.json"
	fi
}
