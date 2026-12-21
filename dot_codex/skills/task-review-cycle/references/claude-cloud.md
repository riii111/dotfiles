# Claude CodeのCloud

同じVMのCodex CLIにCrew経由で依頼する。
Appのチャットと `state`・`wait_threads`・`read_thread` は使わない。

- workerAIは `Claude`、projectIdは省略し、checkoutはリポジトリ最上位の絶対パスにする。
- documentRefsはcheckout内の絶対パスかHTTPS URLとし、相対パスにはcheckoutを補う。
  GitHubのIssue・PR本文は取得して `.reviewctl/` に保存し、絶対パスを渡す。

`harnexus-crew review --request <JSON>` はバックグラウンドで実行し終了を待つ。
`status: completed` の `verdict`・`answer`・`base`・`head` を使う。
`verdict` がnullなら `answer` の判定行を読み、なければ判定保留とする。
照合した各回の判定を[記録](metrics.md)する。

- 再レビューはtaskId・workerAI・checkoutを変えず、PR作成後はprUrlを更新する。
  LGTM・修正必要なら修正をcommitしてから、判定保留なら不足資料を補い同じheadで再実行する。
- AppのReviewチャットから届いた本人の質問は本文をファイルに保存する。
  `harnexus-crew review --request <JSON> --ask <ファイル>` で同じ担当に渡し、`answer` をそのまま返す。
  質問では判定は変わらず、修正が必要ならcommitして再レビューする。
- `--recover discard` の案内は結果不明として停止・報告する。
  担当を確認後、本人が再送を決めた場合だけこのオプションを付ける。

`codex exec` を直接呼ばず、追加依頼もCrewを通す。
VM再作成で依頼・状態・会話を失ったら、依頼を作り直し、新しい担当が現在のbase先端から全体をレビューする。
