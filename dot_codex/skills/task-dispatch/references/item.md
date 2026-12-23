# `items/<file>.yaml`

GitHubを正とし、1件ごとに対応と実行状態を記録する。
人は編集しない。

```yaml
key: gh:org/repo#456
source: example-epic  # sources[].name。umbrellaはconfigから引く
status: discovered
kind: implementation
implementation_repo: ""
next_action: ""  # 次の操作か停止位置を自分の言葉で書く
question: ""     # 問い・選択肢・推奨。回答で再判定したら空にする
worker_thread: ""
pr: ""
attempts: []
```

## key

`gh:<owner>/<repo>#<番号>`、Issueなしは `manual:<英小文字・数字・-の名前>`。
重複はkeyで判定する。
ファイル名は英数字・`.`・`-` 以外を `_` に置換する（例 `gh_org_repo_456.yaml`）。

## kind

既定は実装（`implementation`）。
調査（`research`）はローカルのファイルで返す。
[本人が指定](launch.md#okの受け取り方)したときだけ変更する。

## implementation_repo

実装先がIssueのリポジトリと異なる場合だけ指定する。
projectIdは実装先から選び、documentRefsにはIssueのURLを残す。

## completion_target

- 調査は常に `implementation` で[調査限定](../../task-worker/references/research.md)。
- 実装は既定の `draft_pr` なら独立レビュー・必須検証・CI成功を確認したDraft PRまで。
  通知条件付きの許可は `draft_pr` を指定し、条件を決定メモに残す。
- 実装・検証までなら `implementation` を指定する。
  workerは検証とcommitの報告で止め、続行を送らずPR作成の判断待ちにする。

## status

- `discovered` は未判定、`ready` は起動可能、`running` は起動済みでPRなし。
- `needs_decision` は人の判断待ち。
  本人はAppでworkerに直接、Issue・PRのコメント、または予定のスレッドで答える。
- `review_ready` はPRあり、`done` はIssueのcloseかPRのmerge。

変更は[照合](state-tool.md#照合)、[着手判定](plan.md#着手できるか判断する)、[起動](launch.md)、[続行](continue.md)、[報告への返事](schedule.md#報告のスレッドへの返事)に限る。
[終了した定時親](state-tool.md#終了した定時親)の担当を履歴に移すか、本人がworker不在を確認し、未解決の起動・送達がない場合に `worker_thread` を空にする。

### PRのある項目

open PRはDraftを含め `review_ready` とし、候補の優先度を最低にする。
[明示された引き継ぎ](continue.md)を除き続行もAppでの確認依頼もせず、merge・closeだけ追う。
[朝の報告](digest.md#朝の報告)ではworkerの最終回答とPR・CIで完了を確認する。

## attempts

`date`（時刻と時差付き）、`result`、必要なら1行の `note` を古い順に追記する。
自分の操作と結果だけを記し、外部の文面は写さない。

- `status` は `<前>→<後>: <理由>`。
- `planned` は新規起動の予定で、通常のnoteは `launch`、追加分は `launch 追加分`。
  追加分・回答・指定・引き継ぎ・積み先・モデルは[予定](plan.md#明日の予定を作成する)と[承認](launch.md#承認)の表記を使う。
- `approved` は本人のOK（通常はnoteなし）。
  `plan_cancelled` は予定を閉じた理由、`approval_revoked` はOKを取り消した理由を書く。
- [台帳処理](state-tool.md)が起動直前に `launch_requested` と `running`、続行の送信直前に `continue_sent` を記録する。
- `launched` は起動を確認したthreadId、`failed` は「起動」「照合」「送信」のいずれかで始めて失敗理由を書く。
