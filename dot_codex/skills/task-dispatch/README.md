# Task Dispatchのファイル構成

[実行手順](SKILL.md)を開き、[設定と実行時刻](references/config.md)を確認する。

## 作業データ

設定と実行結果はGit管理外の `~/agent-desk/` に置く。

```text
~/agent-desk/
├── config.yaml                   # 発見元・上限・Calendar
├── items/<file>.yaml             # 1件ごとの台帳
├── requests/<file>.json          # 台帳と同じ名前の起動依頼
├── days/<日付>.yaml              # 退勤予定・タスクとスレッドのID
├── decisions/<itemのファイル名>.md # 本人の判断
├── runs/
│   ├── <日付>-plan.md            # 明日の予定
│   ├── <日付>-picker.json        # 選択画面の候補
│   ├── <日付>-report.md          # 朝の報告
│   └── <日付>-maintenance.md     # 後始末の失敗
└── .lock/started_at              # 実行の重複を防ぐlockと開始時刻
```
