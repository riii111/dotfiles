# 起動依頼JSON

```json
{
  "taskId": "TR1",
  "documentRefs": [
    "/absolute/path/to/task.md",
    "https://linear.app/example/issue/EX-1",
    "/absolute/path/to/AGENTS.md"
  ],
  "completionTarget": "draft_pr",
  "projectId": "repositoryのprojectId"
}
```

- taskId: 管理元で対象を特定する識別子。
  Issue番号や文書内のTR1など。
- documentRefs: 管理元を先頭に置く、絶対パスまたはHTTPS URLの配列。
  合意・制約・依存成果・担当境界とworktree外の資料や規約も必要に応じて渡す。
- completionTarget: ユーザーが許可した到達点。
  implementationは実装・検証、draft_prはDraft PR・CI成功、mergeはマージまで。
  調査専用の値がないため、調査だけを委任するときは `implementation` を使い、[調査の進め方](../../task-worker/references/research.md)の絶対パスをdocumentRefsの末尾に加える。
  調査範囲と成果物の指定は参照文書に残す。
- projectId: 対象リポジトリのprojectId。
- startingBranch: 任意。
  ユーザーが開始branchを明示した場合と、[PRの積み方](stacking.md)で積むと決めた場合だけ指定する。
  省略時はprojectのdefault branchから作る。
- stackPullRequest: 任意。
  積む場合は確認した積み先のPR URLを指定し、同じURLを `documentRefs` に、head branchを `startingBranch` に渡す。
  依存なしと確認できた場合は `null`、不明なら省略する。
- displayName: 任意。
  一覧で仕事が分かる一行の名前（Issueのタイトルなど）。
- report: 自律起動で使う任意の作業報告の初期値。
  `title`・`goal`・`target`・`expectedPullRequests` を渡す。
  `target` は実際の目標を `research`・`implementation`・`draft_pr`・`merge` から選び、許可上限の `completionTarget` から推測しない。
  `expectedPullRequests` は確定した対象PRのURLの配列とし、なければ空配列にする。
  担当の紐付け後の登録と失敗時の扱いは[作業報告](../../task-orchestration/references/work-report.md#登録と更新)に従う。

資料本文は参照文書へ置き、JSONには上記の項目だけを書く。
