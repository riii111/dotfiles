# 環境別の作業と返却

## Cursor

ホストの `current_thread_id` で実際のIDを確認する。
通常は `send_message_to_thread` で返し、Appの承認と受理を確認する。
シェルがないためCLIでの検証やレビュー依頼を実行済みとせず、必要なら権限を広げずに依頼元へ相談する。

自律委任では元の許可と世代を守り、`autonomy_event` で直属の依頼元へ相談・完了を返す。
送信前に操作ごとのeventIdと入力を記録する。

- `not_sent` だけ同じ世代・宛先・eventId・入力で再試行できる。
- `pending`・`unknown` は再送せず受領記録で照合する。
  受理だけで相手のターンや作業の完了としない。
- 停止・世代違い・返却不能なら通常送信に切り替えず停止する。
- 子への委任・続行を明示された場合だけ元の許可内で `autonomy_delegate`・`autonomy_continue` を使う。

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
