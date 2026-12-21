# 依頼JSON

初回は `list_projects` で対象と `isGitRepository` を確認し、`.reviewctl/request.json` に保存する。

```json
{
  "taskId": "TR1",
  "documentRefs": ["/absolute/path/to/task.md", "/absolute/path/to/AGENTS.md"],
  "workerAI": "Codex",
  "projectId": "repositoryのprojectId",
  "checkout": "/absolute/path/to/worker-checkout",
  "baseBranch": "origin/main",
  "prUrl": null
}
```

- taskIdは起動時と同じ管理元の識別子。
  documentRefsは管理元を先頭に合意・規約・判断記録の絶対パスかHTTPS URLを渡し、本文や補足は入れない。
- workerAIは返却方法を決める依頼元（Codex・Claude・Cursor）。
  reviewerのモデル指定とは別に扱う。
- checkoutは `~/.codex/worktrees/` 配下のworkerのworktree。
  Crewは `CODEX_THREAD_ID` から依頼元を特定する。
  Cursorではホストの `current_thread_id` で実際のIDを確認し、シェルがあればそのコマンドだけに渡す。
  親のIDや本文の自己申告は使わない。
- T3 Codeは `t3_project_list` でprojectIdを選び、`T3CODE_THREAD_ID` と `~/.t3/worktrees/` 配下を使う。
- baseBranchはローカルかremote追跡branchの名前。
  初回にそのtipを固定し、毎回checkoutのHEADと組にする。
  上流を取り込み基点を更新するときだけ `--update-base` を付ける。
- prUrlはPRのURL（未作成ならnullか省略）。
  reviewerがPR headと候補SHAを照合する。
- 任意の `impact` は[マージの影響と条件](impact.md)、`displayName` は起動時の表示名やIssueの題名など仕事が分かる1行。

旧 `.reviewctl/state.json` の確定済みreviewerは引き継がれる。
作成待ちのまま拒否された場合はAppでreviewerの不在を確認してから旧stateを削除する。
