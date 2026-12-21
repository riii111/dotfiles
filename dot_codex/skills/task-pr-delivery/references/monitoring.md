# 通知と後続条件の操作

この手順はローカルのharnexus、対応版のharnexus-crewとpr-wakeを使う。
導入時は既存のmanifest・stateとworkerへの配送を保持し、許可の範囲でwatchを再起動して通知を確認した後、この手順を使う。
未導入・旧版・旧watchの残存中や登録できない場合は通知と予約の成功を推測せず、不足を報告する。
通知欠落に備え、既存の30分heartbeatでGitHub、担当PR、未完条件、配送・着手・停止を照合する。
再開時は許可と元の世代、記録、GitHubの現状を照合し、未処理分だけ進める。

## 通知

対象PRを担当workerの既存の監視に紐づける。
本人がObserver inboxを有効にし、`harnexus observer register pr-wake`で登録済みであることを確かめる。
元の委任と対象範囲がこの通知元を許可する場合だけ、統括スレッドで確認した元の世代に`observer:pr-wake`をbindする。
準備や再起動の許可がない場合は通知を未設定として定期照合する。

```sh
printf '%s\n' '{"generation":"<元の世代>","sourceThreadId":"observer:pr-wake"}' | harnexus autonomy bind
```

統括スレッドで各先行PRを登録し、状態を確かめる。

```sh
pr-wake watch merge-watch <PRのURL> --generation <元の世代>
pr-wake watch merge-status
```

`waiting`は監視中、`sent`は通知の受付、`rejected`は拒否、`sending`は送達不明を表す。
送達不明なら再送せず履歴と実スレッドを照合する。
追跡終了時は同じ統括スレッドと元の世代で対象だけを解除する。

```sh
pr-wake watch merge-unwatch <PRのURL> --generation <元の世代>
```

## 後続条件

通知とheartbeatのどちらでも、GitHubから先行PRのマージ確定、マージコミット、後続PRの現行headを取得する。
close、キューへの追加、通知の受付だけではマージとしない。
統括役のmanifestとstateを使い、後続条件を一意に予約してから担当へ依頼する。
manifestの対象taskに、実際のworker、確定済み後続PRと、先行・後続PRを持つ一意な条件IDを登録する。
条件は`tasks[taskId].deliveryConditions`に加える。

```json
[{"id":"<条件ID>","upstream":"<先行PRのURL>","downstream":"<後続PRのURL>"}]
```

登録済みのworkerと起動記録を確認する。
予約入力には以下をJSONとして保存し、`eventId`と内容を再試行時も維持する。

```json
{"eventId":"<操作ID>","taskId":"<タスクID>","conditionId":"<条件ID>","upstream":"<先行PRのURL>","mergeState":"MERGED","mergeCommit":"<マージコミットSHA>","mergeEvidence":"<マージの根拠>","downstream":"<後続PRのURL>","head":"<後続head SHA>"}
```

```sh
harnexus-crew monitor reserve-delivery --manifest <manifest> --state <state> --input <予約JSON>
harnexus-crew monitor list-deliveries --manifest <manifest> --state <state>
```

予約結果の`id`を控える。
新規送信に進めるのは`recorded: true`の場合だけで、`false`は既存予約の再確認である。
現行headとの一致を見るときは、正規化した後続PRのURLをキー、GitHubの現行headを値とするJSONを用意する。
そのファイルを`list-deliveries`の`--input`へ渡し、`matchesHead`を確認する。
省略時の`null`は一致が未確認である。
重複通知・再開・予約直後の停止・送達不明では記録、履歴と実スレッドを照合し、未送信と確認するまで送らない。
送信直前に元の世代と対象headを再確認し、既存の自律委任の経路で依頼する。
着手、停止、リモート反映と受理の状態を確認し、head変更時は旧版の根拠を失効させる。
計画から外した条件は再予約しない。
履歴の照合は残し、依存先を再判定する。
状態ごとに別の`eventId`と以下のJSONを保存する。
`previousEventId`は一覧で確認した条件の直前の記録を指定し、競合時は一覧と根拠を取り直す。
再試行には同じIDと内容を使う。

```json
{"id":"<予約ID>","eventId":"<操作ID>","previousEventId":"<直前の操作ID>","action":"<状態>","head":"<対象head SHA>","observedHead":"<GitHubで照合した現行head SHA>","evidence":"<根拠>"}
```

```sh
harnexus-crew monitor record-delivery --manifest <manifest> --state <state> --input <状態のJSON>
```

`delivery_unknown`、`not_sent`、`started`、`stopped`、`applied`、`accepted`を区別する。
`reserved`への復帰、`started`、`applied`、`accepted`にはGitHubで確認した現行headを`observedHead`に渡す。
確実に未送信と判明した場合は`not_sent`を記録し、再送前に`reserved`へ戻す。
休止中に担当がAで着手してBへpushした場合、着手履歴とGitHubの現行head Bを照合する。
確認できたら`started`に`head: A`、`observedHead: B`、追加の`recovery: true`と着手の根拠を渡す。
続けてpushを確認し`applied`を記録する。
根拠が不足する場合は未確認のまま担当に照会する。
通常のpushと復旧のどちらも`applied`には追加の`sourceHead`に着手時の版、`head`と`observedHead`にGitHubで確認した反映後の版を渡す。
`evidence`には担当のpushと確認の根拠を渡す。

実際に停止していない担当について、版を切り替えるために停止を記録しない。
`applied`はリモート反映の証拠、`accepted`は直前の反映後の版について統括役が完了条件と証拠を照合した判断に使う。
版が変われば旧版の承認・レビュー・CIを新版の根拠に使わない。
予約を確保できない場合は後続起動を保留し、先行の反映確認など独立作業を続ける。
