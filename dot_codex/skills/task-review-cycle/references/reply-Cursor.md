# Cursorでのレビューと返却

通常の依頼では、reviewerは実際の依頼元を受信メタデータと照合し、固定されたbase・headと判定を返す。
依頼元がCursorの場合も、reviewer自身の実行環境で使える送信手段を選び、宛先を実際のworkerのスレッドIDにする。
Codexのreviewerは`codex_app__send_message_to_thread`を使う。
Cursorのreviewerはホスト提供の`send_message_to_thread`を使い、Appの承認と送信の受理を確認する。

自律委任では下記の送信手順に従い、指定された返却先の `threadId` と `reviewId` に `prompt` と `review` を加える。
`review` には `base`・`head`・`verdict`・`findingIds`・`evidence` を含める。

workerは結果の送信元とbase・headを依頼と照合し、現在のHEADが固定headと一致することも確かめる。
照合できなければ結果を採用しない。
停止・結果不明時は元の許可が定める経路で親に報告する。
Cursorには現時点でシェルがないため、Gitや`harnexus-crew`の実行を前提にしない。
reviewerが固定版を確かめられない場合は判定を保留し、依頼元に伝える。

## 自律委任の送信

workerは `threadId` と `prompt`、reviewerは指定された `threadId`・`reviewId` と `prompt`・`review` を送る。
Cursorはホストの `autonomy_send`、それ以外はJSONを本人所有・権限0600・128 KiB以下の `.json` ファイルに保存し、絶対パスで `harnexus autonomy send --request /absolute/file.json` に渡す。
送信者・委任関係・有効な世代・方向・レビュー登録と重複はホストが照合する。
再試行は同じファイルと内容を使い、送達不明なら再送せず履歴で照合する。
停止・世代違い・返却不能なら通常送信に切り替えず停止する。
