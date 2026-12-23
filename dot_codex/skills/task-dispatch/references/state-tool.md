# 台帳の定型処理

同じlockを保ち、対象1件ずつ `{"operation":"操作名","now":"時刻","facts":{観測}}` を渡す。
`now` は毎回、時差付きの現在時刻。
取得不能を `none` や `false` で補わない。

```sh
harnexus-crew dispatch-state ~/agent-desk/items/<file>.yaml < <入力JSON>
```

外部の照会・送信は呼び出し側が行う。
成功時はJSONの `result` に従い、失敗時はその項目を止めて理由を記録する。

## 照合

`reconcile` の `facts` は以下の通り。
優先条件が確定したら後続の観測は不要。

- `issue` は `open`・`closed`、手動でIssueなしなら `none`。
- PR欄が空の `running`・`needs_decision` は `discovered_pr` にURL、該当なしなら空文字を渡す。
  Issue側と実装先のDevelopmentリンクと本文のclose対象を調べ、履歴に移した完了済みPRは除く。
- `pr` は `open`・`closed`・`merged`・`none`。
- 旧形式で担当が空の `running` は `harnexus-crew state --request requests/<file>.json` で `launch_state` を確認する。
  `workerThreadId` があれば `launched` と `worker_thread`、保留中は `pending`、両方なければ `absent`。
- 日別の `launch_keys` にあり、`launch_started_at` 以降のその実行で `launch_requested` を記録した項目は定時親の対象とする。
  元の親・世代・taskIdとCrewの起動記録を照合する。
  準備済みで担当や起動結果が不明なら `absent` を渡さず占有を残す。
  定時親の担当の停止や完了は親の報告で扱い、旧形式の `turn`・`resumed` による状態変更や続行はしない。
  IssueのcloseやPRのmergeは通常どおりGitHubの観測から反映する。
  親の終了後の扱いは[終了した定時親](#終了した定時親)に従う。
- 担当のいる `running` は `read_thread` で最新1ターンを出力なしで読み、idleだけで停止と判断しない。
  `turn` は進行中なら `active`、次の4種は `detail` も1行で渡し、ほかの最終回答は `stopped`。
  - `research` は実在する成果ファイルのパスと実装へ進むかの判断
  - `question` は本人に必要な設計判断の問い
  - `implementation` は依頼どおり実装・検証・commitが済み、Draft PR作成の判断待ち
  - `notification` はメンション・レビュー依頼を避けた通知条件とDraft PR作成の判断待ち
- PRなし・close済みの `needs_decision` に担当がいれば、最後の判断待ち以降のターン開始を `resumed` に `yes` / `no` で渡す。

`result` が `stopped` なら続行候補とする。
予定作成時は[着手判定](plan.md#着手できるか判断する)の結果も記録する。

## 終了した定時親

日別の元の親・世代を `status` と `harnexus-crew reports --parent <親> --generation <世代>` で照合する。
停止・期限切れの同世代でも明示IDで報告を読む。
世代不一致・取得不能・送達不明は未確認として占有を保ち、自動で再起動しない。
同一世代の終了を確認したら、その起動の担当と報告をCrewの記録と照合し、台帳を次のように反映する。

- Issue close・PR mergeは通常の `reconcile` で `done`、open PRは `review_ready` とする。
- PRのない調査完了や実装完了は、成果と到達点を確認して通常の `reconcile` の `research`・`implementation` を使い、判断待ちにする。
- 未完了・失敗・報告不足は理由と次の確認を `next_action` に残し、`needs_decision` にする。

古い親の終了は新しい世代への委任を許可しない。
再計画では最新の台帳と本人の依頼・承認を確認し、過去の `launch_keys` を現在の担当とみなさない。
既存担当の引き継ぎや `worker_thread` の解除は従来の本人確認を守る。

## 予定と自律委任

`approval` で未使用の予定（`unused_plan`）と有効なOK（`approved`）を確認する。
[委任中と確認した項目](../SKILL.md#自律委任中の仕事を除く)だけ `exclude` に `delegated: true` を渡して両方を閉じる。
返事の解釈と個別の記録は呼び出し側が担う。

## 停止案件の引き継ぎ

`handoff` は台帳を変えず、`result.include` で掲載を判定する。
`uncertain` なら不明点を明示する。

- `request` は明示依頼 `explicit`、自動承認のみ `automatic`、取り消し `cancelled`、不明 `unknown`。
- `current` は停止 `blocked`、再開・進行中 `active`、復旧・完了 `resolved`、不明 `unknown`。
- `included_today` は今回の起動・続行の報告に既出かを示す真偽値。
- 掲載候補は次の担当 `actor` と操作 `action` を各1行で渡す。
  不明なら状態を確認する人と操作を示す。

## 起動

[確認・委任一覧の再取得](launch.md#起動の手順)後、`prepare_launch` に `checks_passed: true`、`autonomy_clear: true` と次の観測を渡す。

- `project_id` は確認5の結果、`display_name` は子Issueの題名か手動依頼の要約。
- `umbrella` は設定の親Issue（`owner/repo#番号`）、なければ空文字。
- 確認した積み先か引き継ぐPRがあれば、実装先のhead branchを `starting_branch` に渡す。
  `gh pr view <番号> --repo <owner>/<repo> --json headRefName` で取得する。
  引き継ぎは `handoff: true` も加える。

手動依頼の参照先がなければ[決定メモ](launch.md#決めたことのメモ)に依頼内容を残す。
`prepare_launch` が台帳と同名の `requests/<file>.json` に[起動依頼](../../task-session-launch/references/request.md)を保存する。
終了コード0かつ `result` が `prepared` のときだけ起動する。

サンドボックス外での起動が拒否されたら、`launch_denied` の `facts.requested_at` に直前の `prepare_launch` の `now` を渡す。
同じ起動に `failed` とAppでの確認事項を記録し、`needs_decision` にする。
記録に失敗してもその回の起動・送信は再開しない。

### 確実な未送信

同じlockの下で、該当する準備の `launch_requested`、担当が空の `running`、その依頼を起動操作に渡していない事実を確認する。
起動操作の結果不明や担当の有無を照合できない場合はこの処理を使わず、占有を残す。
確実に未送信なら台帳に `failed` と理由、`running→needs_decision: <理由>` の `status` を追記する。
`status` は `needs_decision`、`next_action` は手動親への引き継ぎか本人による確認に設定する。
担当を作らず、自動で再送しない。
記録に失敗した場合も再送せず、その項目の照合を残す。

## 続行

[続行の理由](continue.md)ごとに `reason`、`ref`、`max_continues` を渡す。
`turn` は `active` か `finished`、後者は終了時刻 `turn_ended_at` も渡す。

- `preview_continue` は予定用の判定だけを返す。
- `continue` は判定を返し、`no_progress`・`confirm_delivery`・`limit` では `detail` の内容と `needs_decision` を記録する。
- `prepare_continue` には `eligible: true`、直前の照合による `autonomy_clear: true` と全理由の配列 `reasons` を渡す。
  終了コード0でも全件 `send` 以外は記録されず、送信しない。
