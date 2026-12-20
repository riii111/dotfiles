# レビューとPR headの記録

`review-metrics`は、各回の判定とPR headの観測を`$XDG_STATE_HOME/review-metrics/`に保存する。
`XDG_STATE_HOME`が未設定なら`~/.local/state/review-metrics/`を使う。
記録は端末ごとに独立し、削除や別端末への移動では自動的に引き継がれない。

判定の送信者・base・headを照合した後、各回について次のJSONを標準入力に渡す。
`task`はレビュー依頼と同じ管理元の識別子、`reviewer`は照合済みのレビュー担当、`source`は判定の根拠へ戻るための識別子とする。
`manager`はレビュー依頼の`documentRefs`先頭にあるタスク管理元のパスかURLとし、同じタスクでは常に同じ表記を使う。
`verdict`は`lgtm`、`changes`、`pending`のいずれか。
時刻は実行時に記録される。
過去の記録を復元するときは、根拠がある場合に限り`at`にUnix時刻のミリ秒を指定する。

```sh
review-metrics record <<'JSON'
{"repo":"owner/repo","manager":"https://github.com/owner/repo/issues/308","task":"308","reviewer":"reviewer-thread-id","source":"review-result-reference","base":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","head":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","verdict":"lgtm"}
JSON
```

PR作成後、head更新後、マージ直前に`gh-loupe pr overview`でPRのheadを取得し、次のJSONでその観測を保存する。
`source`はheadの取得元を示す。
`history`は対象タスクの判定を初回から漏れなく記録できた場合だけ`complete`、それ以外は`partial`にする。
PR作成前のレビューも同じ`repo`・`manager`・`task`で対応付く。

```sh
review-metrics capture <<'JSON'
{"repo":"owner/repo","manager":"https://github.com/owner/repo/issues/308","task":"308","pr":"https://github.com/owner/repo/pull/1","head":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","source":"gh-loupe pr overview","history":"complete"}
JSON
```

出力の`afterFirstPass`は初回LGTMから観測headまで、`afterLastPass`は最後のLGTMから観測headまでの到達可能なコミットを示す。
`afterFirstObservedPass`と`afterLastObservedPass`は記録にある最初と最後のLGTMを基点にするため、履歴が部分的でも比較できる。
`known`で空の`commits`は変更なし。
`missing_review`は通過記録なし、`incomplete_history`は履歴不足または同時刻の判定、`not_ancestor_or_missing`はrebaseなどで祖先関係を確認できない状態を示す。
比較には対象リポジトリのGitオブジェクトが必要で、欠測を変更なしとは扱わない。
記録は観測時点のheadであり、後からの更新や実際のマージ時点との一致は別途確認する。
コマンドがない環境では利用可能になるまで記録を欠測として扱い、判定とheadの根拠を完了報告に残す。
