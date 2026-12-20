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
  Issue側と実装先を調べ、履歴に移したPRを除いたURL。
  見つからなければ空文字。
- `launch_state`：workerが空の`running`だけ必須。
  `launched`、`pending`、`absent`。
  `launched`には`worker_thread`も渡す。
- `turn`：workerのある`running`だけ必須。
  進行中は`active`、確認済みの調査結果は`research`、人への問いは`question`、実装までの完了は`implementation`、通知条件で保留は`notification`、その他の最終回答は`stopped`。
- `detail`：`research`・`question`・`implementation`・`notification`では、遷移表に従って書く1行の問いまたは次の行動。
- `resumed`：PRがないかclose済みの`needs_decision`にworkerがある場合、再開済みなら`yes`、そうでなければ`no`。

優先する条件が確定すれば、それより後の観測は不要。
`result`は変更があれば`changed`、なければ`unchanged`、`stopped`なら続行候補にする。
着手可否の判定はこれまでどおりAIが行い、予定作成時の判定結果を記録する。
workerの回答の解釈、調査ファイルの存在確認、PRの探索と過去の引き継ぎの照合もAIが行う。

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
未使用の予定・有効なOK・状態・workerの有無を再確認し、`launch_requested`を記録する。
終了状態0かつ`result`が`prepared`のときだけ起動し、結果を従来の手順で記録する。
同じ予定を再処理すると終了状態1となり、起動しない。

## 続行

理由ごとに、`reason`（`resume`または`stopped`）、`ref`（ないときは空文字）、`turn`（`active`または`finished`）、`max_continues`、`last_kind`（`research`または`implementation`）を渡す。
停止済みのturnには終了時刻`turn_ended_at`も渡す。
最後に伝えた種類は[既存workerへの続行](continue.md)の規則で確認する。

- `operation: preview_continue`は判定だけを返す。
  予定作成に使う。
- `operation: continue`は判定を返し、`no_progress`・`confirm_delivery`・`limit`では`detail`に渡した次の行動と`needs_decision`を記録する。
- `operation: prepare_continue`は`facts`に`eligible: true`、直前の確認による`autonomy_clear: true`、送る理由の配列`reasons`を渡す。
  全理由が`send`ならまとめて送信前に記録する。
  1つでも異なれば記録しない。

結果`wait`は持ち越し、`send`は送信可能、残りの3種類は送らず確認待ちにする。
`prepare_continue`は重複時も終了状態0で判定の配列を返すため、全要素が`send`のときだけ送信する。
送信対象かどうかの判断、自律委任一覧の再取得、送信と結果不明時の記録は従来の手順に従う。
