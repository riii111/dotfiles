---
name: empirical-prompt-tuning
description: |
  ユーザーが empirical prompt tuning、prompt evaluation、subagent を使った prompt / skill tuning を明示した場合だけ使う。通常のprompt修正、code review、文章の好み調整では発火しない。固定シナリオをfresh subagentに実行させ、事前定義したchecklistで評価し、観測された曖昧さに基づいてprompt/skillを小さく直す。
---

# empirical-prompt-tuning

prompt / skill を自己再読ではなく、実行結果から調整する。

## 使う条件

ユーザーがこの手法、empirical prompt tuning、subagent評価、prompt/skillの実証的改善を明示したときだけ使う。

一回限りの文章作成、通常のcode review、主観的な言い換えには使わない。

## Workflow

1. 静的チェック
   - 対象prompt/skillのdescriptionと本文を読む。
   - trigger / 用途説明と、本文の手順が噛み合っているか確認する。
   - 変更前の指示を保存し、気づいた問題は仮説として記録する。

2. baseline準備
   - 現実的なシナリオを2-3個用意する。
     中央値1つ、edge 1-2個。
   - 各シナリオに3-7個のchecklistを事前に書く。
   - 最低1項目は `[critical]` にする。
   - 結果を見た後でchecklistを変えない。

3. シナリオの実行
   - 初回は変更前の指示を使う。
   - シナリオごとに会話履歴を引き継がない新しいsubagentを起動する。
   - 通常の依頼文、利用者が示した受入条件、作業に必要な資料を渡す。
   - 自動選択の評価ではスキル名を教えず、本文の評価では対象の指示を指定する。
   - 評価用のchecklist、仮説、修正案は評価者だけが持つ。

4. 評価
   - 評価者が成果物と操作記録を照合し、checklistを `○` / `×` / `partial` で採点する。
   - `[critical]` が全て `○` の場合だけ成功とする。
   - 採点後、必要に応じて実行者に不明瞭点・裁量で補った点・再試行を聞き、原因を調べる。
     時間やtool countは補助扱いにする。

5. 1テーマだけ直す
   - 新しく出た曖昧さを潰す最小修正を入れる。
   - 編集前に、どのchecklist項目を改善する修正かを明示する。
   - 無関係な改善は次のiterationに回す。

6. fresh subagentで再実行
   - 同じシナリオ・実行環境・推論設定で手順3〜4を繰り返し、変更前と比較する。
   - 新しい曖昧さが2iteration連続で出ない、または改善コストが見合わなくなったら止める。

## Reporting

iterationごとに次をまとめる:

- 変更したprompt/skill箇所
- scenarioごとの結果とchecklist score
- 新しく出た不明瞭点
- subagentが裁量で補ったこと
- 次の最小修正

最終提案とsubagentの生メモは分ける。
