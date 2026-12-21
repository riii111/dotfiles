---
name: task-review-cycle
description: |
  `$task-worker`のローカル固定SHA差分を独立review Taskでレビューし、修正と再レビューをLGTMまで反復する。
  レビュー工程の開始・再開時に使う。
---

# Task Review Cycle

Codex Cloudは[専用手順](#codex-cloud)を使う。
ほかは `harnexus-crew environment` で判別し、`"host":"claude"` なら[Claude CodeのCloud](#claude-codeのcloud)を先に読む。
`"app":"t3"` なら[T3 Code](#t3-code)を確認する。
自律委任は起動時の指示を優先する。

## 依頼

Crew未導入なら本人に伝えて停止する。
修正・検証・基点・完了条件は [task-worker](../task-worker/SKILL.md) に従う。
`git status` で候補をcommit済みかつ追跡ファイルに未commitの変更がないと確認する。
worktreeの `.reviewctl/` に `*` だけの `.gitignore` と [request.json](references/request.md) を置く。

```sh
harnexus-crew review --request <worktree>/.reviewctl/request.json
```

- サンドボックス外でコマンド単体を一度だけ実行する。
  Codexは `sandbox_permissions: require_escalated`、Claudeはそのまま実行する。
- 本人の指定時だけ `--model`・`--thinking` を渡す。
  Cursorは `harnexus cursor models --json` の `cursor-` 付きIDを使い、対応する思考量が明示された場合だけ渡す。
  Claude workerのreviewerはCodexモデルに限り、Claudeモデルを指定されたら選び直しを求める。
- 初回は新しい担当、以後は同じ担当に依頼する。
  同じheadは再送せず、失敗時は理由を報告し、作成・送信ツールを直接呼ばない。
  結果不明・モデル不一致なら[再開](#再開)に従う。

## 結果の受取

通常のローカルでは `harnexus-crew state --request <JSON> --compact` の `reviewerThreadId` を使う。

- 通常のローカルCodexはターンを終えず、`codex_app__wait_threads` で待つ。
  返信が拒否されても今回のレビューが完了したら `codex_app__read_thread` でそのターンの最終回答を読む。
  拒否理由だけ、失敗・中断などで判定がなければ起動元に報告する。
- 自律委任のCodexはターンを終了し、指定経路で受け取る。
- Claudeはharnexusの `wait_threads`（timeoutMsは60000以下）で待つ。
  対象別errors・失敗・中断の理由を確認し、回答が足りなければ `read_thread` で最新1ターン・出力なしから読む。
- Cursorがどちらかの担当なら[Cursorでの返却](references/reply-Cursor.md)に従う。

正常なタイムアウトでは `cursor` を次の `afterCursor` に渡し待ち続ける。
結果受取時に再度stateを取得し、最終回答の送信元とbase/headが `reviewerThreadId`・`base`・`head` に一致することを確かめる。
途中経過や照合不能な判定は採用せず、返信と最終回答が重複しても一度だけ扱う。

照合した各回の判定を[対象版に記録](references/metrics.md)し、現在の基点とHEADに一致する判定だけを使う。
保留なら不足を解消する。
修正後は同じJSONのPR URL・参照文書を必要に応じて更新して再依頼する。
LGTM後の指摘修正は [再レビューの例外](../task-worker/SKILL.md#prへの指摘対応)に従う。

## 再開

stateの最上位で担当とbase/head、`pending`・`pendingHead`・`pendingThreadId`、モデルの `requested` / `actual` を確認する。
旧版や送信本文 `prompt` が必要なときは `--compact` を外す。
ユーザーがAppで確認した結果だけを、承認を得て記録する。
送信済みなら`harnexus-crew resolve --request <JSON> --sent [--thread-id <ID>]`、未送信なら`--not-sent`で記録する。
上流を取り込み基点を更新する場合だけ `--update-base` を付ける。

## レビュー時の確認事項

worker checkoutでレビューし、branchやcheckoutは変更しないでください。
受信メタデータにsource_thread_idがあれば、workerのチャットIDと照合してください。
期待するIDが分からない場合、またはIDが不一致の場合は判定保留にしてください。
依頼されたbase/headをGitで確認し、その固定差分の判定を進めてください。
SHAが確認できない場合や依頼のSHAと異なる場合は判定保留にしてください。
ローカル固定SHA差分をレビューし、PRとCIはPRのheadが候補SHAと一致する場合だけ根拠にしてください。
base branchが進んだことだけを理由にLGTMを保留しないでください。
参照文書に根拠がなく、人が答えないと決まらない判断は、決めた点・選んだもの・推奨を確認事項として結果に含めてください。
要件を満たす選択肢の好みだけなら、判定を進めてください。
参照文書に影響の調査結果があれば、[reviewerが確かめること](references/impact.md#reviewerが確かめること)に従ってください。
要件を満たすか判断するための証拠が不足していれば、判定保留として不足を示してください。

## T3 Code

現行CrewはT3からの依頼を拒否する。
対応版でのみ[T3の依頼と受取](references/t3.md)を使う。

## Claude CodeのCloud

同一headの再依頼条件・結果受取・復旧は[VM内でのレビュー](references/claude-cloud.md)に従う。

## Codex Cloud

Crewによる依頼・受取の代わりに[VM内のサブエージェント](references/codex-cloud.md)を使う。
