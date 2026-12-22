"""Run the installed desk application."""

import os
import sys
from pathlib import Path


def main(script):
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    try:
        app = (data / "harnexus-desk" / "current").resolve(strict=True)
        if not (app / script).is_file():
            raise FileNotFoundError(app / script)
    except (OSError, RuntimeError) as error:
        print(
            f"desk がインストールされていません: {error}\n"
            "dotctl sync-agent-tools を実行してください。\n"
            "同期後も見つからない場合は dotctl sync-agent-tools --force を実行してください。",
            file=sys.stderr,
        )
        return 1
    os.execv(sys.executable, [sys.executable, str(app / script), *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit("起動用スクリプトから呼び出してください")
