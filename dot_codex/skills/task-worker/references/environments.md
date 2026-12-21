# 環境別の作業と返却

## Cursor

Cursorではホスト提供の`send_message_to_thread`を使い、Appの承認と送信の受理を確認する。
Cursorではホスト提供の`current_thread_id`で実際のスレッドIDを確認する。
現時点のCursorにはシェルがないため、CLIによるbranch作成・検証・レビュー依頼などを実行済みと扱わない。
必要な操作が利用できなければ依頼元に相談し、別経路で権限を広げない。

Cursorの自律委任では、起動時の元の許可・世代と直属の返却先を維持し、ホスト提供の`autonomy_event`で相談・完了を返す。
操作ごとにeventIdと入力を送信前に記録する。
`not_sent`だけ同じ世代・宛先・eventId・入力で再試行できる。
`pending`・`unknown`は受領記録で照合し、再送しない。
停止・世代違い・返却手段が使えない場合は通常送信に切り替えず停止する。
返却の受理だけで相手のturnや作業の完了と判断しない。
子への委任・続行を明示された場合は、ホスト提供の`autonomy_delegate`・`autonomy_continue`を元の許可に従って使う。

## Claude CodeのCloud

- セッションのcheckoutでbranchを作り、レビュー依頼のworker IDはCrewに任せる。
  VM回収に備え、Draft PR作成まではcommitごとに作業branchへpushする。
  作成後は[PRへの指摘対応](pr-feedback.md)に従い、本人のOK待ちの修正はpushしない。
- 独立レビューは [Claude CodeのCloud](../../task-review-cycle/SKILL.md#claude-codeのcloud) に従う。
- Draft作成時は `harnexus-crew name` の代わりに `subscribe_pr_activity` で購読し、Auto-fixは使わない。
  失敗・他の担当による監視中なら報告の冒頭に「PRは監視されていない」と書く。
- 統括役が `create_session` で起動した場合は、完了・停止・結果不明・指摘対応を `send_message` の `@parent` に返す。

## Codex Cloud

- セッションのcheckoutでbranchを作り、同じ配布先の [Codex Cloud](../../task-review-cycle/SKILL.md#codex-cloud) に従う。
  依頼JSON・Crewは使わず、初回直前のbase SHAを控え、毎回Gitで照合したbase/headを渡す。
- Draft作成後はURLをworkerチャットに残し、CIを確認する。
  登録済みなら[Macのpr-wake](../../task-orchestration/references/codex-cloud.md#pr監視)が監視し、通知には[PRへの指摘対応](pr-feedback.md)で応じる。
- commit SHAとレビュー結果をworkerチャットに残し、再開時にcheckoutとreviewerの状態を確かめる。
