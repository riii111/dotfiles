# shellcheck shell=bash
# shellcheck disable=SC2154 # Both cloud installers provide dotfiles and stage.
stage_skill() {
	local name=$1 file target
	cp -R "$dotfiles/dot_codex/skills/$name" "$stage/skills/$name"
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
