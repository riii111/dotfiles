# 日程とスレッドの管理

## 前日以前の後始末

朝の報告前に次を行う。

1. 前日以前の `days/<日付>.yaml` の `plan_task` は `automation_update` で削除する。
   `plan_thread` は `immediate` の親と兼ねていなければ `set_thread_archived` でアーカイブする。
   兼任時は即時親の記録とともに残す。
   `launch_thread` に世代がある場合は `harnexus autonomy status <ID>` で照合し、同じ世代が稼働中ならアーカイブしない。
   停止・期限切れでも共通報告の参照にIDと世代を残す。
   世代不一致・取得不能・登録結果不明ならアーカイブせず調査する。
   `launch_keys` があり世代が空なら登録途中の可能性があるため、状態を照合するまでアーカイブしない。
   `launch_keys` のない旧形式の `launch_thread` は従来どおりアーカイブし、結果不明なら再試行前に状態を読む。
   `plan_task`・`plan_thread` と旧形式の `launch_thread` は、それぞれ削除・アーカイブの完了を確認したときだけIDを空にする。
   結果不明のIDは操作を繰り返す前に対象の状態を読む。
2. 追加分を含む未使用の `planned` をすべて `plan_cancelled`（`持ち越し`）で閉じる。
   OKのないまま早朝を過ぎた項目は次の予定に載せ直し、有効なOKは残して聞き直さない。

失敗は `runs/<日付>-maintenance.md` に操作・ID・理由を残す。
今日の予定作成や返事に影響し、本人の操作が必要な場合だけ朝の報告に対応を書く。

## 今日の予定登録

退勤予定の実行で `calendar.enabled` が真ならCalendarのプラグインで今日の予定を一度だけ読み、次の先頭から選ぶ。

1. 終日の不在（outOfOffice）なら `leave_at: off` とし、登録しない。
2. `calendar.leave_title` と同名の予定があれば開始時刻を退勤時刻にする。
3. 終業まで続く不在はその開始時刻を退勤時刻にする。
4. ほかは午前だけの不在も含め `leave_at` を空にし、返事を待つ。

無効ならCalendarを読まず、`schedule.plan_at` の1時間後を退勤時刻にする。
休み以外は退勤の1時間前（返事待ちなら `schedule.plan_at`）に[予定作成を登録](#scheduled-taskの扱い)する。
予定時刻を過ぎていれば10分後にする。
`days/<日付>.yaml` に記録して[退勤予定](digest.md#退勤予定)を返す。

```yaml
leave_at: "17:30"
plan_task: ""     # 予定作成のタスクID
plan_thread: ""   # 予定のスレッドID
picker_url: ""    # 今回表示した選択画面。予定を作り直すときは空に戻す
picker_confirmed: [] # 確定したキー。予定を作り直すときは空に戻す
launch_thread: "" # 早朝のスレッドID
launch_generation: "" # 定時親の登録世代
launch_keys: []   # この親に選んだ台帳キー
launch_started_at: "" # この実行での準備開始時刻
immediate: []     # 即時起動ごとの親・世代・対象・開始時刻
plan_reply: ""    # 同じ早朝分への返事の時刻
no_reply: false
amount: ""        # 量の指定
```

日付が変わっても次の退勤予定でファイルを作るまでは、各実行と返事でファイル名の日付が最新のものを使う。
予定作成時に `leave_at` が空なら `no_reply: true` を書いて予定を作る。
[承認](launch.md#返事がなかった日)は翌早朝に判断する。

### 退勤予定のスレッドへの返事

- 退勤時刻を受け取ったら同じ計算で予定作成を登録・変更し、`leave_at` と `plan_task` を書いて時刻を返す。
- 休みなら `leave_at: off` とし、登録済みの予定作成を取り消す。

### 報告のスレッドへの返事

- 本人がAppで確認した起動・送信結果やworkerの不在を台帳に反映し、状態変更を記録する。
  起動未承認なら[再判定の条件](plan.md#着手できるか判断する)に従い、再依頼は[決定メモ](launch.md#決めたことのメモ)に残す。
- 問いには台帳とGitHubから答える。
- 「相談した」・「担当を開いて」は[朝の報告画面](morning.md#報告スレッドへの返事)の保存内容を照合する。
- 調査後に実装へ進むなら[種類の指定](launch.md#okの受け取り方)に従い、進めないなら `next_action` に記す。

### Scheduled Taskの扱い

その場で `automation_update` を使う。
Claudeではこの操作と `set_thread_archived` に `mcp__codex_link__` を付ける。
別のClaudeスレッドからもIDで扱える。
使えなければ失敗を記録する。

- `plan_task` にIDがあれば登録済みの設定を読み、時刻だけ更新する。
- なければ `$task-dispatch 予定` を `kind: cron`、実行回数1回で登録する。
  Appの `list_projects` で `~/agent-desk/` のprojectIdを確認し、[登録設定](config.md#実行の時刻)を使う。
  Claudeの `runSettings` には `model` と `reasoningEffort` を渡す。
  同じ設定の `target` に `type: project` と `projectId`、`executionEnvironment` に `local` を指定する。
  確定したIDをすぐ書く。
  作成結果不明なら作り直さず `## そのほか` に書き、[次回照合](state-tool.md#結果不明の照合)に回す。
- 予定作成時にlockを取れなければ自身の時刻を10分後へ移して終了する。
  手動で予定を作った場合は当日の未実行の予約を取り消す。
  通常は翌朝の削除まで `plan_task` を残す。

### スレッドの扱い

`CODEX_THREAD_ID` を予定作成では時間切れでも `plan_thread`、早朝では[親の準備](launch.md#起動の手順)時に `launch_thread` に記す。
定時親のID・世代・対象は日付をまたいで保持する。
即時親を兼ねない予定と旧形式の早朝スレッドは翌朝の[後始末](#前日以前の後始末)でアーカイブする。
