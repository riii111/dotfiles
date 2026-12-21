# Claude CodeのCloud

`list_sessions` の全ページでタイトル末尾が同じ `[<owner>/<repo>#<タスクID>]` のセッションを探す。
あればそのIDを返し、表示名だけの一致は無視する。
なければタスクごとに `create_session` で1つ起動する。

- source_url：対象リポジトリのURL
- source_revision：GitHubにある開始branch（積む場合は積み先のhead、指定なしなら既定branch）
- title：`<displayName> [<owner>/<repo>#<タスクID>]`（表示名なしなら角括弧部分のみ）
- permission_mode：統括役が `auto` のときだけ `auto` を指定
- prompt：[起動依頼](worker.md)を埋め、`$task-worker` のリンク先は `~/.codex/skills/task-worker/SKILL.md` の絶対パスにする。
  資料はworkerのVMから読めるHTTPS URLか、source_revisionに含まれるリポジトリ内のパスに限る。

起動後は `get_session` で確認し、`last_init_error` があるか `failed` なら原因を直して再起動する。
直せなければエラーを報告して停止する。
session IDと、`https://claude.ai/code/<session ID>`のURLを報告する。
