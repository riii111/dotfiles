#!/usr/bin/env bash
set -euo pipefail

stage=$1
key=$2
[[ $key =~ ^[a-f0-9]{64}$ ]]
[[ $(uname -sm) == 'Linux x86_64' ]] || {
	echo 'cloud-prebuilt: Linux x86_64 required' >&2
	exit 1
}
base="https://github.com/riii111/dotfiles/releases/download/cloud-$key"
download="$stage/download"
mkdir "$download"
for name in SHA256SUMS agent-hooks codex-personal-merge harnexus-crew; do
	curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
		--retry 3 --max-filesize 100000000 -o "$download/$name" "$base/$name"
done
python3 -I - "$download" <<'PY'
import hashlib
import re
import sys
from pathlib import Path

directory = Path(sys.argv[1])
names = {"agent-hooks", "codex-personal-merge", "harnexus-crew"}
entries = {}
for line in (directory / "SHA256SUMS").read_text().splitlines():
    match = re.fullmatch(r"([0-9a-f]{64})  ([a-z-]+)", line)
    if not match or match[2] not in names or match[2] in entries:
        sys.exit("cloud-prebuilt: invalid checksum manifest")
    entries[match[2]] = match[1]
if entries.keys() != names:
    sys.exit("cloud-prebuilt: incomplete checksum manifest")
for name, expected in entries.items():
    if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected:
        sys.exit(f"cloud-prebuilt: checksum mismatch: {name}")
PY
install -m 0755 "$download/agent-hooks" "$stage/hooks/agent-hooks"
install -m 0755 "$download/codex-personal-merge" "$stage/hooks/codex-personal-merge"
install -m 0755 "$download/harnexus-crew" "$stage/bin/harnexus-crew"
rm -rf "$download"
printf '%s\n' "$key" >"$stage/prebuilt-key"
