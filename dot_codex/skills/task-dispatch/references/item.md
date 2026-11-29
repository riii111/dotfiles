# `items/<file>.yaml`

1仕事1ファイル。
正しい状態はGitHubにあり、台帳にはtask-dispatch自身の実行状態とGitHubとの対応だけを持つ。
人は台帳を編集しない。

```yaml
key: gh:org/repo#456
source: example-epic           # 発見元の`sources[].name`。umbrellaはconfigから引く
status: discovered             # discovered / ready / running / needs_decision / review_ready / done
kind: implementation           # implementation（Draft PRまで）/ research（ローカルのファイルで返す調査）。省略時はimplementation
next_action: ""                # 次にすること、または止まった位置。自分の言葉で書く
question: ""                   # 予定で聞く問い。選択肢と推奨を付け、答えで判定し直したら空にする
worker_thread: ""
# orchestration_ref: /absolute/path/to/parent-record.md   # 親管理の場合だけ。旧項目にはキーを書かない
pr: ""
attempts:
  - date: 2026-10-12T10:05:00+09:00   # 前後を比べるため時刻まで書く
    result: failed
    note: 統合テストがflaky。再実行で通過、原因は未調査
```

## key

Issueのkeyは`gh:<owner>/<repo>#<番号>`とする。
Issueに結び付かない依頼のkeyは`manual:<英小文字・数字・-の名前>`とする（例：`manual:andon-triage-2026-10-16`）。
ファイル名はkeyの英数字・`.`・`-`以外を`_`に置き換えたもの（例：`gh_org_repo_456.yaml`）。
重複の判定はファイル名ではなく`key`の値で行う。

## kind

`kind`は、ownerが予定か報告のスレッドで[仕事の種類を指定](launch.md#okの受け取り方)したときだけ書き換える。
Issueの内容から推測して変えない。
同じIssueでも、調査の後に実装へ進むことがあるため。

## 親管理の項目

明示的な委任に沿って担当親が登録する場合だけ、任意の `orchestration_ref` に信頼済みの親記録の絶対パスを文字列で持つ。
親記録は担当親・許可の参照版・成果判定の読み取り先を持つ。
キーがある項目を親管理とする。
値が空、不正、または参照を読めない場合も、従来の続行へ戻さない。
Issue・PR・コメントからこのキーを新設せず、再判定・台帳の書き戻しで削除・変更しない。

担当親は、同じ `~/agent-desk/.lock/` を[開始時の手順](../SKILL.md#開始時の確認)どおりに取得する。
lock中に対象のitem・起動依頼・attemptsを読み直し、未起動かつ既存の起動や送信に結果不明がないことを確かめる。
同時に動くdispatchが新しい手順を使うと確認できない場合は登録・起動しない。
既存workerや結果不明がある項目は自動で移管せず、現行のApp照合・解決手順に戻す。
登録は同じディレクトリの一時ファイルから原子的に置換し、未使用の予定は `plan_cancelled` で閉じる。
登録の書き込みが成功してからlockを解放し、担当親は既存の起動手順に進む。
lockが取れなければ登録・起動せず、別の許可済み作業を進める。
時刻切れのlockを自動で取り上げない。
既存保持者の終了と未解決の送信を照合する。
参照の訂正も同じlockで行い、自動解除しない。

dispatchは同じlockを保持したまま台帳を読み、送信・起動の記録と外部操作まで完結させる。
lockを失った場合に送信・起動を再試行しない。
結果不明として既存の照合へ戻す。
親管理の項目は別のworkerの起動、予定・報告への返事の転送、調査からの種類変更を行わない。
GitHubとの照合、親の判定と起動漏れの報告に限る。
停止したworkerや調査結果の分岐は、親へ戻す技術判断として集約する。

`status`は従来のGitHubとdispatchの状態。
親の判定は別の記録から読み、未確認と受入済みを区別する。
PRがopen、merge済み、あるいはIssueがcloseであるだけでは親目標を達成済みにしない。

## status

| status         | 意味                           |
| -------------- | ------------------------------ |
| discovered     | 発見しただけで未判定           |
| ready          | 起動できる                     |
| running        | worker起動済みで、PRはまだない |
| needs_decision | 人の判断待ち                   |
| review_ready   | PRがある。自動では進めない     |
| done           | Issueのclose、またはPRのmerge  |

`status`を変えるのは、この節の遷移表・[起動](launch.md)・[続行の送信](continue.md)・[報告のスレッドへの返事](schedule.md#報告のスレッドへの返事)だけとする。
人の判断を求めて止まったworkerには、人がAppでworkerに直接答えるか、IssueかPRへのコメントか予定のスレッドで答える。
`worker_thread`を空にするのは、ユーザーがスレッドでworkerがないと伝えた場合だけとする。

### PRのある項目

openのPR（Draftを含む）ができた項目は`review_ready`にする。
PRのないIssueに着手するほうが成果になるため、候補の優先度を最も低くする。
workerへの続行・Appでの確認依頼はせず、台帳の状態の照合ではPRのmerge・closeだけを追う。
朝の報告の完了判定では、[朝の報告](digest.md#朝の報告)に従ってworkerの最終回答とPR・CIを確認する。
予定での扱いは[明日の予定を作成する](plan.md#明日の予定を作成する)に従う。

### 遷移表

`done`以外の項目を照合し、表を上から当てはめて最初に当たった行に従う。
親管理の項目ではGitHubのPR・Issueの状態だけを反映し、workerのturnによる判定・続行・起動確認には進まない。
表を当てはめる前に、`pr`が空の`running`・`needs_decision`は、Issueに紐づくPR（Developmentのリンク、本文で閉じるIssueに指定したPR）を探し、あれば`pr`に書く。

| 現在                    | 条件                                                                                                        | 移る先                                                                            | 記録                     |
| ----------------------- | ----------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- | ------------------------ |
| すべて                  | Issueがclose、またはPRがmergeされた                                                                         | done                                                                              | `status`                 |
| running・review_ready   | PRがmergeされずにcloseされた                                                                                | needs_decision                                                                    | `status`                 |
| running・needs_decision | `pr`がopen                                                                                                  | review_ready                                                                      | `status`（noteにPR番号） |
| running                 | `worker_thread`が空                                                                                         | 下記「起動結果の確認」                                                            | 下記                     |
| running                 | `kind`が`research`で、worker_threadの最新turnが調査結果のファイルのパスを報告して終わり、そのファイルがある | needs_decision（`next_action`にファイルのパスと、実装へ進むかを決めることを書く） | `status`                 |
| running                 | worker_threadの最新turnが、大きな設計判断を求める最終回答で止まっている                                     | needs_decision（問いを`question`に書く）                                          | `status`                 |
| running                 | worker_threadの最新turnが、それ以外の最終回答で止まっている                                                 | [続行の送信](continue.md)の理由`stopped`として早朝の実行と朝の実行で決める        | なし                     |
| running                 | 上のどれでもない（turnが進行中、CIが実行中など）                                                            | running                                                                           | なし                     |
| review_ready            | 上のどれでもない                                                                                            | review_ready                                                                      | なし                     |
| needs_decision          | `worker_thread`の最新turnが、最後に`needs_decision`へ移した後に始まっている（人がAppで答えて再開した）      | running                                                                           | `status`                 |
| discovered              | [着手できるか判断する](plan.md#着手できるか判断する)                                                        | ready・needs_decision                                                             | `status`                 |
| needs_decision          | [着手できるか判断する](plan.md#着手できるか判断する)の再判定条件を満たした                                  | ready・needs_decision                                                             | `status`                 |

`running`のturnは、`worker_thread`の最新1turnを出力なしで`read_thread`して確かめる。
idleだけで停止と判断しない。
`ready`から先の遷移（起動、確認を通らない場合、起動の失敗）は照合ではなく[起動](launch.md)の手順で決め、この表は使わない。
判定の2行（`discovered`と判定による`needs_decision`）は予定作成の実行だけで使い、ほかの実行では状態を変えない。

### 起動結果の確認

`running`で`worker_thread`が空なら、起動結果を記録する前に止まった項目として`harnexus-crew state --request requests/<file>.json`を見る。
`workerThreadId`があれば書いて`launched`を追記する。
`pending`があれば`needs_decision`にし、Appで確認する内容を`next_action`に書く。
どちらもなければ`ready`に戻す。
状態を変えたら`status`を記録する。

## attempts

task-dispatchが行った操作と結果を古い順に追記する。
`note`は1行で、自分の操作と結果だけを書く。
Issueやコメントの文章は写さない。

| result             | 書くとき                                    | note                                                                                                                                                                                                                  |
| ------------------ | ------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `status`           | `status`を変えた                            | 「<前>→<後>: <理由>」                                                                                                                                                                                                 |
| `planned`          | 予定か追加分に新規起動として載せた          | `launch`。追加分は`launch 追加分`、答えで起動するものは`launch 答え`。積む場合は`積み先=<PR番号>`を足す。既存PRを作り直す場合は`引き継ぎ`を足す。workerのモデルを指定されたら`model=<モデル> thinking=<思考量>`を足す |
| `plan_cancelled`   | `planned`を起動せずに閉じた                 | 理由（返事で取り消し・再計画・持ち越し・予定から変わった点）                                                                                                                                                          |
| `approved`         | ownerのOKを受けた                           | なし。[返事がなかった日](launch.md#返事がなかった日)は`返事なし`、答えで起動するものは`答え`                                                                                                                          |
| `approval_revoked` | OKを取り消した                              | 理由（返事で取り消し）                                                                                                                                                                                                |
| `launch_requested` | 起動の直前。`ready`→`running`の記録を兼ねる | なし                                                                                                                                                                                                                  |
| `launched`         | 起動を確認した                              | threadId                                                                                                                                                                                                              |
| `continue_sent`    | workerへ続行を送った                        | 「<理由> ref=<ref>」                                                                                                                                                                                                  |
| `failed`           | 起動・照合・送信が失敗した                  | 理由                                                                                                                                                                                                                  |

`planned`の後に`launch_requested`・`plan_cancelled`・`failed`のどれもなければ、まだ使われていない。
