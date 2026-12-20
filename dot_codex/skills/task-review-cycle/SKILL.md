---
name: task-review-cycle
description: |
  `$task-worker`のローカル固定SHA差分を独立review Taskでレビューし、修正と再レビューをLGTMまで反復する。
  レビュー工程の開始・再開時に使う。
---

# Task Review Cycle

Codex Cloudで起動されたworkerは、先に末尾の「Codex Cloud」の手順を使う。
その他の実行環境では、`harnexus-crew environment`が`"host":"claude"`を返す場合に「Claude CodeのCloud」を読む。
`"app":"t3"`を返す場合は、先に「T3 Code」を読む。

commit済み候補をfreshなreviewerへ渡し、以後は同じreview Taskで続ける。
自律案件では、起動時に渡された指示をこの手順より優先する。
修正・検証・review基点・完了条件は[task-worker](../task-worker/SKILL.md)に従う。
判定を採用する前に、レビュー対象のbase/headを現在のレビュー基点と作業中のHEADに照合する。
候補が変わっていれば旧版の判定は旧版にだけ記録し、新しい候補はtask-workerの再レビュー条件に従う。
LGTMの後に、owner・レビュアー・reviewerから伝えられた指摘への修正は、再レビューに回さない。
対象の範囲と完了条件は、task-workerの「PRへの指摘対応」に従う。

## 依頼と結果の受取

`harnexus-crew`が未導入ならユーザーに伝えて停止する。
worktreeに`*`だけの`.gitignore`を置いた`.reviewctl/`を作り、[依頼JSON](references/request.md)を`.reviewctl/request.json`へ保存する。
候補はcommit済みで、追跡ファイルに未commitの変更がないことを`git status`で確認する。

1. `harnexus-crew review --request <worktree>/.reviewctl/request.json`をサンドボックス外で一度実行する。
   Codexは`sandbox_permissions: require_escalated`を付け、Claudeはそのまま実行する（サンドボックス対象外）。
   パイプ・リダイレクト・`cd`などを付けず単独で実行する（付けると対象外にならない）。
   ユーザーがモデル設定を指定した場合だけ`--model`・`--thinking`を渡す。
   Cursorを指定する場合は`harnexus cursor models --json`で得た`cursor-`付きの実在するモデルIDを`--model`に渡す。
   `--thinking`はそのモデルに対応する値を明示された場合だけ渡す。
2. harnexus-crewがbase/head SHAを固定し、初回はreviewerを作成、以後は同じreviewerへ送る。
   同じheadは再送しない。
   失敗時は出力の理由を報告し、create_thread・send_message_to_threadを直接呼ばない。
3. 依頼が受理されたら、登録済みのreviewerから結果を取得する。
   通常のローカルCodexでは、返信の送信が拒否されても作業を続けられるよう、workerはターンを終了せずに待つ。
   `harnexus-crew state --request <JSON> --compact`の`reviewerThreadId`を指定して`codex_app__wait_threads`を呼び、タイムアウト時は返された`cursor`を次の`afterCursor`に渡して待ち続ける。
   返信が届かなくても、今回のレビューが完了したら`codex_app__read_thread`でそのターンの最終回答を読み、手順4へ進む。
   送信拒否の説明しかなく判定が取れない場合や、失敗・中断で回答がない場合は起動元に報告する。
   自律委任のCodexはターンを終了し、指定された経路で結果を受け取る。
   Claudeはharnexusの`wait_threads` / `read_thread`で待つ。
4. `harnexus-crew state --request <JSON> --compact`で状態を取得する。
   依頼したreviewerの最終回答の送信元とbase/headを、`reviewerThreadId`・`base`・`head`と照合する。
   照合できない結果や途中経過は採用しない。
   同じレビューの返信と最終回答が両方届いても、指摘への対応は一度だけ行う。
   照合した各回の判定は[レビュー計測](references/metrics.md)に記録する。
   修正後は同じJSONのPR URL・参照文書を必要に応じて更新し、手順1から繰り返す。
   LGTM後の指摘への修正では繰り返さない。
   判定保留なら不足を解消する。

Claudeはwait_threadsのtimeoutMsを60000以下にし、cursorを次のafterCursorへ渡す。
正常timeoutでは待機を続け、対象別errors・失敗・中断は理由を確認する。
最終回答が足りなければread_threadで最新1turn・出力なしから読み、commentaryだけで判定しない。
Claude workerのreviewerはCodexモデルに限られる。
Claudeモデルを指定された場合は、対応するモデルの指定を求める。

Cursorがworkerまたはreviewerの場合は[Cursorの返却方法](references/reply-Cursor.md)に従う。
通常の返却は、workerの種類ではなくreviewer自身の実行環境に対応する送信手段を使う。
Cursorのreviewerはホスト提供の`send_message_to_thread`を使い、Appの承認と送信の受理を確認する。
Cursorには現時点でシェルがないため、Cursor自身が`harnexus-crew`やGitを実行できるとは扱わない。
必要な操作が使えなければ依頼元に相談する。

結果不明・モデル不一致では再実行しても送信されない。
ユーザーがAppで確認した結果だけを、承認を得て記録する。
送信済みなら`harnexus-crew resolve --request <JSON> --sent [--thread-id <ID>]`、未送信なら`--not-sent`で記録する。

## 再開と基点更新

`harnexus-crew state --request <JSON> --compact`の出力は`prompt`を除く平らなJSON。
旧版で`--compact`が使えない場合や、復旧で送信本文が必要な場合は`--compact`を外す。
次のキーを最上位から読む。

- `reviewerThreadId`
- `base`・`head`
- `prompt`：最後に送ったもの（詳細表示のみ）
- `requested`/`actual`：reviewerのモデル
- `pending`・`pendingHead`・`pendingThreadId`

競合解消などで上流を取り込んで基点を更新する場合だけ`--update-base`を付ける。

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

`harnexus-crew environment`が`"app":"t3"`を返す場合、reviewerはT3 Codeのスレッドで動き、次のとおり読み替える。

- 依頼JSONのprojectIdは`t3_project_list`で選ぶ。
- reviewerは[返却方法](references/reply-T3.md)に従い、`t3_thread_send`でworkerへ結果を送る。
- 手順3は、Codexはturnを終了し、届いた結果で次turnを始める。
  Claudeは届いた結果を使う。
  届かなければ`t3_thread_wait`で待ち、`t3_thread_read`で最新の回答を読む。
  timeoutMsは60000以下にする。
- 手順2の「create_thread・send_message_to_threadを直接呼ばない」は、`t3_thread_launch`・`t3_thread_send`にも当てはまる。
- `--thinking`と、再レビューの`--model`は渡せない。

## Claude CodeのCloud

`harnexus-crew environment`が`"host":"claude"`を返す場合、reviewerは同じVMのCodex CLIで動き、Appのチャットは使わない。
この節が、手順2の「同じheadは再送しない」と手順3〜4の受け取り方に代わる。
依頼JSONは次のとおりにする。

- workerAIは`Claude`にし、projectIdは付けない（list_projectsは使わない）。
- checkoutはリポジトリの最上位の絶対パスでよい。
- documentRefsは、checkout内のファイルの絶対パスかHTTPSのURLにする。
  起動依頼でリポジトリ内のパスとして渡された参照文書は、checkoutを前に付けて絶対パスにする。
- GitHubのIssueやPRの本文は、reviewerのsandboxから読めないことがある。
  本文を取得して`.reviewctl/`に保存し、そのファイルの絶対パスを渡す。

`harnexus-crew review --request <JSON>`はレビューが終わるまで戻らず、1〜2分かかる。
Bashのtimeoutは最大10分で、`HARNEXUS_REVIEW_TIMEOUT_MS`（既定30分）に届かないため、バックグラウンドで実行して終了を待つ。
出力の`status`が`completed`なら、`verdict`・`answer`・`base`・`head`をそのまま結果として扱う。
`verdict`が`null`なら`answer`を読み、判定の行がなければ判定保留として扱う。
照合した各回の判定は[レビュー計測](references/metrics.md)に記録する。
`state --request`・wait_threads・read_threadは使わない。
修正後は同じ依頼JSONで再実行し、同じreviewerに再レビューさせる。
taskId・workerAI・checkoutは変えず、PRを作った後はprUrlを更新する。
判定が`LGTM`か`修正必要`だったheadは拒否されるため、修正をcommitしてから再実行する。
判定保留なら、reviewerに足りなかった資料などを依頼JSONに足し、同じheadのまま再実行する。
reviewerを`codex exec`で直接呼ばず、追加の依頼もすべて`harnexus-crew review`を通す。
ユーザーがAppのReviewチャットからreviewerへ送ったメッセージが届いたら、その本文をファイルに保存する。
`harnexus-crew review --request <JSON> --ask <そのファイル>`で同じreviewerへ渡し、出力の`answer`をそのまま返す。
`--ask`は判定もレビュー済みのheadも変えない。
回答で修正が必要になったら、通常どおり修正をcommitして再レビューする。
出力が結果不明（`--recover discard`の案内）なら再実行せず、報告して停止する。
reviewerを確かめたうえでownerが送り直すと決めた場合だけ、`--recover discard`を付けて実行する。

VMが作り直されると、依頼JSONとレビューの状態とreviewerの会話は失われる。
依頼JSONを作り直して実行すると、新しいreviewerが現在のbase branchのtipを基点に全体をレビューする。

## Codex Cloud

同じVMで動くCodexのサブエージェントを独立reviewerとして1体起動する。
reviewerはworkerのSubagentsに表示される。
checkoutの絶対パス、タスクの根拠資料、固定base/head SHA、判断に必要なログや生成物のパスを渡す。
[ai-code-review](../ai-code-review/SKILL.md)と[レビュー時の確認事項](#レビュー時の確認事項)に従った判定・指摘・base/headを受け取る。
返ったbase/headが依頼と一致することを確認する。
修正をcommitしたら、保存した同じreviewer IDへ継続依頼（`followup_task`）を送り、新しいheadをレビューさせる。
必要な追加質問も同じreviewerへ送る。
各回のreviewer ID・判定・base/headはworkerチャットに残す。
照合した各回の判定は[レビュー計測](references/metrics.md)にも記録する。
サブエージェントの起動や同じreviewerへの継続ができない場合は、その時点のSHAと理由を報告する。
