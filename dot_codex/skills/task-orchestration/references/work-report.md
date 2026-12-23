# 手動の自律委任の作業報告

本人が承認したHarnexusの手動自律委任で使う。
正式な起動・相談・完了の返却は元の経路で行い、報告の保存や画面表示を送達・受理の代わりにしない。
対応するCrew・Harnexus・Deskが導入されている環境で使い、未対応や取得失敗を空の報告や完了と扱わない。
詳細な入出力と制約は [Crewの作業報告](https://github.com/riii111/harnexus-crew/blob/main/docs/work-reports.md) と [Deskの共通報告](https://github.com/riii111/harnexus-desk/blob/main/docs/common-report.md) を参照する。

## 登録と更新

1. 親は本人の許可と対象・実際の到達目標を確認する。
   担当ありの場合は正式な起動と担当の紐付けを確認した後、親自身のスレッドから `harnexus-crew report-write --input FILE` でタスクを登録する。
   `target` は実際の目標であり、起動時の許可上限から推測しない。
   既知の対象PRを `expectedPullRequests` に記録し、新たに確定したら親が一覧を更新する。
   登録済みの目標・到達点と担当は変更できない。
2. 登録が済むまでは担当は書き込めない。
   担当は登録を待って既存の相談・完了を止めず、指定された返却経路で伝える。
   親は登録後にその報告を確認し、担当が進捗を記録できるようにする。
3. 担当は親・世代・タスク・担当を照合し、自分のスレッドから同じコマンドで進捗、成果物、検証、停止理由、質問と次の担当を申告する。
   親だけのタスクは担当を `null` とし、親が `selfReport` に進捗を記録する。
   質問は表示用であり、送信や権限付与ではない。
4. 返された `revision` を次の `expectedRevision` に使い、別の更新には新しい `eventId` を使う。
   結果不明の同一操作は、同じIDと内容で再試行する。
   版の競合は保存済み報告を読み、親と担当の最新情報を照合してから新しい更新を作る。
   保存後に担当の不整合を検出した場合は自動再送せず、保存内容・起動記録・世代を調べる。
   未対応・保存失敗・照合不能は親へ既存の経路で伝え、正常に記録できたとみなさない。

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

親は `harnexus-crew reports --parent PARENT --generation GENERATION` で共通報告を照会する。
`harnexus-desk report --parent PARENT --generation GENERATION --desk DESK` が出力するURLで閲覧する。
Deskを開けない場合は、同じ照会結果の目標・申告・確認結果・不足・質問・次の担当をチャットで伝える。
照会自体が失敗した場合は失敗を明示し、既存の返却内容から分かる範囲を伝える。

担当の完了申告とCrewの確認結果を分け、不足・対象PRの未確認・取得失敗を残す。
Draftの確認、統括役の最終受理、本人のマージ許可は別の判断とする。
