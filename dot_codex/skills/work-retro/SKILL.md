---
name: work-retro
description: |
  直近の会話ログ（Claude Code・Codex）と権限確認の記録から、ownerが繰り返し伝えている指示や、workerが止まった箇所を集計し、仕組みの改善を提案する。
  週次のScheduled Taskと、「振り返り」「work-retro」と言われたときに使う。
---

# Work Retro

`~/ghq/github.com/riii111/agents-retro/skills/agents-retro/SKILL.md`を読み、その手順と報告の書式に従う。
そのうえで、次の値と手順を加える。

## 入力

- 日数：指定がなければ7日。
- パターン：`~/.codex/skills/work-retro/references/patterns.json`
- 候補：`~/.codex/skills/work-retro/references/candidates.json`
- 任意の別入力：担当オーケストレーターから渡った信頼済みの差し戻しJSONL。
  既存のownerの発言集計には混ぜない。
- 出力先：`~/agent-desk/retro`。
  gitでは管理しない。

## 追加の手順

- 上の別入力が存在し、`agents-retro agent-rework --help`で対応を確認できた場合のみ `agents-retro agent-rework --input <agent-rework.jsonl> --days <日数>` を実行する。
  項目は `case_id`、`incident_id`、`at`（UTC）、`cause`、`action`、`status`（`resolved` / `unresolved`）、`evidence`。
  未提供・未対応・入力エラーは未集計とし、0件と扱わない。
  通常のownerの振り返りは続ける。
- 同じ案件・事件を複数の介入として数えない。
  agent内での解決・未解決、人の介入、後戻りや不具合を区別し、介入が減ったことだけで品質も改善したと判断しない。

- agents-retroを実行した後、`permission-analyze`スキルを読み、同じ日数で権限確認・自動モードの拒否・サンドボックスの失敗を集計する。
  その手順と制約に従い、改善候補を振り返りの報告に含める。
- 各所見の変更先は、次の順で選ぶ。
  - hook・設定・スクリプト：dotfiles（`chezmoi source-path`で管理元を調べる）
  - harnexusの拡張：`~/ghq/github.com/riii111/harnexus`。
    スレッド間の受け渡し、`harnexus cloud`・`harnexus call`など、AppとAIの境界にある処理
  - タスクのコマンド：`~/ghq/github.com/riii111/harnexus-crew`。
    `harnexus-crew`の起動・レビュー・状態の記録
  - PRの監視と通知：`~/ghq/github.com/riii111/pr-wake`。
    外部の出来事を起点にしたworkerへの送信
  - skillの手順：`task-*`などの該当skill
  - 指示文（CLAUDE.md・AGENTS.md）：上のどれでも解消できない場合だけとし、確実性が低いと明記する

## 制約

- 定期実行では提案と報告の作成だけを行い、dotfiles・harnexus・harnexus-crew・pr-wake・skill・`patterns.json`・`candidates.json`は変更しない。
  変更は、会話でownerが提案を選んだ場合だけ行う。
- 最終回答は報告の本文だけにする。
