---
name: task-orchestration
description: |
  ユーザーの指示とタスク管理元を読み、開始可能なtaskを`$task-session-launch`へ渡す。
  最初のタスク開始や、後から状況を確認して再開するときに使う。
---

# Task Orchestration

`harnexus-crew environment`が`"host":"claude"`を返す場合は、先に末尾の「Claude CodeのCloud」を読む。

ローカルで統括役を新しく起動するときは、`~/.config/harnexus/models.json`の`skills.orchestration`のモデルと思考量を使う。
新規起動はユーザーのモデル指定を優先し、既存のチャットは現在のモデルを使う。
workerとreviewerの起動はtask-session-launchとtask-review-cycleの設定に従う。

開始時と再開時に、ユーザーが指定したタスク管理元を読む。
目的単位で明示的に委任された案件では[定時dispatchの対象外](references/goal-delegation.md#定時dispatchの対象外だと確かめる)だと確認してから、起動・続行へ進む。
新しい目的がIssue未満の粒度で届いた時や、証拠で計画を切り直す時は、[task-shaping](../task-shaping/SKILL.md)を直接読み、次の一片だけを起動に渡す。
ローカルのCodexで統括する場合は、起動可否を判断する前に各taskの[Codex Cloud workerの登録](references/codex-cloud.md)を確認する。
タスク管理元に記載された依存関係を確認する。
依存が満たされていて、互いに並行して進められるtaskをすべて開始対象にする。
依存先が未完了でも、依存先のPRに積めるtaskは開始対象にする。
開始対象ごとに、[PRの積み方](../task-session-launch/references/stacking.md)の基準で積むかどうかを決める。
積み先のPRがまだないtaskは、そのPRができるまで開始しない。
管理元にない合意や必要な依存成果・担当境界は参照文書へ記録する。
開始対象を選んだ同じturnで、タスクID・参照文書のパスとURL・許可された到達点を`$task-session-launch`へ渡す。
Codex Cloudに割り当てるtaskは登録手順へ進む。
中間報告で停止しない。

開始済みか完了済みかはタスク管理元、既存のCodex Task、GitHubのPRを見て判断する。
harnexus内のClaudeは、自分が起動したworkerを追う。
追うには`mcp__codex_link__wait_threads`・`read_thread`・`send_message_to_thread`を使う。
T3 Codeでは`t3_thread_wait`・`t3_thread_read`・`t3_thread_send`を使う。
進捗はwait_threadsの最新snapshotとcursorで追い、履歴が必要な場合だけread_threadで最新1turn・出力なしから読む。
不足する履歴や出力だけ追加取得する。
追加指示は最新の最終回答・明示エラー・履歴の進行に基づき、不足に限定する。
idleやtimeoutだけで停止と判断せず、worker/reviewerの結果受取方式を変更しない。
harnexus-crewの結果不明・モデル不一致は再送せず、ユーザーへ確認を求める。
merge通知の自動受信や親Taskの自動再開は扱わない。
目的単位の案件で証拠を受け取ったときは、[委任と成果の受け入れ](references/goal-delegation.md)に従う。

## Claude CodeのCloud

`harnexus-crew environment`が`"host":"claude"`を返す場合、このセッションのClaudeが統括役になる。
workerはtask-session-launchの「Claude CodeのCloud」で起動する。
開始済みかどうかは、既存のCodex Taskの代わりに`list_sessions`で確かめる。
workerの完了・停止・指摘対応の報告は、各workerからの`send_message`で受け取る。
この報告で統括役のturnが始まるため、「親Taskの自動再開は扱わない」は当てはまらない。
進捗は`get_session`の`status_bucket`と`list_events`で確かめる。
`status`は失敗したturnでも`idle`と読めるため、判断に使わない。
workerのtaskを完了または中止にしたら、`archive_session`でそのworkerのセッションを閉じる。
mcp__codex_link__のツールと、harnexus-crewのlaunch・state・resolveは使わない。
