# Codex Cloud

同じVMでCodexのサブエージェント1体に独立レビューを依頼する。
checkoutの絶対パス・根拠資料・固定base/head SHA・必要なログや生成物のパスを渡す。
[ai-code-review](../../ai-code-review/SKILL.md)と[確認事項](../SKILL.md#レビュー時の確認事項)に従った判定・指摘・base/headを受け取り、SHAを照合する。

- 毎回、担当ID・判定・base/headをworkerチャットに残し、[レビュー計測](metrics.md)にも記録する。
- 修正をcommitしたら同じIDへ `followup_task` で新headを渡す。
  追加質問も同じ担当に送る。
- 起動・継続ができなければ、その時点のSHAと理由を報告する。
