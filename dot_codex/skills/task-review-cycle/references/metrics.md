# レビューとPR headの記録

## レビュー判定と指摘

自律委任では `harnexus-crew state --request <依頼JSON>` で依頼単位の方式を確認する。
`reviewProtocol: 1` の依頼は、返却イベントとともにホストへ判定が保存される。
同じstateの `parentThreadId`・`autonomyGeneration`・`autonomyReturnEventId` を、ホストの `review-status` に次の形式で渡して照会する。

```json
{"parentThreadId":"<親ID>","generation":"<世代>","eventId":"<autonomyReturnEventId>"}
```

このJSONを `harnexus autonomy review-status` の標準入力に渡す。
返却の送信元・依頼回・親世代・担当・base・headと送達をstateおよび現在のHEADと照合し、保存された判定と指摘IDを確認する。
この依頼ではWorkerによる `review-metrics record` の二重記録は不要。
登録・照会の失敗、結果不明、未送達、記録不足、世代やIDの不一致は未確認とし、旧方式の合格を使わない。
同じSHAでも再依頼は新しい依頼回として扱い、前回の合格を使わない。

Crewで依頼したローカルレビューでは、各指摘の採否・解決状況を判定と別に、`harnexus-crew review-record --help` に従いサンドボックス外で記録する。
新方式では `state --request` にある元の依頼の `autonomyReturnEventId` を `--review-event` に指定し、変更ごとに新しい `--event` を使う。
同一操作の再試行は同じIDと内容を使い、元の指摘ID・base・headを維持する。
再レビュー前に未判断の指摘も `unknown` で記録する。
新方式では指摘があれば記録を済ませ、指摘の有無にかかわらず `harnexus-crew review-status --task-id <依頼のtaskId> --worker <WorkerのスレッドID> --head <完全なSHA>` で採否・解決を含む合否を確認する。
指摘の記録が欠けると未確認になるため、記録してから再照合する。

旧依頼・通常委任・Cloudは従来どおり、各回の送信元と対象版を照合した後に `review-metrics record` を実行する。
Codex Cloudでは指摘とその対応もworkerチャットに残し、Crewの記録コマンドは使わない。
新たな自律レビューでホストの機能不足により送信前に拒否されたら、旧方式へ切り替えず、未送信と不足する機能・実行環境の修正が必要なことを依頼元に伝える。
本人の許可が不足する場合はその旨を区別して伝える。
送達が不明な場合は別経路で送り直さず、依頼元に状況を報告する。

## 計測とPR head

`review-metrics` の標準入力にJSONを渡す。
共通項目は次の通り。

- `repo`（`owner/repo`）、`manager`（documentRefs先頭のパスかURL）、`task`（管理元でのID）はPR作成前から同じ表記で固定する。
- `head` は対象の完全なSHA、`source` は判定やheadの確認元。
- 時刻は自動記録に任せる。
  根拠のある過去の観測を復元するときだけ `at` にUnix時刻のミリ秒を指定する。

旧方式の `review-metrics record` には共通項目と次を渡す。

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
