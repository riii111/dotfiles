import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "dot_codex/skills/task-dispatch/references/morning-report.py"


class DeskLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = {**os.environ, "HOME": str(self.root), "XDG_DATA_HOME": ""}

    def run_wrapper(self, *args):
        return subprocess.run(
            [sys.executable, str(WRAPPER), *args],
            env=self.env,
            text=True,
            capture_output=True,
        )

    def install(self, data):
        desk = data / "harnexus-desk"
        app = desk / "versions" / "first"
        app.mkdir(parents=True)
        (app / "morning-report.py").write_text(
            "import json, sys\nprint(json.dumps(sys.argv[1:]))\nsys.exit(23)\n"
        )
        (desk / "current").symlink_to(app, target_is_directory=True)

    def test_forwards_arguments_and_exit_status_from_resolved_version(self):
        self.env["XDG_DATA_HOME"] = str(self.root / "data")
        self.install(self.root / "data")
        result = self.run_wrapper("hello world", "--flag")
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertEqual(json.loads(result.stdout), ["hello world", "--flag"])

    def test_empty_xdg_data_home_uses_default(self):
        self.install(self.root / ".local/share")
        self.assertEqual(self.run_wrapper().returncode, 23)

    def test_missing_install_explains_how_to_sync(self):
        result = self.run_wrapper()
        self.assertEqual(result.returncode, 1)
        self.assertIn("dotctl sync-agent-tools", result.stderr)
        self.assertIn("dotctl sync-agent-tools --force", result.stderr)


if __name__ == "__main__":
    unittest.main()
