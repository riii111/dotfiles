
## Codex Cloud の作業

同一タスクの委任・レビューには、起動時に指定されたサブエージェントの返却経路を使う。
独立したスレッドを宛先にする操作は、そのツールが現在のセッションにある場合に限る。
PR の作成・編集前は、共通の `~/.agents/skills/pr-review/references/pr-format-judge.txt` の基準でタイトルと本文を確認する。
worker と reviewer のプロンプトは `harnexus-crew check` で検査し、配置先は `${XDG_CONFIG_HOME:-$HOME/.config}/harnexus/task.json` を確認する。
`fd` がない環境では `rg --files`、GitHub の定型読み取りで `gh-loupe` がない環境では接続済みの GitHub ツールを使う。

管理チャットでは hook と rules の自動適用を前提にしない。
Git の履歴変更、削除、外部送信、依存追加の前に `~/.local/share/dotfiles-cloud/current/check コマンド 引数...` で単一の操作ごとに事前確認する。
forbidden・deny は実行せず、prompt・ask は承認を確認する。判定に失敗したら許可扱いにしない。
PR 作成・編集前には `agent-hooks pr-format-preflight` に対象リポジトリを含む tool_input.command の JSON を標準入力で渡し、言語と形式を確認する。
