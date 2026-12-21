# 既存workerへの続行

人の判断を待たずに続行できるworkerを対象とし、OKは不要とする。
[PRのある項目](item.md#prのある項目)は、下表の既存PRの引き継ぎに限って続行する。

| 理由    | 条件                                                                                                                                              | ref                                                                           |
| ------- | ------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| resume  | 既存PRの引き継ぎ。`review_ready`で本人の引き継ぎ依頼が決定メモにあり、取り消されておらず未送信で、同じPRがopenかつそのPRの`worker_thread`が停止中 | 決定メモに依頼を追記した時刻                                                  |
| stopped | `running`で、worker_threadの最新turnが人の判断を求めない最終回答で止まっている（CIの失敗での停止など）                                            | なし                                                                          |
| resume  | `needs_decision`から再判定で`ready`になり、`worker_thread`に値がある（[起動の確認](launch.md#起動の確認)の1）                                     | 再判定のきっかけにしたコメントのID、Issueの更新時刻、またはメモに追記した時刻 |

早朝は前回の照合で`ready`に戻った未送信の`resume`も同じrefで拾う。
朝の報告では`stopped`だけを対象とし、予定作成では`preview_continue`の`send`だけを見込みに載せ、送信しない。

履歴・上限の判定と送信前の記録は[台帳の定型処理](state-tool.md#続行)に任せる。
`wait`は持ち越す。
`no_progress`は止まった位置と送った内容、`confirm_delivery`はAppでの確認事項、`limit`は繰り返し止まった位置を`detail`に渡して判断待ちにする。

送信直前に[自律委任の一覧](../SKILL.md#自律委任中の仕事を除く)を取り直し、委任中の項目は外す。
同じ項目の全理由を`prepare_continue`で記録し、終了コード0かつ全要素が`send`のときだけ送る。
`codex_app__send_message_to_thread`の`threadId`に`worker_thread`を指定し、1通にまとめる。
送信が受理されたことを確かめられなければ（エラー・タイムアウトを含む）再送しない。
`failed`を記録して`needs_decision`にし、Appで送信の有無を確かめる内容を`next_action`に書く。

既存PRの`resume`にはPRのURLと残作業を含め、送信後も`review_ready`を維持する。
PRのない項目に`resume`を送ったら`running`にし、`status`を記録する。
messageの先頭に`$task-worker`を置き、理由・refを自分の言葉で書く。
[決めたことのメモ](launch.md#決めたことのメモ)があれば、その絶対パスも書く。
最後に伝えた種類が今の `kind` と違う場合は、今の種類の到達点も書く。
最後に伝えた種類は、最後の`launched`以降で、直後に送信の`failed`がない最新の`種類=`を使う。
なければ`requests/<file>.json`の`documentRefs`に調査の進め方があれば調査、それ以外は実装とする。
調査になった項目には[調査の進め方](../../task-worker/references/research.md)の絶対パス、実装になった項目には調査限定を解除する旨を書く。
実装の続行では毎回、台帳の`completion_target`（省略時は`draft_pr`）と決定メモの通知条件を伝える。
`implementation`なら実装・検証・commitまでで止め、PRを作らないことを明示する。
回答の文面は転記せず、workerがGitHubから読む。
