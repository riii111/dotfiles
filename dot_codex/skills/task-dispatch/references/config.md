# config.yaml

作成・編集は本人だけが行う。
上限・時刻は例で、運用に合わせて本人が調整する。

```yaml
project:  # GitHub Project。省略可
  org: org
  number: 1
  priority_field: Priority  # 単一選択の定義順
  due_field: Due            # 期限が近い順
sources:
  - name: example-epic
    umbrella: org/repo#123  # 省略可
    query: >-
      repo:org/repo is:issue is:open assignee:@me
    add:                    # クエリ外から加えるIssue。省略可
      - org/repo#456
limits:
  max_waiting_reviews: 3
  max_continues: 2          # 同じ理由での続行上限
  max_questions_per_plan: 3 # 予定ごとの問いの上限
  run_minutes: 30           # 1回の制限時間
schedule:
  plan_at: "17:00"          # Calendar無効時と退勤時刻の返事待ち
calendar:
  enabled: false
  leave_title: 退勤
```

`query` は `gh search issues` にそのまま渡し、本人担当の検索結果から[未割当の子Issue](plan.md#候補を台帳に追加する)もたどる。
`add` は `<owner>/<repo>#<番号>` で指定する。
案件名と親Issueは[書き方](digest.md#書き方)、優先順は[予定作成](plan.md#明日の予定を作成する)に従う。
`max_waiting_reviews` は[新規起動の枠](launch.md#新規起動する件数)、`max_continues` は[続行](continue.md)に使う。

## 実行の時刻

本人が `~/agent-desk/` に次の3つのScheduled Taskを別スレッドで登録する。
`~/.config/harnexus/models.json` の `skills.dispatch.model` と `skills.dispatch.thinking` を使う。
設定変更時は登録済みの値も更新する。
起動は深夜帯（22時〜翌5時）の後、報告は作業が進む時間を空ける。

- 平日5:00 `$task-dispatch 起動`
- 平日8:00 `$task-dispatch 報告`
- 平日10:00 `$task-dispatch 退勤予定`

`$task-dispatch 予定` は本人が返事できる退勤1時間前を基本に[退勤予定の実行](schedule.md#今日の予定登録)が登録する。
手動再実行も同じ指示を使う。

## 試運転で確かめること

会社のMacで在席中に次を確認してから `calendar.enabled` を有効にし、無人の時刻へ移す。

- Calendarの退勤予定と不在（outOfOffice）を読める。
- 毎回新規スレッドで動き、返事で再開でき、自身をアーカイブできる。
- 実行中に `automation_update` でScheduled Taskを作成・更新・削除できる。
- 起動元以外からも続行を送れてworkerが進む。
- `auto_review` でサンドボックス外の `harnexus-crew` などが無人でも止まらない。
