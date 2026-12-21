---
name: work-retro
description: |
  直近の会話ログ（Claude Code・Codex）と権限確認の記録から、ownerが繰り返し伝えている指示や、workerが止まった箇所を集計し、仕組みの改善を提案する。
  週次のScheduled Taskと、「振り返り」「work-retro」と言われたときに使う。
---

# Work Retro

`~/ghq/github.com/riii111/agents-retro/skills/agents-retro/SKILL.md` を読み、手順と報告書式に従う。

- `~/.codex/skills/work-retro/references/` の `patterns.json` と `candidates.json` を指定する。
  出力先はGit管理外の `~/agent-desk/retro` とする。
- 差し戻しは担当の統括役から渡された信頼済みJSONLに限り、`agents-retro agent-rework --help` で対応を確認して集計する。
  未提供・未対応・入力エラーなら差し戻しを未集計として、通常の振り返りを続ける。
- 集計後に `permission-analyze` を読み、同じ日数で実施して改善候補を報告に含める。

## 変更先の優先順

- hook・設定・スクリプト：dotfiles（`chezmoi source-path`で管理元を調べる）
- harnexusの拡張：`~/ghq/github.com/riii111/harnexus`。
  スレッド間の受け渡し、`harnexus cloud`・`harnexus call`など、AppとAIの境界にある処理
- タスクのコマンド：`~/ghq/github.com/riii111/harnexus-crew`。
  `harnexus-crew`の起動・レビュー・状態の記録
- PRの監視と通知：`~/ghq/github.com/riii111/pr-wake`。
  外部の出来事を起点にしたworkerへの送信
- skillの手順：`task-*`などの該当skill
- 指示文（CLAUDE.md・AGENTS.md）：上のどれでも解消できない場合だけとし、確実性が低いと明記する

定期実行は集計と報告に限り、変更は本人が会話で提案を選んだ場合だけ行う。
最終回答は報告本文だけにする。
