# Cursorでのレビューと返却

通常の依頼では、reviewerは実際の依頼元を受信メタデータと照合し、固定されたbase・headと判定を返す。
依頼元がCursorの場合も、reviewer自身の実行環境で使える送信手段を選び、宛先を実際のworkerのスレッドIDにする。
Codexのreviewerは`codex_app__send_message_to_thread`を使う。
Cursorのreviewerはホスト提供の`send_message_to_thread`を使い、Appの承認と送信の受理を確認する。

自律委任では下記の送信手順に従い、reviewerは登録された親を`parentThreadId`、起動元のworkerを`threadId`に指定する。
Cursorのreviewerはホスト提供の`autonomy_event`を使う。
それ以外のreviewerは`harnexus autonomy event`を使う。

workerは結果の送信元とbase・headを依頼と照合し、現在のHEADが固定headと一致することも確かめる。
照合できなければ結果を採用しない。
停止・結果不明時は元の許可が定める経路で親に報告する。
Cursorには現時点でシェルがないため、Gitや`harnexus-crew`の実行を前提にしない。
reviewerが固定版を確かめられない場合は判定を保留し、依頼元に伝える。

## 自律委任の送信

workerもreviewerも起動時の許可・世代で直属の依頼元に返す。
操作ごとのeventIdと入力を送信前に記録する。
`not_sent` だけ同じ世代・宛先・eventId・入力で再試行できる。
`pending`・`unknown` は受領記録で照合し、再送しない。
停止・世代違い・返却不能なら通常送信に切り替えず停止する。
