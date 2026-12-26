---
name: task-session-launch
description: |
  開始対象taskのworker TaskをGit worktreeで作成する。`harnexus-crew`が定型promptを生成して送信する。
  `$task-orchestration`から開始対象を受け取ったときに使う。
---

# Task Session Launch

`harnexus-crew environment` が `"host":"claude"` なら[Claude CodeのCloud](#claude-codeのcloud)だけを使う。
Crew未導入なら停止して報告する。
シェルのないCursorでは元の許可内で返却・委任ツールを使い、CLIが必要なら依頼元に相談する。

## 手順

1. 対象リポジトリのprojectIdを一度の `list_projects` で選ぶ。
   CodexはApp、harnexus内のClaudeは `mcp__codex_link__list_projects`、T3 Codeは `t3_project_list` を使う。
2. [起動依頼JSON](references/request.md)を保存する。
   [積み先](references/stacking.md)は呼び出し側の決定に従い、head branchとPRのURLを渡す。
3. `harnexus-crew launch --request <JSONの絶対パス>` を単独で一度だけサンドボックス外で実行する。
   Codexは `sandbox_permissions: require_escalated`、Claudeはそのまま実行する。
   - 自律スレッドは `harnexus autonomy status` で有効と確認した世代を `--autonomy-generation` に渡す。
     世代や結果が不明でも通常起動に切り替えない。
   - 本人の指定時だけ `--model`・`--thinking` を渡す。
     Cursorは `harnexus cursor models --json` にある `cursor-` 付きIDを使い、対応する思考量が明示された場合だけ渡す。
     T3 Codeでは思考量を渡さず、作成後にT3 Codeで設定するよう本人に伝える。
4. 成功時はthreadId・model・effortと作業報告の登録結果、既存ならそのID、失敗確定時は理由を報告して終了する。
   結果不明・モデル不一致では再送せず[送達の確認](#送達の確認)に進む。
   `create_thread`・`t3_thread_launch` は直接呼ばない。

## 送達の確認

`harnexus-crew state --request <JSON> --compact` で照会する。
旧版で未対応の場合や送信本文 `prompt` が必要な場合は `--compact` を外す。
最上位の `workerThreadId`・`pending`・`pendingThreadId`・`requested` / `actual` を確認する。
ユーザーがAppで確認した結果だけを、承認を得て記録する。
送信済みなら`harnexus-crew resolve --request <JSON> --sent [--thread-id <ID>]`、未送信なら`--not-sent`で記録する。

## Claude CodeのCloud

手順1〜4と送達の確認を[セッションの照合と起動](references/claude-cloud.md)に置き換える。
