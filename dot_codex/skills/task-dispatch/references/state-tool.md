# 台帳の定型処理

lockの取得後、1項目ずつ`dispatch-state.py`を使う。
`yq`と`python3`が必要。
入力JSONは観測した事実だけで作り、台帳ファイルは指定されたものだけ更新する。
実行時刻は実行の都度、タイムゾーン付きの現在時刻を使う。

```sh
python3 ~/.codex/skills/task-dispatch/references/dispatch-state.py ~/agent-desk/items/<file>.yaml < <入力JSON>
```

入力は`{"operation":"操作名","now":"時刻","facts":{観測}}`。
結果はJSONの`result`に返る。
失敗した項目は処理を続けず、理由をその回の記録に載せる。
取得不能を`none`や`false`に置き換えない。
プログラムは外部を照会せず送信もしない。
台帳を書き換える操作は同じlockの下で行い、送信前の記録が成功した場合だけ送信する。

## 照合

`operation: reconcile`の`facts`に次を渡す。

- `issue`：`open`、`closed`、Issueのない手動項目は`none`。
- `pr`：`open`、`closed`、`merged`、PRがない場合は`none`。
- `discovered_pr`：PRが空の`running`・`needs_decision`だけ必須。
  Developmentのリンクと本文のclose対象から、Issue側と実装先の両方を探してURLを渡す。
  履歴に移した完了済みのPRは再登録せず、残作業の完了判定にも使わない。
  該当なしは空文字。
- `launch_state`：workerが空の`running`だけ `harnexus-crew state --request requests/<file>.json` で確認する。
  `workerThreadId` があれば `launched` と `worker_thread`、`pending` なら `pending`、両方なければ `absent`。
- `turn`：workerがいる`running`は `read_thread` で出力なしの最新1ターンを読み、idleだけで停止と判断しない。
  進行中は `active`、次の4種は `detail` も1行で渡し、ほかの最終回答は `stopped`。
  - `research`：調査の成果ファイルの実在を確認し、パスと実装へ進むかの判断を書く。
  - `question`：本人に必要な設計判断の問いを書く。
  - `implementation`：実装・検証・commitまでの依頼が完了したら、Draft PRの作成判断待ちと書く。
  - `notification`：メンション・レビュー依頼を避けて保留した通知条件とDraft PRの作成判断待ちを書く。
- `resumed`：PRなし・close済みの`needs_decision`にworkerがいれば、最後の判断待ち以降にターンが始まったかを `yes` / `no` で渡す。

優先する条件が確定すれば、それより後の観測は不要。
`result`は変更があれば`changed`、なければ`unchanged`、`stopped`なら続行候補にする。
予定作成時は[着手判定](plan.md#着手できるか判断する)の結果も記録する。

## 予定と自律委任

`operation: approval`は未使用の予定と有効なOKを`unused_plan`・`approved`で返す。
`operation: exclude`に`delegated: true`を渡すと、未使用の予定と有効なOKを自律委任を理由に閉じる。
委任一覧の取得・別名の照合・取得不能時の扱いは[自律委任中の仕事を除く](../SKILL.md#自律委任中の仕事を除く)に従う。
返事の解釈と、個別の予定・OKの記録はAIが行う。

## 停止案件の引き継ぎ

朝の報告で前日以前の停止案件を照合した後、`operation: handoff`を使う。
`facts`には次の観測を渡す。

- `request`：本人の明示依頼は`explicit`、自動承認だけなら`automatic`、取り消し済みなら`cancelled`、判断できなければ`unknown`。
- `current`：停止中は`blocked`、再開して進行中は`active`、復旧・完了済みは`resolved`、確認できなければ`unknown`。
- `included_today`：今回の起動・続行の報告に同じ項目があるかを真偽値で指定する。
- 掲載候補には`actor`と`action`を1行の文字列で渡す。
  状態が不明なら、その確認を担当する人と操作を渡す。

`result.include`が真なら表に載せる。
`uncertain`が真なら不明な点を明示する。
この操作は台帳を変更せず、本人の依頼や現在の状態の観測は行わない。

## 起動

起動の確認を通し、起動依頼を作り、自律委任の一覧を直前に取り直した後、`operation: prepare_launch`を使う。
`facts`には`checks_passed: true`、`autonomy_clear: true`、引き継ぎなら`handoff: true`を渡す。
終了コード0かつ`result`が`prepared`のときだけ[起動](launch.md#起動の手順)に進む。

## 続行

理由ごとに`reason`（`resume`か`stopped`）、`ref`（なければ空文字）、`max_continues`を渡す。
`turn`は`active`か`finished`、`last_kind`は`research`か`implementation`を指定する。
停止済みのturnには終了時刻`turn_ended_at`も渡す。
最後に伝えた種類は[既存workerへの続行](continue.md)の規則で確認する。

- `operation: preview_continue`は判定だけを返す。
  予定作成に使う。
- `operation: continue`は判定を返し、`no_progress`・`confirm_delivery`・`limit`では`detail`に渡した次の行動と`needs_decision`を記録する。
- `operation: prepare_continue`は`facts`に`eligible: true`、直前の確認による`autonomy_clear: true`、送る理由の配列`reasons`を渡す。
  終了コード0でも全要素が`send`でなければ記録されないため送信しない。
