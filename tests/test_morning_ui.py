import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MorningUiTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_browser_state_transitions(self):
        result = subprocess.run(
            [
                "node",
                str(ROOT / "tests/morning-ui-test.cjs"),
                str(ROOT / "dot_codex/skills/task-dispatch/references/morning.html"),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
