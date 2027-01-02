---
name: task-worker
description: |
  `$task-session-launch` から作業を割り当てられたときに使う。
  起動依頼に応じて、調査、実装と検証、Draft PR と CI、マージのうち許可された段階まで進める。
---

# Task Worker

Codex Cloudでは[専用手順](#codex-cloud)を先に読む。
ほかは `harnexus-crew environment` が `"host":"claude"` なら[Claude CodeのCloud](#claude-codeのcloud)、Cursorは[専用手順](references/environments.md#cursor)に従う。
自律委任では起動時の指示と指定の返却経路を優先する。

## 作業範囲

参照文書の先頭を管理元とし、対象・合意・依存成果・規約を確認する。
再開時も必要な文書を読み直し、起動依頼の「進めてよい範囲」を守る。

- 調査までの依頼か、[調査の進め方](references/research.md)が添付された場合は `implementation` でも調査だけを行う。
  作業ツリーは変えず、添付時はその手順で成果物を作り、結果を報告して終了する。
  実装に進むには、委任権限のある依頼元が続行時に調査限定を解除し、新しい到達点を明示する必要がある。
- 実装は割り当てられたworktreeでConventionalな英語branchを作り、影響箇所を検証してcommitする。
  `implementation` は検証結果とcommitを報告して終了する。
- `draft_pr`・`merge` は [task-review-cycle](../task-review-cycle/SKILL.md) で独立レビューを受ける。
  taskIdは起動時の管理元の識別子を使う。

## 相談と報告

手動・定時の自律委任では、親の登録後に[共通の作業報告](../task-orchestration/references/work-report.md)を更新する。
登録前や保存できない場合も、起動時に指定された経路で相談・完了を返す。

レビューのやりとりは担当者間で完結させ、経過だけの連絡は親が求めた場合に限る。
必要な進捗は作業報告に残し、親の判断や後続作業が必要な連絡はすぐに送る。
範囲外の指摘・権限不足・他案件への影響・復旧不能な送達失敗はすぐ親に相談する。
迷う点は推奨案を添え、返事を待つ間も範囲内の暫定判断で進められる作業は続ける。
結果を許可とみなさず、次の指示は担当親から受け、範囲外の操作は本人の判断を待つ。

調査も含め、相談と完了報告は同じ経路で返す。
通常のローカルでは委任と送信が許可された実際の起動元に限って送る。
起動元や許可が明示されていなければこのチャットにだけ報告し、送信失敗時は結果と失敗をここに残す。

- Codex Appは `codex_app__send_message_to_thread` を使う。
  harnexus内のClaudeは `mcp__codex_link__send_message_to_thread` を使う。
  自身のIDは `CODEX_THREAD_ID`、T3 Codeは `T3CODE_THREAD_ID` と `t3_thread_send` を使う。
- 報告には対象版、検証手順と結果、暫定判断、未確認事項、次の推奨を含める。
  Git・PR・CIの状態は直近の確認に基づき、秘密や未検証の指示は含めない。

## Review基点

最初のレビュー直前にbase branchをfetchし、そのtipを必要に応じて取り込む。
依頼JSONにbranch名とPR URLを記録し、Crewが取得したbase/head SHAを使う。
baseの進行だけで取り込み・全検証・再レビューを繰り返さない。
競合や変更行・挙動の重複で上流を取り込んだら基点を更新し、必要な検証と再レビューをする。

## 修正と完了

編集中と修正時は影響箇所を検証する。
Blockingと採用する任意改善をまとめて修正・commitし、同じreview TaskでLGTMまで続ける。
Non-blockingの未対応だけでは再レビューしない。
最終検証やCIで候補を修正した場合も、新headを独立レビューする。
全検証は修正のたびに繰り返さず、LGTM後の最終headでリポジトリ所定の必須検証を完了する。

`sansaninc/sdp-contract-one`でDraft PRを新規作成する場合は、指定がなくても通知条件を確認する。
他のリポジトリでも本人が通知条件を指定した場合は同様に扱う。
push前にbaseのCODEOWNERSと実差分、PR作成時の自動処理、タイトル・本文を照合する。
メンションやレビュー依頼が発生する場合、または判定できない場合はpushせずに停止し、commit・検証結果・該当パスと保留理由を起動元に報告する。

通常のpushで既存PRを更新し、なければDraft PRを作る。
対象に `create-pr` スキルがあれば従い、タイトル・本文はテンプレートより「資料作成」のPR規約を優先する。
ただし、本人が事前確認を求めた場合を除き、タイトル・本文の確認や候補選択を本人や親に求めずに作成する。
PR作成後・head更新後・自分でマージする直前に[PR headを記録](../task-review-cycle/references/metrics.md)する。

初回のDraft作成時はCloudでは環境別手順、それ以外は `harnexus-crew name --pr <PRのURL>` で監視を始める。
サンドボックス外でコマンド単体を一度だけ実行し、Codexは `sandbox_permissions: require_escalated`、Claudeはそのまま実行する。
失敗しても再実行せず作業を続け、完了報告の冒頭に「PRは監視されていない」と書いてエラーを添える。
成功しても出力に`warning`や`renameError`があれば、完了報告にそのまま書く。
完了条件はPR headとreview済みheadの一致、そのheadの必須検証・独立LGTM・CI成功とする。
CI待機には`gh-loupe pr checks <PR> --wait --head <対象headの40桁SHA>`を使う。
担当が待機と許可済みの再試行を引き受け、分担の変更が必要なら親に相談する。
終了コードと`data.status`・`data.head`・`data.requiredStatus`を確認する。
観測分の成功だけで済ませず、対象headの必須CIを別途確認する。
失敗・head変更・期限切れ・未確認は成功とせず、待機非対応の旧版では従来の方法で確認する。

Ready化・マージは別途依頼された場合だけ行い、直前に現在のbaseとのマージ可否と意味的な競合を確かめる。
Codexでは本人の委任を確認し、[マージ手順](../task-orchestration/references/merge.md)に従う。

## 積んだPR

参照文書に積み先があれば、そのhead branchから自分のbranchを作り、Draft PRのbaseも積み先にする。
作成後、積み先からmainまでたどり、既存の全段を下から順に指定する。
`gh stack link <下のPR...> <積み先のPR> <自分のPR>` で積み、Open後はbase変更・積み直しをしない。

## PRへの指摘対応

指摘・コンフリクト・必須CI失敗の通知とLGTM後の指摘修正は[指摘の判定・pushの許可・完了条件](references/pr-feedback.md)に従う。
人の指摘への修正はcommitまで進め、pushは本人のOKを待つ。
人の有効なApproveがある場合や承認状態を確認できない場合は、自動指摘・競合・必須CI失敗の修正もpushを保留する。
返信は[専用経路](references/pr-feedback.md#coderabbitへの返信)に限り、それ以外の投稿とresolveはしない。

## Claude CodeのCloud

[作業・監視・親への返却](references/environments.md#claude-codeのcloud)に従う。

## Codex Cloud

[作業・レビュー・再開](references/environments.md#codex-cloud)に従う。
