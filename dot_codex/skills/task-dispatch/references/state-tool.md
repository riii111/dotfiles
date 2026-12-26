# 台帳の定型処理

同じlockを保ち、対象1件ずつ `{"operation":"操作名","now":"時刻","facts":{観測}}` を渡す。
`now` は毎回、時差付きの現在時刻。
取得不能を `none` や `false` で補わない。

```sh
harnexus-crew dispatch-state ~/agent-desk/items/<file>.yaml < <入力JSON>
```

外部の照会・送信は呼び出し側が行う。
成功時はJSONの `result` に従い、失敗時はその項目を止めて理由を記録する。

起動の照会で旧版が `--compact` に未対応の場合や送信本文 `prompt` が必要な場合は、このオプションを外す。

## 照合

`reconcile` の `facts` は以下の通り。
優先条件が確定したら後続の観測は不要。

- `issue` は `open`・`closed`、手動でIssueなしなら `none`。
- PR欄が空の `running`・`needs_decision` は `discovered_pr` にURL、該当なしなら空文字を渡す。
  Issue側と実装先のDevelopmentリンクと本文のclose対象を調べ、履歴に移した完了済みPRは除く。
- `pr` は `open`・`closed`・`merged`・`none`。
- 旧形式で担当が空の `running` は `harnexus-crew state --request requests/<file>.json --compact` で `launch_state` を確認する。
  `workerThreadId` があれば `launched` と `worker_thread`、保留中は `pending`、両方なければ `absent`。
- [定時親の対象](#定時親の対象)で親が占有中なら `scheduled_parent_active: true` を渡す。
  Issue・PRの観測後、旧形式の `turn`・`resumed` は渡さず、停止や完了は親の報告で扱う。
  親の終了後は[終了した定時親](#終了した定時親)で引き継ぎの条件を確認し、揃ったら省略または `false` とする。
  占有が不明なら照合を止め、占有を残す。
- 担当のいる `running` は `read_thread` で最新1ターンを出力なしで読み、idleだけで停止と判断しない。
  `turn` は進行中なら `active`、次の4種は `detail` も1行で渡し、ほかの最終回答は `stopped`。
  - `research` は実在する成果ファイルのパスと実装へ進むかの判断
  - `question` は本人に必要な設計判断の問い
  - `implementation` は依頼どおり実装・検証・commitが済み、Draft PR作成の判断待ち
  - `notification` はメンション・レビュー依頼を避けた通知条件とDraft PR作成の判断待ち
- PRなし・close済みの `needs_decision` に担当がいれば、最後の判断待ち以降のターン開始を `resumed` に `yes` / `no` で渡す。

旧形式の担当が残る項目は `stopped` を含め未確認として本人に示す。
[担当を外す条件](item.md#status)を満たすまで、再判定・送信・新規起動を保留する。
予定作成時は[着手判定](plan.md#着手できるか判断する)の結果も記録する。

## 結果不明の照合

次回のlock取得後、未解決の操作（記録直後の中断を含む）を再送せず次の記録と突き合わせる。

- 起動は保存した依頼と `harnexus-crew state --request <絶対パス> --compact`、担当の実ターンを照合する。
  親があれば `harnexus-crew state --parent <ID> --generation <世代>` と `harnexus autonomy history <ID>` も確認する。
  同じ依頼の成功が確定すれば未記録の担当IDと `launched` を補い、起動結果だけで判断待ちなら元の進行状態に戻す。
  記録なしだけで未起動とはみなさない。
- 過去の `continue_sent` は時刻・理由・refと送信先の受信履歴を照合する。
  後から受理が判明しても送達以外の判断待ちは残す。
  送達だけが判断待ちならopen PRありは `review_ready`、ほかは `running` に戻し、変更を `status` に記録して最新ターンを照合する。
- 予約作成はAppの登録一覧で対象project・指示・日時が一致する新規登録を特定し、IDを補う。

判明した結果を履歴に残し、拒否・未実行も自動再試行しない。
不明な分だけ占有を維持して本人に確認を頼み、再判定・送信・別の親からの起動を止める。

## 定時親の対象

日別の早朝・即時それぞれの `launch_keys` にあり、その実行の `launch_started_at` 以降に `launch_requested` を記録した項目が対象。
親・世代・taskIdとCrewの起動記録を照合する。
準備に失敗した項目と、起動前の拒否が確定し `launch_denied` を記録した項目は除く。
準備後に起動したか不明なら `absent` を渡さず占有を残す。
履歴へ移した担当や過去の選択キーだけを理由に後の別の予定や起動を除外しない。
対象や起動結果を特定できなければ保留する。

## 終了した定時親

日別の元の親・世代を `harnexus autonomy status <ID>`、[共通の作業報告](../../task-orchestration/references/work-report.md#閲覧と判断)、[起動記録と親履歴](#結果不明の照合)で照合する。
次をすべて確認できるまで占有を保ち、不足を `next_action` に残す。

- 同じ世代が終了し、同じtaskIdの担当本人も最新ターンを終了している。
- 親の受理と依頼の到達点を、担当の最終回答・実在する調査資料やcommit・該当PRで確認できる。
- 起動・相談・レビュー・返却・差し戻しに未解決の送達や進行中の作業がない。

PRなしの `running` は担当を残したまま[照合](#照合)に `research` または実装・検証までなら `implementation` を渡す。
`attempts` の `launched` を残し、`status` の理由に親・世代・taskId・担当ID・成果を記録して `worker_thread` を空にする。
状態を維持するときも同じ形式で記録し、古いOKは閉じる。
本人の新依頼があれば不在の申告を求めず、成果を決定メモに引き継ぎ、種類と到達点を更新して[再判定](plan.md#着手できるか判断する)する。
終了だけで次の依頼を承認しない。

## 予定と自律委任

`approval` で未使用の予定（`unused_plan`）と有効なOK（`approved`）を確認する。
[委任中と確認した項目](../SKILL.md#自律委任中の仕事を除く)だけ `exclude` に `delegated: true` を渡して両方を閉じる。
返事の解釈と個別の記録は呼び出し側が担う。

## 停止案件の引き継ぎ

`handoff` は台帳を変えず、`result.include` で掲載を判定する。
`uncertain` なら不明点を明示する。

- `request` は明示依頼 `explicit`、自動承認のみ `automatic`、取り消し `cancelled`、不明 `unknown`。
- `current` は停止 `blocked`、再開・進行中 `active`、復旧・完了 `resolved`、不明 `unknown`。
- `included_today` は今回の報告に既出かを示す真偽値。
- 掲載候補は次の担当 `actor` と操作 `action` を各1行で渡す。
  不明なら状態を確認する人と操作を示す。

## 起動

[確認・委任一覧の再取得](launch.md#起動の手順)後、`prepare_launch` に `checks_passed: true`、`autonomy_clear: true` と次の観測を渡す。

- `project_id` は確認5の結果、`display_name` は子Issueの題名か手動依頼の要約。
- `umbrella` は設定の親Issue（`owner/repo#番号`）、なければ空文字。
- `report` は本人の許可と実際の目標から作った[作業報告の初期値](../../task-session-launch/references/request.md)を渡す。
- 積み先も引き継ぎもなく、依存なしと確認した場合だけ `stackPullRequest: null` を渡す。
- 確認した積み先か引き継ぐPRがあれば、実装先のhead branchを `starting_branch` に渡す。
  `gh pr view <番号> --repo <owner>/<repo> --json headRefName` で取得する。
  引き継ぎは `handoff: true` も加える。

手動依頼の参照先がなければ[決定メモ](launch.md#決めたことのメモ)に依頼内容を残す。
`prepare_launch` が台帳と同名の `requests/<file>.json` に[起動依頼](../../task-session-launch/references/request.md)を保存する。
終了コード0かつ `result` が `prepared` のときだけ起動する。
CrewはprojectとtaskIdで起動を識別する。
履歴に移した担当と重なる新依頼では、生成された依頼の `taskId` だけに今回の `launch_requested` の日時（数字のみ）をハイフンで付け、未使用を確認する。
そのIDを起動・報告・照合で固定し、結果不明や拒否を別IDで再試行しない。

サンドボックス外での起動が拒否されたら、`launch_denied` の `facts.requested_at` に直前の `prepare_launch` の `now` を渡す。
同じ起動に `failed` とAppでの確認事項を記録し、`needs_decision` にする。
記録に失敗してもその回の起動・送信は再開しない。
