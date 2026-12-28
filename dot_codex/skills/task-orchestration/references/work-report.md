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
3. 担当は親・世代・タスク・担当を照合し、自分のスレッドから `harnexus-crew report-write --input FILE` で進捗、成果物、検証、停止理由、質問と次の担当を申告する。
   親だけのタスクは親が同じコマンドで担当を `null` として登録し、`selfReport` に進捗を記録する。
   質問は表示用であり、Deskに表示しても送信されず、権限も付与されない。
4. 親と担当が更新する前に、`harnexus autonomy report-list` に親と元の世代をJSONで渡して保存済みの記録を取得する。
   例えば標準入力は `{"parentThreadId":"example-parent","generation":"example-generation"}` とする。
   対象の `taskId`・`workerThreadId` と起動記録を照合し、保存された数値の `revision` を `expectedRevision` に使う。
   Deskの既読用の版は書き込みに使えない。
   取得できない場合や担当が一致しない場合は更新を止め、親へ相談する。
   別の更新には新しい `eventId` を使う。
   結果不明の同一操作は、同じIDと内容で再試行する。
   版の競合は記録を再取得し、親と担当の最新情報を照合してから新しいIDで更新を作る。
   自分の既存の記録を確認し、残す項目を更新後の `payload` に含める。
   保存後に担当の不整合を検出した場合は更新を止め、自動再送せず保存内容・起動記録・世代を調べる。
   未対応・保存失敗・照合不能は親へ既存の経路で伝え、正常に記録できたとみなさない。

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

登録が `revision: 1` を返した場合の担当による更新例。

```json
{
  "parentThreadId": "example-parent", "generation": "example-generation", "taskId": "R1",
  "eventId": "R1-progress-1", "expectedRevision": 1, "workerThreadId": "example-worker",
  "payload": {
    "progress": "Comparing options", "artifacts": [], "validation": [],
    "blocker": "", "nextActor": "worker", "claimed": "In progress", "complete": false,
    "questions": [], "pullRequests": [], "heads": {}
  }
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
