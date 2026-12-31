# 固定差分のレビュー評価

既存の `empirical-prompt-tuning` の独立セッションと事前固定した採点基準を使い、差分の固定、依頼順、匿名化、条件別の集計を再利用する。採点は人が回答と基準を照合する。

## 事例の準備

修正前の行を `git blame -w -M -C` でたどり、導入時の要件と親との差分を確認する。追跡できない場合は未確定とし、評価対象にしない。対象の `id`、リポジトリ、完全な `base`・`head`、対象 `paths` をJSONで保存する。採点基準と修正の根拠は別に保存する。

調査済みの [harnexus #168](https://github.com/riii111/harnexus/pull/168) を事例として同梱する。採点基準には期待結果があるため、レビュー担当には渡さない。

新規cloneでは、通常の履歴に含まれないPRの評価版を先に取得する。

```sh
git -C /path/to/harnexus fetch origin refs/pull/168/head
```

```sh
python3 scripts/review-evaluation/evaluate.py prepare \
  --case scripts/review-evaluation/cases/harnexus-168.json \
  --repo /path/to/harnexus --output /tmp/review-168 \
  --model MODEL --budget BUDGET --rounds 6 --seed 42
```

`prepare` はコミットと祖先関係を確認し、指定ファイルの差分と非公開の試行計画を作る。リポジトリには両SHAのオブジェクトが必要。`--output` は存在しないパスを指定する。試行数は6の倍数とし、6通りの条件順を同数ずつ無作為に並べる。

## 実行と採点

1. 同じモデル・推論設定・予算で、計画の順に各試行を新しい独立セッションで実行する。Aは現行のレビュー、Bは同じ担当に対象の観点を追加、Dは正しさと簡素化を別担当に依頼して回答を統合する。
2. 各担当に渡すのは当時の要件、`diff.patch`、評価版から作った履歴を含まない読み取り専用の作業用コピーだけにする。#168ではREADMEと実装を評価版の参照資料に含める。後続の版、採点基準、他の回答、計画は渡さない。ネットワークや元のGit履歴から後続の修正を読めない環境で実行する。
3. Dは統合後の回答を採点する。回答は `answers/<試行ID>.txt` に保存し、条件名を含めない。所要時間とトークンは、採点者に渡さない `private-metrics.json` に担当ごとに記録する。Dは両担当の数値を集計時に合算し、どちらかが不明なら未計測とする。
4. 匿名化した回答と採点基準を照合し、`score-template.json` を埋める。採点者に計画を見せない。回答から条件が推測できる場合があるため、完全な盲検とはみなさない。

```sh
python3 scripts/review-evaluation/evaluate.py blind \
  --plan /tmp/review-168/private-plan.json --answers /tmp/answers --output /tmp/blind-168
python3 scripts/review-evaluation/evaluate.py summarize \
  --input /tmp/review-168/private-plan.json /tmp/blind-168/score-template.json /tmp/review-168/private-metrics.json
```

`improvement` と `bug` はそれぞれ検出なら `true`、見逃しなら `false`、対象外・未採点なら `null`。`false_positives` と `repeat_after_fix` は件数。時間は秒、トークンは総数を記録し、未計測は `null` にする。修正後の再指摘は同じ箇所を比較できるときだけ採点する。

`--input PLAN SCORES METRICS` は複数回指定できる。モデルと予算の異なる計画は同じ集計に混ぜられない。事例ごとと条件全体で事例数、試行数、検出数、計測数、誤検知、再指摘、時間、トークンを出す。同じ試行で改善を検出し不具合を見逃した数も出す。計測数が足りない合計は部分合計であり、未計測を0として扱わない。
