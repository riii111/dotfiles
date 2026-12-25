import base64
import re
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MoonBitAsyncTest(unittest.TestCase):
    def test_moonbit_async_pins(self):
        versions = defaultdict(list)
        checksums = defaultdict(list)

        def pin(path, label, pattern, decode=None):
            location = f"{path} {label}"
            matches = re.findall(pattern, (ROOT / path).read_text(), re.MULTILINE)
            self.assertEqual(len(matches), 1, location)
            if decode:
                checksums[decode(matches[0]).hex()].append(location)
            else:
                versions[matches[0]].append(location)

        nix = "dot-tools/package.nix"
        cloud = "scripts/install-agent-hooks.sh"
        pin("dot-tools/moon.mod", "import", r'^\s*"moonbitlang/async@([^"]+)"')
        pin(nix, "URL", r'url = "https://download\.mooncakes\.io/user/moonbitlang/async/([\w.-]+)\.zip"')
        pin(nix, "cache", r'^[ \t]*cp .*registry/cache/moonbitlang/async/([\w.-]+)\.zip"')
        pin(cloud, "source version", r"""^grep -Fxq 'version = "([^"]+)"'""")
        pin(nix, "index", r'^    version = "([^"]+)";')


        sha = r"([0-9a-fA-F]{64})"
        pin(
            nix, "hash", r'^    hash = "sha256-([A-Za-z0-9+/]{43}=)";', base64.b64decode
        )
        pin(nix, "checksum", rf'^    checksum = "{sha}";', bytes.fromhex)
        # The GitHub source tarball and the Mooncakes registry zip differ.
        self.assertRegex(
            (ROOT / cloud).read_text(),
            r"download async\.tar\.gz https://codeload\.github\.com/moonbitlang/async/tar\.gz/[0-9a-f]{40} "
            rf"\\\n[ \t]*{sha}\n",
        )
        self.assertEqual(len(versions), 1, dict(versions))
        self.assertEqual(len(checksums), 1, dict(checksums))
