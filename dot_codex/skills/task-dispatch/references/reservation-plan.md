# 予約予定の隔離確認

予約経路は隔離した試験だけに使う。
旧起動・旧続行との原子的な排他が接続されるまでは実運用で使わない。
既存の予定や承認を予約に変換せず、予約画面の選択を旧起動や旧続行へ渡さない。

## 固定予定

予定を作る側は、同一枠の候補と、確認済みの枠使用数を指定する。
`running` は稼働中、`usedNotRunning` は枠使用済みのうち稼働中と重複しない件数である。
不明な値を補完せず、隔離試験でも確認できなければ予定を作らない。
`planId` と `planRevision` は予定を識別する空でない文字列で、同じ予定版の候補を変えない。
候補の正規キーと `taskId` は台帳の対応を使い、`task`、`purpose`、`scope`、`targets` は提示する対象を明示する。
候補ごとの別名・対象・操作と枠は `harnexus-crew reservation-observe` から取得する。
取得失敗、候補の重複、枠の不一致は予定を保存しない。

```json
{
  "planId": "example-plan",
  "planRevision": "example-version",
  "slot": {"id": "example-slot", "expiresAt": "2030-01-01T08:00:00+09:00", "running": 1, "usedNotRunning": 0},
  "candidates": [
    {"key": "gh:org/repo#7", "taskId": "org/repo#7", "task": "案件7を調査する", "targets": ["research"], "purpose": "案件7を調査する", "scope": "調査のみ"}
  ]
}
```

```sh
python3 ~/.codex/skills/task-dispatch/references/reservation-plan.py <固定予定ファイル> < <入力JSON>
harnexus-desk reservation-connect <固定予定ファイル> <隔離した保存先>
```

保存先のファイルは新規作成し、同じパスを上書きしない。
`reservation-connect` は候補をCrewで再照合し、選択と操作を別途保存する。
固定予定ファイルと保存先は翌朝も残す。

## 翌朝の照会

固定した予定と同じ保存先を指定する。

```sh
harnexus-desk reservation-list <固定予定ファイル> <隔離した保存先>
```

一覧は固定選択済みの全件を含む。
`unknown`、予約IDや版が `null` の項目、一覧自体の取得失敗は未確認として残す。
予約IDが確認できる項目も、親・世代と対象を照合した報告だけに対応付ける。
通知・消費は行わず、状態が不明なまま再送や旧経路への再投入をしない。
一覧や固定予定を前日分の旧スレッドの後始末で削除・アーカイブしない。
