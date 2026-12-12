レビュー完了後、実際のworkerのスレッドIDを宛先に結果を返してください。
Codexのreviewerは`codex_app__send_message_to_thread`を使ってください。
Cursorのreviewerはホスト提供の`send_message_to_thread`を使ってください。
自律委任では元の許可・世代と固定eventIdを使い、直属のworkerに返してください。
Cursorのreviewerはホスト提供の`autonomy_event`、それ以外は`harnexus autonomy event`を使ってください。
reviewerは登録された親を`parentThreadId`、workerを`threadId`に指定してください。
messageの先頭に $task-review-cycle を置き、対象SHA・判定・指摘・確認事項・検証結果を続けてください。
送信が受理されたことを確認したらreviewerのturnを終了してください。
