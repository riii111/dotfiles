"""Run the pinned desk application from a local cache."""

import fcntl
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REPOSITORY = "https://github.com/riii111/harnexus-desk.git"
REVISION = "6f3770c6f7fae0822cdd49821052f9092b63b4bf"
FILES = (
    "morning-report.py",
    "morning_delivery.py",
    "morning_observe.py",
    "morning_store.py",
    "morning.html",
    "dispatch-picker.py",
    "picker.html",
)


def application(repository, revision, cache):
    if len(revision) != 40 or any(c not in "0123456789abcdef" for c in revision):
        raise ValueError("desk の固定版が設定されていません")
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    destination = cache / revision
    with (cache / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if destination.is_dir() and all(
            (destination / name).is_file() for name in FILES
        ):
            return destination
        if destination.exists():
            shutil.rmtree(destination)
        with tempfile.TemporaryDirectory(prefix="desk-", dir=cache) as temporary:
            root = Path(temporary)
            repo = root / "repo"
            repo.mkdir()
            env = os.environ.copy()
            for name in (
                "GIT_DIR",
                "GIT_WORK_TREE",
                "GIT_INDEX_FILE",
                "GIT_OBJECT_DIRECTORY",
                "GIT_ALTERNATE_OBJECT_DIRECTORIES",
            ):
                env.pop(name, None)
            env["GIT_TERMINAL_PROMPT"] = "0"

            def git(*args, capture=False):
                return subprocess.run(
                    ["git", "-C", str(repo), *args],
                    env=env,
                    check=True,
                    stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                ).stdout

            git("init", "-q")
            git(
                "-c",
                "credential.helper=",
                "-c",
                "credential.helper=!gh auth git-credential",
                "fetch",
                "-q",
                "--depth=1",
                repository,
                revision,
            )
            actual = (
                git("rev-parse", "FETCH_HEAD^{commit}", capture=True).decode().strip()
            )
            if actual != revision:
                raise ValueError("desk の取得版が固定版と一致しません")
            archive = git("archive", revision, "app", capture=True)
            output = root / "app"
            output.mkdir()
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                for name in FILES:
                    member = tar.getmember("app/" + name)
                    if not member.isfile():
                        raise ValueError("desk のファイルが不正です: " + name)
                    with (
                        tar.extractfile(member) as source,
                        (output / name).open("wb") as target,
                    ):
                        shutil.copyfileobj(source, target)
            os.replace(output, destination)
    return destination


def main(script):
    cache = (
        Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
        / "harnexus-desk"
    )
    try:
        app = application(REPOSITORY, REVISION, cache)
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        tarfile.TarError,
    ) as error:
        print(
            f"desk の取得に失敗しました: {error}\nネットワークと gh auth status を確認し、必要なら gh auth login を実行してください。",
            file=sys.stderr,
        )
        return 1
    os.execv(sys.executable, [sys.executable, str(app / script), *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit("起動用スクリプトから呼び出してください")
