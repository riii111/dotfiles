# pstackの採用元と動作条件

採用元: [cursor/plugins・pstack](https://github.com/cursor/plugins/tree/4d5593ed7f5d978ab643800443aad3d8c131d289/pstack)。
固定元コミット: `4d5593ed7f5d978ab643800443aad3d8c131d289`。
Copyright (c) 2026 Lauren Tan。
上流のMITライセンスを [LICENSE.pstack](LICENSE.pstack) に原文で保持する。

| 採用元                                      | 持ち込んだ手順                                                 | 持ち込まなかったもの                                                        |
| ------------------------------------------- | -------------------------------------------------------------- | --------------------------------------------------------------------------- |
| `skills/sharpen/SKILL.md`                   | 一次資料、反証可能な証拠、比較で決まる選択と人の判断を分ける   | Cursorの明示slash起動、依頼の書き換えだけを成果とする手順                   |
| `skills/figure-it-out/SKILL.md`             | 不確実性が大きい順、単位ごとの判定、決定の記録                 | poteto-modeの原則Skill群・todolist・architect/arenaへの依存、一律の審査人数 |
| `skills/poteto-mode/playbooks/prototype.md` | 決めたいことを先に指定し、隔離した試作から観測して採否を決める | Cursor固有の画面制御、CDN依存、品質条件を外す指示                           |
| `skills/poteto-mode/playbooks/hillclimb.md` | 基準測定を固定し、一候補ずつ反証、記録、採用か撤回             | 指定モデル、独立起動、wake、PR・gitの独自手順、固定回数                     |

上流のsharpenとfigure-it-outは `disable-model-invocation` が指定される。
PrototypeとHillclimbはpoteto-modeの内部文書。
本Skillは本文を現行の役割・権限向けに日本語で組み直した文書であり、上流pluginの自動インストールや呼び出しを行わない。
ローカル/Cloud共通で統括役がファイルを明示的に読み、使用可能な既存経路で作業する。
セットアップ中に増えたSkillが稼働中の選択欄へ反映されることは前提にしない。
