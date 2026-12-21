# 明日の予定を作る

## 候補を台帳に追加する

照合後、`config.yaml` の `sources` の各クエリを `gh search issues --sort created --order desc --limit 100` で実行する。
100件に達したら予定に書く。
読めない台帳項目があれば新規追加を見送る。
なければ結果と `add` のIssueのうち未登録の[key](item.md#key)を `discovered` で追加する。
`sources` 外のリポジトリやクエリは調べない。

## Issue指定の途中引き継ぎ

`sources` 内のリポジトリに限り、正規のkeyと手動登録の別名を照合し、未登録なら追加する。
残作業、既存worker、関連PR・commit・CI、依存関係を確認する。
実装先が異なれば `implementation_repo` に記録し、そちらのPRも調べる。
稼働中のworkerや自律委任があれば重複起動しない。
候補の照会だけなら関連するopen PRを示して終了する。

着手依頼なら残作業と許可範囲を[決定メモ](launch.md#決めたことのメモ)に残して再判定する。
担当外ならその旨を伝え、担当外での着手が未承認なら返事を待つ。

- 関連するopen PRが一意ならそのまま[既存PRの引き継ぎ](launch.md#okの受け取り方)へ進む。
  複数で特定不能なときだけ本人に選んでもらう。
- マージ済みでもopenのIssueに残作業があれば、旧PRのURLと成果を `attempts` の `status` に残し、`pr` を空にする。
  `done` も含めて `needs_decision` に戻し、メモに残作業を追記して再判定する。
- 続行可能な停止中workerにはメモの更新を理由に[続行](continue.md)する。
  workerがなく着手可能かつ承認済みなら `planned`（`launch 指定`）と `approved`（担当外なら `担当外でOK`）を記録し、[起動の確認](launch.md#起動の確認)を通す。

## 着手できるか判断する

`attempts` を読み、`discovered` と `needs_decision` を判定する。
後者は最後の判断待ち以降に次のいずれかがあった場合だけ再判定する。

- Issue本文の編集、Issue・PRへの本人のコメント
- 決定メモへの追記、本人による種類の指定

調査済みで `kind: research` のままなら、本人の種類指定だけで再判定する。
起動未承認の問いが残る項目は、本人がAppで未起動と承認状況を確認し、改めて起動を依頼した場合だけ再判定する。
次を満たせば `ready`、ほかは `needs_decision` とし、同じ結果でも `status` を記録する。

- 実装はIssueとリンク先から目的・受入条件が分かり、後から変えにくい仕様・公開API・互換性・担当範囲などに未承認の判断がない。
  承認の根拠は本人が書いたIssue本文・コメント・リンク先文書と決定メモに限る。
- 調査はIssueか決定メモで調べる対象が分かる。
  未承認の設計判断も調査対象にできる。

大きな設計判断で待つ場合は `question` に問いを一つ、選択肢と推奨を自分の言葉で書き、回答で再判定するまで毎回の予定で聞く。
ほかはworkerが暫定で決め、完了報告に書いて朝に確認する。

## 明日の予定を作成する

未使用の旧予定は先に `plan_cancelled`（`再計画`）で閉じる。
既存workerへの[続行](continue.md)は早朝に扱い、OKも `planned` も不要。

新規起動は `ready` から[積み先](../../task-session-launch/references/stacking.md)を決め、[起動の確認](launch.md#起動の確認)を通ったものに限る。
同じ積み先を重ねず、積み方も予定で承認を受ける。
積めない未完の依存先は `next_action` に残して候補から外す。

`dispatch-purpose.py` に次のJSONを渡す。

- `candidates` は `key`・`purpose`・`rank` を持つオブジェクトを優先順に並べた配列。
  `rank` はGitHub Projectの優先度・期限と依存関係で決め、小さい整数から並べる。
  同順位は作成日の新しい順とし、作成日だけの差やAIの判断で順位を変えない。
- `purpose` は共通の親Issueか要件を根拠に予定内で目的別に振る。
  ラベルだけの一致や根拠不足なら個別のIDにする。
- `limit` は[新規起動の枠](launch.md#新規起動する件数)。
  [本人の選択](launch.md#目的の選択)を検証するときだけ `selection` を加える。

```sh
python3 ~/.codex/skills/task-dispatch/references/dispatch-purpose.py < <入力JSON>
```

推奨は `selected` だけに `planned` を記録し、積む場合はnoteに `積み先=<PR番号>` を足す。
残りは選択肢とし、同じ目的の後続より優先される別目的の仕事は対象と優先度や期限を明示する。
検証失敗なら新規起動の予定を記録せず理由を書く。
[予定と返し方](digest.md#明日の予定)を書き、[スレッドを記録](schedule.md#スレッドの扱い)して返事を待つ。
