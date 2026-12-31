# 自律委任の作業報告

本人が承認したHarnexusの手動・定時自律委任で使う。
正式な起動・相談・完了の返却は元の経路で行い、報告の保存や画面表示を送達・受理の代わりにしない。
相談・完了の連絡は[自律委任の送信手順](../../task-review-cycle/references/reply-Cursor.md#自律委任の送信)で親に返す。
対応するCrew・Harnexus・Deskが導入されている環境で使い、未対応や取得失敗を空の報告や完了と扱わない。
詳細な入出力と制約は [Crewの作業報告](https://github.com/riii111/harnexus-crew/blob/main/docs/work-reports.md) と [Deskの共通報告](https://github.com/riii111/harnexus-desk/blob/main/docs/common-report.md) を参照する。

## 登録と更新

1. 親は本人の許可と対象・実際の到達目標を確認し、担当ありの場合は[起動依頼](../../task-session-launch/references/request.md)の `report` に渡す。
   Crewは担当の紐付け確定後に登録する。
   登録失敗は起動成功と分けて扱い、担当を再起動しない。
   `reportRegistration.status` が `unconfirmed` の場合、保存済み報告と起動記録を照合し、返された `input` の `eventId` と内容を維持して `harnexus-crew report-write --input FILE` で復旧する。
   `saved_inconsistent` は保存後の担当不整合を示すため、自動再送せず保存内容・起動記録・世代を調査する。
   `not_attempted`・`not_attempted_unbound` は登録済みとみなさず、起動記録と保存済み報告を照合する。
   登録の未実行が確定し担当の紐付けが確認できたら、親が起動依頼の `report` を使い、下記の初版の形式で新しい `eventId` により登録する。
   元の登録操作の結果が不明なら同じ入力を取り戻すまで情報不足を維持する。
   新たに対象PRが確定したら親が `expectedPullRequests` を更新する。
2. 担当は登録を待って既存の相談・完了を止めず、指定された返却経路で伝える。
   親は登録後にその報告を確認し、担当が進捗を記録できるようにする。
3. 担当は自分のスレッドから進捗、成果物、検証、停止理由、質問と次の担当を申告する。
   親だけのタスクは親が担当を `null` として登録し、`selfReport` に進捗を記録する。
   質問は表示用であり、Deskに表示しても送信されず、権限も付与されない。
4. 親と担当は `harnexus-crew report-patch --help` で差分更新への対応を確認する。
   対応版では `harnexus-crew report-patch --input FILE` に変更する欄だけを渡す。
   親・元の世代・タスク・担当と新しい `eventId` を指定する。
   配列やオブジェクトを指定すると欄全体が置き換わるため、残す要素も含める。
   担当の初回更新には `progress` と `claimed` を含める。
   入力ファイルと隣接する journal を保存する。
   結果が不明なら、同じ入力で同じコマンドを再実行して元の操作を照合する。
   確定した版の競合は、同じ入力ファイルの `eventId` だけを変更して `--retry` を使う。
   `--retry` の結果が不明なら、同じ入力で `--retry` を外して元の操作を照合する。
   保存後の担当不整合や照合不能は自動再送せず、保存内容・起動記録・世代を調べ、親へ伝える。
5. 差分更新に未対応のCrewでは、更新前に `harnexus autonomy report-list` に親と元の世代をJSONで渡して記録を取得する。
   対象の `taskId`・`workerThreadId` と起動記録を照合し、保存された数値の `revision` を `expectedRevision` に使う。
   自分の既存の記録から残す項目を含む `payload` を作り、`harnexus-crew report-write --input FILE` で更新する。
   別の更新には新しい `eventId` を使い、結果不明の操作は同じIDと内容を維持する。
   取得失敗・担当不一致・保存後の担当不整合は更新を止めて調べ、親へ伝える。

## 到達目標の根拠

- 調査では担当が `researchResult` に結論と根拠を記録する。
  親は目標に照らして独立に評価し、`researchAssessment` に目標・保存済みの結果全体・判定・理由を記録する。
- 実装では親が `implementationTarget` に対象リポジトリ・完全なcommit SHAと、あれば該当PRを記録する。
  担当は同じ対象とSHAを `implementation` に記録し、PRがあれば `pullRequests` と `heads` にも記録する。
- マージでは親が対象PRと各headを記録し、担当も同じ対象とheadを申告する。

項目の形式と各目標の照合条件はCrewの作業報告を参照する。
申告された根拠とCrewの確認理由・根拠を区別し、確認不能でも申告は残す。

架空の担当あり登録例（初版）は次のとおり。

```json
{
  "parentThreadId": "example-parent", "generation": "example-generation", "taskId": "R1",
  "eventId": "R1-register", "expectedRevision": 0, "workerThreadId": "example-worker",
  "payload": {
    "title": "Compare options", "goal": "Choose a migration path", "target": "research",
    "expectedPullRequests": []
  }
}
```

差分更新に対応したCrewでの担当による初回更新例。

```json
{
  "parentThreadId": "example-parent", "generation": "example-generation", "taskId": "R1",
  "eventId": "R1-progress-1", "workerThreadId": "example-worker",
  "changes": {"progress": "Comparing options", "claimed": "In progress"}
}
```

## 閲覧と判断

### 完了報告のリンク

1. 停止・期限切れの後も、今回の起動記録から親IDと世代を特定する。
   同じ親と世代の画面が応答すれば、再起動せずに既存の `[Deskで見る](URL)` を添えて終了する。
2. 本人の端末で `harnexus-desk report --parent PARENT --generation GENERATION` をバックグラウンドで起動する。
   Macでは `parent` と `generation` に照合した値を入れ、チャット終了後も使えるように起動する。
   保存先の指定がある場合は `--desk DESK` を付ける。

   ```sh
   log=$(mktemp -t desk-report)
   launchctl submit -l "local.harnexus.desk.$generation" -o "$log" -e "$log" -- \
     /usr/bin/env PATH="$PATH" harnexus-desk report --parent "$parent" --generation "$generation"
   echo "$log"
   ```

3. 初回の取得に時間がかかるため、出力を最大70秒待つ。
   標準出力（Macでは `$log`）のローカルURLを末尾のスラッシュまで使い、画面の応答を確認して `[Deskで見る](URL)` を添える。
   今回登録したジョブが起動に失敗したら、再試行を止めるために `launchctl remove "local.harnexus.desk.$generation"` を実行する。
   起動や確認に失敗したらリンクを省き、理由と確認できた結果を伝える。

### 照合と代替の報告

Deskを開けない場合や親が照合する必要がある場合は、`harnexus-crew reports --parent PARENT --generation GENERATION` で照会する。
Deskを開けない場合は、照会結果の目標・申告・確認結果・不足・質問・次の担当をチャットで伝える。
照会自体が失敗した場合は失敗を明示し、既存の返却内容から分かる範囲を伝える。

担当の完了申告とCrewの確認結果を分け、不足・対象PRの未確認・取得失敗を残す。
チャットでは情報不足を本人への質問や実際の起動拒否と区別し、質問の有無が不明なら質問なしと断定しない。
Draftの確認、統括役の最終受理、本人のマージ許可は別の判断とする。
