# 既存workerへの続行

人の判断が不要な停止中のworkerだけに、OKなしで続行を送る。
[定時親の対象](state-tool.md#定時親の対象)は除き、元の親が正式な返却と差し戻しを扱う。
早朝は全理由、朝の報告は `stopped` だけを扱う。
予定作成では `preview_continue` が `send` の分だけ見込みに載せ、送信しない。

- `stopped`：`running` で最新ターンが人の判断を求めない最終回答で止まった。
  refは空文字。
- `resume`：`needs_decision` から `ready` に戻り `worker_thread` がある。
  refは再判定のきっかけのコメントID、Issue更新時刻か決定メモ追記時刻。
  前回の照合で戻った未送信分も同じrefで扱う。
- [PRあり](item.md#prのある項目)の `resume` は `review_ready` で、同じopen PRのworkerに限る。
  本人の引き継ぎ依頼が決定メモにあり、未取消・未送信なら追記時刻をrefにする。

[台帳処理](state-tool.md#続行)で履歴と上限を確認し、`wait` は持ち越す。
次の結果は `detail` を渡して判断待ちにする。

- `no_progress` は停止位置と送った内容
- `confirm_delivery` はAppでの確認事項
- `limit` は繰り返し止まった位置

## 送る内容

`$task-worker` から始め、理由・refと、あれば[決定メモ](launch.md#決めたことのメモ)の絶対パスを書く。
引き継ぎはPRのURLと残作業も含める。
回答の文面は写さず、workerがGitHubから読む。

- 台帳処理が返す `last_kind` と今の `kind` が違えば新しい到達点と、調査なら[調査手順](../../task-worker/references/research.md)の絶対パス、実装なら調査限定の解除を明記する。
- 実装は毎回[到達点](item.md#completion_target)と決定メモの通知条件を伝える。
  `進めてよい範囲: <到達点>` と `朝報の作業種別: <kind>` をそれぞれ1行に記し、`implementation` なら実装・検証・commitまででPRを作らないと明示する。
- [朝報用の結果](morning-result.md)の絶対パスを参照文書に含める。

## 送信

直前に[自律委任の一覧](../SKILL.md#自律委任中の仕事を除く)を取り直し、委任中を除く。
全理由を `prepare_continue` で記録し、終了コード0かつ全件 `send` のときだけ送る。
`codex_app__send_message_to_thread` の `threadId` に `worker_thread` を指定し、1通にまとめる。

受理を確認できなければ再送せず、`failed` と `needs_decision` を記録し、`next_action` に[次回の照合対象](state-tool.md#結果不明の照合)を書く。
`resume`・`stopped` とも後から受理を確認した場合も含め、送達以外の判断待ちは維持する。
ほかはopen PRがあれば `review_ready`、なければ `running` に戻し、変更を `status` に記録して最新ターンを照合する。
