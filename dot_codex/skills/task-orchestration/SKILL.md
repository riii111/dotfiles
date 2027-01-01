---
name: task-orchestration
description: |
  ユーザーの指示とタスク管理元を読み、開始可能なtaskを`$task-session-launch`へ渡す。
  最初のタスク開始や、後から状況を確認して再開するときに使う。
---

# Task Orchestration

`harnexus-crew environment`が`"host":"claude"`を返す場合は、先に末尾の「Claude CodeのCloud」を読む。

ローカルの統括役の新規起動には `~/.config/harnexus/models.json` の `skills.orchestration` を使う。
本人の指定を優先し、既存チャットはモデルを維持する。

## 開始・再開

本人指定の管理元を読み、依存関係を確かめる。
目的単位の明示的な委任は[目的を任された案件](references/goal-delegation.md)に従う。
Issue未満の目的や証拠を受けた再計画では [task-shaping](../task-shaping/SKILL.md) で次の一片だけを具体化する。
ローカルCodexは各タスクの[Cloud登録](references/codex-cloud.md)を先に照合する。

- 各タスクの[積み先](../task-session-launch/references/stacking.md)を決める。
  依存を満たす仕事と、未完の依存先PRに積める仕事をすべて選ぶ。
  積み先PRが未作成なら待つ。
- 同じ関数の契約・設定項目・テスト準備を変える場合は、先行候補と待ち解除条件を依頼メモに記す。
  独立した調査・実装・局所試験は並行し、具体的な競合時だけ後続の最終取り込み・独立レビューを先行統合後に回す。
  ファイル名の一致やbaseの進行だけでは待たせず、先行が保留・中止なら順序を見直す。
- 合意・依存成果・担当境界の不足を資料に補う。
  マージ判断に必要な影響と先行条件は依頼時に調査を指示し、レビュー資料と既存の返却経路で根拠を受け取る。

選んだターンでID・資料のパスとURL・許可された到達点・自律登録の世代を `$task-session-launch` へ渡す。
Codex Cloud分は登録手順へ進む。
起動結果不明・モデル不一致は再送せず、確認済みの状態と本人がAppで確かめる点を伝え、独立作業を続ける。

## 進捗と相談

監視済みのローカル案件で自分の判断待ちを調べるには `harnexus-crew monitor list --manifest FILE --state FILE --actor orchestrator --compact` を使う。
同じ一覧の `reviewProgress` で、担当者の絞り込みにかかわらず各レビューの依頼回（`round`）、初回依頼からの累計秒数（`elapsedSeconds`）、直近の状態（`turn`）を確認する。
再依頼が重なる、または作業規模に比べて長引く場合は、まず通常表示で前回からの対象版・判定・workerの進捗を照合する。
修正や再レビューが進んでいれば担当に任せる。
回数や時間だけで履歴を開かず、時間が不明でも停滞とみなさない。
再開時は定期実行の設定から両ファイルを探し、現在の親と世代を照合する。
旧版で未対応の場合や判断の根拠を読む場合は `--compact` を外す。
全体の照合には `harnexus-crew monitor list --manifest FILE --state FILE --all` を使い、 `coverage`・`gaps` とタスク・PRの網羅性を確かめる。
`prs_unconfirmed` でもworkerの観測を続ける。
不足は未確認とし、一覧を使えない場合も管理元・起動記録・実スレッド・GitHubのPRで補う。
監視が機能している間は通常進行中の担当を念のために巡回せず、担当が担うCI待機と許可済みの再試行を重ねない。
監視不能・停滞・送達不明・再開失敗は確認し、定められた予備確認とマージ前の証拠確認は維持する。

harnexus内のClaudeは起動したworkerを追う。
`mcp__codex_link__` の `wait_threads`・`read_thread`・`send_message_to_thread` を使う。
T3 Codeでは`t3_thread_wait`・`t3_thread_read`・`t3_thread_send`を使う。
新着報告を待ち、不足する進捗は最新のsnapshotとcursorで追う。
idleやtimeoutだけで停止と判断せず、結果の受取方法を変えない。
指摘対応はworkerとreviewerに任せ、[最終判定](references/merge-evidence.md#独立レビューの最終判定)の対象版を照合する。
原文は一覧で原因が分からない停滞や同じ版での繰り返し、記録の不足・矛盾、失敗調査、本人の詳細要求時だけ、該当する相手の最新1ターン・出力なしから読む。
レビュー返却の受理後もworkerの次のターンを確認し、一覧で正常進行が分かれば再読や追加照会はしない。
起動に失敗したら、reviewerの最終回答とworkerのエラーを照合し、原因と復旧先のworker IDを管理元に記録する。
モデル設定が原因なら、起動記録から変更前のモデルと推論強度を確認し、許可の範囲で同じworkerを元の設定で再開する。
結果は再送せず、workerがreviewerの最終回答から対象版の判定を回収したことを確認する。
追加指示は最終回答・明示エラー・履歴の進行から分かる不足に限る。
相談は経路や再開を問わず[相談の判断](references/consultation.md)に従う。

## 受理とマージ

再開時の `turn_completed` とPR終了時の `report_unconfirmed` は受理候補に過ぎない。
同じ担当の完了報告が許可された到達点を満たすと確かめてから受理する。

```sh
harnexus-crew monitor accept TASK_ID --worker THREAD_ID --manifest FILE --state FILE
```

`--all` で `tasks[TASK_ID]` が `finished` になったことと未受理の事後対応を確認する。
受理操作が使えなければ判断を管理元に記録し、監視には未反映とする。
Codexでのマージは本人の委任を確認し、[対象と実行結果の照合](references/merge.md)に従う。

## 完了報告

ローカルの自律委任では、初回も追加修正も、依頼分がすべて完了したら本人への報告に[Deskで見るリンク](references/work-report.md#完了報告のリンク)を添える。
個別のPR更新や途中経過では省く。
依頼達成後に必須でない追加検査だけが残る場合は、監視の引き継ぎを確認できたら、結果が未確認であることと次の確認担当を添えて先に報告する。
必須の検査は結果を待ち、引き継ぎを確認できない場合は監視を続ける。

## Claude CodeのCloud

`harnexus-crew environment`が`"host":"claude"`を返す場合、このセッションのClaudeが統括役になる。
workerはtask-session-launchの「Claude CodeのCloud」で起動する。
開始済みかどうかは、既存のCodex Taskの代わりに`list_sessions`で確かめる。
workerの完了・停止・指摘対応の報告は、各workerからの`send_message`で受け取る。
進捗は`get_session`の`status_bucket`と`list_events`で確かめる。
`status`は失敗したturnでも`idle`と読めるため、判断に使わない。
workerのtaskを完了または中止にしたら、`archive_session`でそのworkerのセッションを閉じる。
mcp__codex_link__のツールと、harnexus-crewのlaunch・state・resolveは使わない。
