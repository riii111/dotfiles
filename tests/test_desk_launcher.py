import concurrent.futures
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LAUNCHER = (
    Path(__file__).resolve().parents[1]
    / "dot_codex/skills/task-dispatch/references/desk-launcher.py"
)
spec = importlib.util.spec_from_file_location("desk_launcher", LAUNCHER)
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


class DeskLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "source"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        app = self.repo / "app"
        app.mkdir()
        for name in launcher.FILES:
            (app / name).write_text("fixture\n")
        (app / "morning-report.py").write_text(
            "import json, sys\nprint(json.dumps(sys.argv[1:]))\nsys.exit(23)\n"
        )
        self.git("add", "app")
        self.git("commit", "-qm", "first")
        self.revision = self.git("rev-parse", "HEAD")
        (app / "picker.html").write_text("later\n")
        self.git("commit", "-qam", "second")
        self.cache = self.root / "cache"

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.repo), *args], text=True
        ).strip()

    def test_parallel_first_run_and_offline_cache_use_pinned_revision(self):
        def load(_):
            return launcher.application(str(self.repo), self.revision, self.cache)

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            paths = list(executor.map(load, range(4)))
        self.assertEqual(len(set(paths)), 1)
        self.assertEqual((paths[0] / "picker.html").read_text(), "fixture\n")
        self.assertEqual(
            launcher.application("/missing/repository", self.revision, self.cache),
            paths[0],
        )

    def test_failure_does_not_leave_a_completed_cache(self):
        with self.assertRaises(subprocess.CalledProcessError):
            launcher.application("/missing/repository", self.revision, self.cache)
        self.assertFalse((self.cache / self.revision).exists())
        self.assertTrue(
            launcher.application(str(self.repo), self.revision, self.cache).is_dir()
        )

    def test_main_forwards_arguments_and_exit_status(self):
        code = """import importlib.util, sys
spec = importlib.util.spec_from_file_location('desk', sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
m.REPOSITORY, m.REVISION = sys.argv[2:4]
sys.argv = ['wrapper', 'hello world', '--flag']
m.main('morning-report.py')
"""
        env = {**os.environ, "XDG_CACHE_HOME": str(self.cache)}
        result = subprocess.run(
            [sys.executable, "-c", code, str(LAUNCHER), str(self.repo), self.revision],
            env=env,
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertEqual(json.loads(result.stdout), ["hello world", "--flag"])


if __name__ == "__main__":
    unittest.main()
