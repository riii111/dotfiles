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
- projectId: list_projectsで選んだGit repositoryのprojectId。
  T3 Codeでは`t3_project_list`で選ぶ。
- startingBranch: 任意。
  ユーザーが開始branchを明示した場合と、[PRの積み方](stacking.md)で積むと決めた場合だけ指定する。
  省略時はprojectのdefault branchから作る。
- displayName: 任意。
  一覧で仕事が分かる一行の名前（Issueのタイトルなど）。

資料本文は参照文書へ置き、JSONには上記の項目だけを書く。
同一projectId・taskIdでも、表示名以外の依頼内容や自律登録の親・世代を変えて起動し直さない。
