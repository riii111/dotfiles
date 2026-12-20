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
目的単位で明示的に委任された案件は、[目的を任された案件の進め方](references/goal-delegation.md)に従う。
新しい目的がIssue未満の粒度で届いた時や、証拠で計画を切り直す時は、[task-shaping](../task-shaping/SKILL.md)を直接読み、次の一片だけを起動に渡す。
ローカルのCodexで統括する場合は、起動可否を判断する前に各taskの[Codex Cloud workerの登録](references/codex-cloud.md)を確認する。
タスク管理元に記載された依存関係を確認する。
依存が満たされていて、互いに並行して進められるtaskをすべて開始対象にする。
同じ関数の契約、設定項目、テスト準備を変更する組は、先行候補と待ち解除条件を依頼メモに記す。
独立した調査・実装・局所試験は並行し、具体的な競合があれば後続の最終取り込みと独立レビューを先行統合後に寄せる。
先行が保留・中止になった場合は順序を再判定する。
ファイル名の一致やbaseの進行だけでは待たせない。
依存先が未完了でも、依存先のPRに積めるtaskは開始対象にする。
開始対象ごとに、[PRの積み方](../task-session-launch/references/stacking.md)の基準で積むかどうかを決める。
積み先のPRがまだないtaskは、そのPRができるまで開始しない。
管理元にない合意や必要な依存成果・担当境界は参照文書へ記録する。
開始対象を選んだ同じturnで、タスクID・参照文書のパスとURL・許可された到達点を`$task-session-launch`へ渡す。
harnexusの自律スレッドでは、登録の世代も渡す。
Codex Cloudに割り当てるtaskは登録手順へ進む。
中間報告で停止しない。

監視設定済みのローカル案件の状況把握には`harnexus-crew monitor list --manifest FILE --state FILE`を優先する。
一覧で判断できない情報だけを個別に取得する。
全体を把握するときは`--all`を付けて絞り込まず、`coverage`と`gaps`、対象タスクとPRの網羅性を確認する。
担当者で絞った一覧だけで全体を判断しない。
取得できない範囲やPR一覧の未確定は未確認として残し、不足を照合する。
`prs_unconfirmed`はPR情報の不足を示し、workerの進捗の観測は続く。
再開時は定期実行の設定から両ファイルを探し、現在の親と世代に一致することを確認する。
旧版、未設定、ファイルの不一致、取得不能やCloudなどで一覧を利用できない場合は、タスク管理元、起動記録、実スレッドとGitHubのPRによる従来の照会手順に従う。
harnexus内のClaudeは、自分が起動したworkerを追う。
追うには`mcp__codex_link__wait_threads`・`read_thread`・`send_message_to_thread`を使う。
T3 Codeでは`t3_thread_wait`・`t3_thread_read`・`t3_thread_send`を使う。
wait_threadsは新しい報告の待受に使い、一覧で不足する進捗は最新snapshotとcursorで追う。
独立レビューの指摘・修正・再依頼はworkerとreviewerに任せ、[最終判定の確認](references/merge-evidence.md#独立レビューの最終判定)で対象版を照合する。
記録の不足・矛盾、失敗の調査、本人が詳細を求めた場合に限り、必要な原文を参照する。
read_threadでは該当する最新1turn・出力なしから読み、不足分だけ追加取得する。
追加指示は最新の最終回答・明示エラー・履歴の進行に基づき、不足に限定する。
workerから相談が届いたら、委任範囲と根拠を確かめ、範囲内なら推奨方針を同じworkerへ返す。
ユーザーに留保された判断は、選択肢と推奨を添えてユーザーに確認する。
統括役は完了報告の成果と許可された到達点を照合し、満たす場合に`harnexus-crew monitor accept TASK_ID --worker THREAD_ID --manifest FILE --state FILE`で明示的に受理する。
報告やPRの終了だけでは受理しない。
受理後は候補行が消えるため、`--all`で`tasks[TASK_ID]`が`finished`であることと、未受理の事後対応を確認する。
再開時も一覧の`completion / confirmation_needed / orchestrator`（理由`turn_completed`）やPR終了による`report_unconfirmed`を候補として照合する。
どちらも報告を受けた証拠ではないため、同じ担当の報告と到達点を確かめてから判断する。
旧版や未設定などで受理操作を利用できない場合は判断をタスク管理元に記録し、監視への受理記録は未反映として残す。
idleやtimeoutだけで停止と判断せず、worker/reviewerの結果受取方式を変更しない。

CodexでPRをマージするときは、対象PR・確認したhead SHA・マージ可否の根拠・残る対応を本人に示し、GitHub連携の`merge_pull_request`にそのSHAを指定する。
操作ごとに本人の承認が必要で、連携や本人への承認表示を確認できない場合は保留し、別経路で実行しない。
積み上げPRの非同期マージを本人承認付きの連携で実行できない場合は、対象となる全PR・それぞれのhead SHA・マージ可否の根拠・残る対応をチャットで示し、操作ごとに本人へ確認する。
対象が変わった場合は確認し直す。
本人に対象PRのGitHubページで直接操作してもらい、返事だけで直接実行の禁止を解除せず、GitHub上の結果を照合する。
非同期要求の受付・キューへの追加はマージ完了ではない。
自動マージの有効化も本人に確認する。
現行の連携ではhead SHAを固定できず、条件が揃うと再確認なしでマージされる予約であることを伝える。
有効化の成功はマージ完了とは区別する。
設定の参照ファイルは実環境に自動適用されず、任意のスクリプトからマージ権限のある認証情報を使える場合はhookだけでは強制できない。
harnexus-crewの結果不明・モデル不一致では再送せず、起動担当が確認した状態と、ユーザーがAppで確かめる点を伝える。
その結果に依存する作業だけを保留し、許可済みの独立した作業は続ける。

## Claude CodeのCloud

`harnexus-crew environment`が`"host":"claude"`を返す場合、このセッションのClaudeが統括役になる。
workerはtask-session-launchの「Claude CodeのCloud」で起動する。
開始済みかどうかは、既存のCodex Taskの代わりに`list_sessions`で確かめる。
workerの完了・停止・指摘対応の報告は、各workerからの`send_message`で受け取る。
進捗は`get_session`の`status_bucket`と`list_events`で確かめる。
`status`は失敗したturnでも`idle`と読めるため、判断に使わない。
workerのtaskを完了または中止にしたら、`archive_session`でそのworkerのセッションを閉じる。
mcp__codex_link__のツールと、harnexus-crewのlaunch・state・resolveは使わない。
