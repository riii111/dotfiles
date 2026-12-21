# レビューとPR headの記録

`review-metrics` の標準入力にJSONを渡す。
共通項目は次の通り。

- `repo`（`owner/repo`）、`manager`（documentRefs先頭のパスかURL）、`task`（管理元でのID）はPR作成前から同じ表記で固定する。
- `head` は対象の完全なSHA、`source` は判定やheadの確認元。
- 時刻は自動記録に任せる。
  根拠のある過去の観測を復元するときだけ `at` にUnix時刻のミリ秒を指定する。

各回の送信元と対象版を照合したら `review-metrics record` に共通項目と次を渡す。

- `reviewer` は照合した担当、`base` は完全な基点SHA
- `verdict` は `lgtm`・`changes`・`pending` のいずれか

PR作成後・head更新後・マージ直前は `gh-loupe pr overview` でheadを読み、`review-metrics capture` に共通項目と次を渡す。
レビュー時のheadと違ってもPRで観測したheadを記録する。

- `pr` はGitHubのPR URL
- `history` は初回から全判定を記録できた場合だけ `complete`、ほかは `partial`

## 読み方

`afterFirstPass`・`afterLastPass` は初回・最終LGTMから観測headまでの到達可能なcommitを示す。
履歴が部分的でも `afterFirstObservedPass`・`afterLastObservedPass` で記録内の合格から比較できる。

- `known` で `commits` が空なら変更なし。
- `missing_review` は通過記録なし、`incomplete_history` は履歴不足か同時刻の判定。
- `not_ancestor_or_missing` は祖先関係を確認できない。
  比較には対象のGitオブジェクトが必要。

観測後の更新やマージ時点のheadは別途確かめる。
記録は端末ごとに独立し、欠測を変更なしとしない。
コマンドがなければ欠測とし、判定とheadの根拠を完了報告に残す。
