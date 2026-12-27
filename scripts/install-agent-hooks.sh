#!/usr/bin/env bash
# Builds agent-hooks and, for Codex Cloud, codex-personal-merge without Nix.
# The MoonBit release, its core library and the async package are pinned by version and SHA-256; keep them in sync with
# nix/moonbit.nix and dot-tools/package.nix.
set -euo pipefail

dest=$1
source_dir=$(cd "$(dirname "$0")/../dot-tools" && pwd)
gh=
if [[ ${2:-} == --personal-merge ]]; then
	gh=$(type -P gh) || {
		echo 'install-agent-hooks: gh is required for codex-personal-merge' >&2
		exit 1
	}
	gh=$(realpath "$gh")
elif [[ ${2:-} == --prebuilt-personal-merge ]]; then
	gh=/usr/bin/gh
fi

if [[ $(uname -sm) != "Linux x86_64" ]]; then
	echo "install-agent-hooks: only Linux x86_64 is supported" >&2
	exit 1
fi

# cloud-setup runs again at each session start, so the binary is rebuilt only after its sources or this script's pins change.
stamp="$dest/.agent-hooks.src-hash"
source_hash=$({
	sha256sum <"$0"
	printf '%s\n' "$gh"
	cd "$source_dir" && find . -type f ! -path './_build/*' ! -path './.mooncakes/*' -print0 | sort -z | xargs -0 sha256sum
} | sha256sum | cut -d' ' -f1)
if [[ -x $dest/agent-hooks && $(cat "$stamp" 2>/dev/null) == "$source_hash" &&
(-z $gh || -x $dest/codex-personal-merge) ]]; then
	exit 0
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
download() {
	curl -fsSL --retry 3 -o "$work/$1" "$2"
	echo "$3  $work/$1" | sha256sum -c --quiet
}
release=https://github.com/moonbit-community/moonbit-overlay/releases/download/v0.10.17%2Bd971670cd%2B3778465
download moonbit.tar.gz "$release/moonbit-linux-x86_64.tar.gz" \
	d0a96eaf91c77cfcdd7b7df75390c5a1a95d0b8a328b1a5ed6fee050cfbf8d50
download core.tar.gz "$release/moonbit-core.tar.gz" \
	2d837ecbef5933c09726d63682a7695123d622e6aee13525fbc98c4b49433714
# moonbitlang/async v0.22.5, pinned to the release commit.
download async.tar.gz https://codeload.github.com/moonbitlang/async/tar.gz/11749dec32e2b4de8cc8a6101e18110019c29893 \
	50dbf06cf3ae54b2b7cd320fdc3f88ff7f0f9c04cdff347a08861455f21b4c17

export MOON_HOME="$work/moon"
export PATH="$MOON_HOME/bin:$PATH"
mkdir -p "$MOON_HOME"
tar xzf "$work/moonbit.tar.gz" -C "$MOON_HOME"
# The archive drops the executable bits that the official installer sets again.
chmod +x "$MOON_HOME"/bin/* "$MOON_HOME/bin/internal/tcc"
tar xzf "$work/core.tar.gz" -C "$MOON_HOME/lib"
moon -C "$MOON_HOME/lib/core" bundle --warn-list -a --target native

# Resolve the pinned source locally without contacting the Mooncakes registry.
mkdir "$work/async"
tar xzf "$work/async.tar.gz" -C "$work/async" --strip-components=1
grep -Fxq 'version = "0.22.5"' "$work/async/moon.mod"
printf '%s\n' 'members = ["src", "async"]' >"$work/moon.work"
cp -R "$source_dir" "$work/src"
rm -rf "$work/src/_build" "$work/src/.mooncakes"
moon -C "$work/src" build --release --target native cmd/agent_hooks
# A hook that starts during a background refresh must never find the binary missing or half written.
install -m 0755 "$work/_build/native/release/build/riii111/dot-tools/cmd/agent_hooks/agent_hooks.exe" "$dest/.agent-hooks.new"
mv -f "$dest/.agent-hooks.new" "$dest/agent-hooks"
if [[ -n $gh ]]; then
	# As in the Nix package, pin the gh executable at build time.
	python3 -I - "$work/src/cmd/codex_personal_merge/main.mbt" "$gh" <<'PYSUB'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
path.write_text(path.read_text().replace('"@gh@"', json.dumps(sys.argv[2])))
PYSUB
	moon -C "$work/src" build --release --target native cmd/codex_personal_merge
	install -m 0755 "$work/_build/native/release/build/riii111/dot-tools/cmd/codex_personal_merge/codex_personal_merge.exe" "$dest/.codex-personal-merge.new"
	mv -f "$dest/.codex-personal-merge.new" "$dest/codex-personal-merge"
fi
echo "$source_hash" >"$stamp"
