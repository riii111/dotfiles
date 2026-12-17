import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILT = "_build/native/release/build/cmd/main/main.exe"
FAKE_COMMANDS = {
    "rustup": "",
    "cargo": 'mkdir -p "$HOME/.local/bin"\n: >"$HOME/.local/bin/git-prune-gone"\n'
    'chmod +x "$HOME/.local/bin/git-prune-gone"\n',
    "nix": f'built="$HOME/ghq/github.com/riii111/agents-retro/{BUILT}"\n'
    'mkdir -p "$(dirname "$built")"\n: >"$built"\n',
}
SCRIPTS = {
    "git-prune-gone": "run_after_git-prune-gone-links.sh",
    "agents-retro": "run_after_install-agents-retro.sh",
}


class ToolInstallScriptsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        fake_bin = self.home / "fake-bin"
        fake_bin.mkdir()
        for name, body in FAKE_COMMANDS.items():
            command = fake_bin / name
            command.write_text(f'#!/bin/sh\necho {name} >>"$HOME/installs.log"\n{body}')
            command.chmod(0o755)
        # An inherited GIT_DIR would point git at this checkout instead.
        self.environment = {
            **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            "HOME": str(self.home),
            "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
        }
        self.caller = self.home / "caller"
        self.git(self.home, "init", "-q", str(self.caller))

    def git(self, repo, *args):
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "user.name=test",
                "-c",
                "user.email=test@example.com",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            check=True,
            env=self.environment,
        )

    def installs(self, script):
        subprocess.run(
            ["sh", str(REPO_ROOT / script)],
            check=True,
            env={**self.environment, "GIT_DIR": str(self.caller / ".git")},
            stdout=subprocess.DEVNULL,
        )
        log = self.home / "installs.log"
        return [line for line in log.read_text().split() if line != "rustup"]

    def test_installs_a_tool_again_only_when_its_checkout_changes(self):
        for name, script in SCRIPTS.items():
            with self.subTest(name):
                repo = self.home / "ghq" / "github.com" / "riii111" / name
                repo.mkdir(parents=True)
                self.git(repo, "init", "-q", "-b", "main")
                (repo / ".gitignore").write_text("_build\n")
                (repo / "source").write_text("first\n")
                self.git(repo, "add", ".")
                self.git(repo, "commit", "-q", "-m", "first")
                (self.home / "installs.log").unlink(missing_ok=True)

                self.assertEqual(len(self.installs(script)), 1)
                self.assertEqual(len(self.installs(script)), 1)

                self.git(repo, "commit", "-q", "--allow-empty", "-m", "second")
                self.assertEqual(len(self.installs(script)), 2)

                (repo / "source").write_text("edited\n")
                self.assertEqual(len(self.installs(script)), 3)
                self.git(repo, "checkout", "-q", "--", "source")
                self.assertEqual(len(self.installs(script)), 4)
                self.assertEqual(len(self.installs(script)), 4)


if __name__ == "__main__":
    unittest.main()
