#!/usr/bin/env python3
"""Identify the checked-out inputs used to build the Cloud binaries."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
inputs = [
    "dot-tools",
    "scripts/install-agent-hooks.sh",
    "scripts/cloud-setup/crew.sh",
    "scripts/cloud-setup/crew-moon.sh",
    "scripts/cloud-setup/prebuilt-key.py",
    "scripts/cloud-setup/build-prebuilt.sh",
    ".github/workflows/cloud-prebuilt.yml",
]
if sys.argv[1:] == ["--deployment"]:
    inputs.extend(
        [
            "dot_codex/skills",
            "dot_codex/rules/command-constraints.rules",
            ".chezmoitemplates/persona-codex.md",
            ".chezmoitemplates/agents-common.md",
            ".chezmoitemplates/agents-issue.md",
            "private_dot_config/private_harnexus/models.json",
            "scripts/codex-cloud-setup.sh",
            "scripts/cloud-setup/codex-instructions.md",
            "scripts/cloud-setup/codex-check.py",
            "scripts/cloud-setup/codex-refresh.sh",
            "scripts/cloud-setup/codex-settings.py",
            "scripts/cloud-setup/install-prebuilt.sh",
            "scripts/cloud-setup/local-only-skills.list",
            "scripts/cloud-setup/pr-language.sh",
            "scripts/cloud-setup/stage-skill.sh",
        ]
    )
elif sys.argv[1:]:
    sys.exit("usage: prebuilt-key.py [--deployment]")
paths = subprocess.check_output(
    ["git", "-C", str(root), "ls-files", "-z", "--", *inputs]
).split(b"\0")
digest = hashlib.sha256()
for raw in sorted(filter(None, paths)):
    path = root / raw.decode()
    if path.is_symlink():
        kind = b"link"
        data = os.readlink(path).encode()
    else:
        kind = b"executable" if path.stat().st_mode & 0o111 else b"file"
        data = path.read_bytes()
    digest.update(len(raw).to_bytes(8, "big"))
    digest.update(raw)
    digest.update(kind + b"\0")
    digest.update(len(data).to_bytes(8, "big"))
    digest.update(data)
print(digest.hexdigest())
