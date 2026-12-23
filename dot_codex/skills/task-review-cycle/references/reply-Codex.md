レビュー完了後、実際のworkerのスレッドIDを宛先に結果を返してください。
Codexのreviewerは`codex_app__send_message_to_thread`を使ってください。
Cursorのreviewerはホスト提供の`send_message_to_thread`を使ってください。
自律委任では指定された返却先の `threadId` と `reviewId` に `prompt` と `review` を加え、Cursorはホストの `autonomy_send`、それ以外は[自律委任の送信手順](reply-Cursor.md#自律委任の送信)に従い、保存したJSONを `harnexus autonomy send --request /absolute/file.json` に渡してください。
`reviewId` は登録済みの返却IDで、`review` には `base`・`head`・`verdict`・`findingIds`・`evidence` を含めてください。
既存のworkerへの返却は再レビューも含めて `model` と `thinking` を省略してください。
本人が指定した設定変更は返却と分けてください。
`prompt` の先頭に $task-review-cycle を置き、対象SHA・判定・指摘・確認事項・検証結果を続けてください。
送信の受理状況を確認し、受理後や結果が不明なときも再送しないでください。
受理後にworkerが起動できない場合に備え、最終回答にも宛先ID、受理状況とレビュー結果を残してください。
通常のローカルCodexのworkerは、返信が届かないときにこのレビューの最終回答を読みます。
送信が拒否された場合は再送せず、最終回答に対象のbase・headの完全なSHA、判定、指摘、確認事項、検証結果と未送信の理由を残してください。
自律委任では指定の返却手順に従ってください。
