レビュー完了後、実際のworkerのスレッドIDを宛先に結果を返してください。
Codexのreviewerは`codex_app__send_message_to_thread`を使ってください。
Cursorのreviewerはホスト提供の`send_message_to_thread`を使ってください。
自律委任では指定された返却先の `threadId` と `reviewId` に `prompt` と `review` を加え、Cursorはホストの `autonomy_send`、それ以外は[自律委任の送信手順](reply-Cursor.md#自律委任の送信)に従い、保存したJSONを `harnexus autonomy send --request /absolute/file.json` に渡してください。
`reviewId` は登録済みの返却IDで、`review` には `base`・`head`・`verdict`・`findingIds`・`evidence` を含めてください。
`prompt` の先頭に $task-review-cycle を置き、対象SHA・判定・指摘・確認事項・検証結果を続けてください。
送信が受理されたか確認してください。
通常のローカルCodexのworkerは、返信が届かないときにこのレビューの最終回答を読みます。
送信が拒否された場合は再送せず、最終回答に対象のbase・headの完全なSHA、判定、指摘、確認事項、検証結果と未送信の理由を残してください。
自律委任では指定の返却手順に従ってください。
