
## Codex Cloud の作業

同一タスクの委任・レビューには、起動時に指定されたサブエージェントの返却経路を使う。
独立したスレッドを宛先にする操作は、そのツールが現在のセッションにある場合に限る。
PR の作成・編集前は、対象 checkout の `.agents/skills/pr-review/references/pr-format-judge.txt` の基準でタイトルと本文を確認する。
worker と reviewer のプロンプトは `harnexus-crew check` で検査し、配置先は `${XDG_CONFIG_HOME:-$HOME/.config}/harnexus/task.json` を確認する。
`fd` がない環境では `rg --files`、GitHub の定型読み取りで `gh-loupe` がない環境では接続済みの GitHub ツールを使う。
