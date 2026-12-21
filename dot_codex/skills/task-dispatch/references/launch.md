# 承認と起動

## 承認

### OKの受け取り方

対象・意図が曖昧なら記録せず聞き返す。
本人が追加で頼んだ事前調査・引き継ぎなどの対象と範囲、変更・取り消しは直前の予定の「本人の依頼」に追記する。
この欄は朝の報告だけに使う。
[返事への応答](digest.md#スレッドでのやりとり)には[追加分と外れた仕事](#追加分と外れた仕事)を添える。

[未割当の追加候補](plan.md#候補を台帳に追加する)は本人が対象を特定して頼んだ場合だけ[選択](#目的の選択)に含める。
「全部OK」・件数だけの追加・返事なしでは含めない。
子の担当と依存を再確認し、検証後に未予定なら `planned`（`launch 追加分`）、承認は `approved`（`担当外でOK`）と記録する。
起動直前も他者の担当でないことを確認し、GitHubの担当者は変えない。

OKと取り消しはそのスレッドの予定・追加分に示した新規起動のうち、未使用の `planned` にだけ効く。

- OKは指定分を[記録](#okの記録)する。
  「#131だけやめて」はその項目を取り消し、残りをすべてOKとする。
- 取り消しは有効なOKに `approval_revoked`、未使用の予定に `plan_cancelled` を記録する（ともにnoteは `返事で取り消し`）。
  起動済みなら記録を変えず、Appで止めるよう伝える。
  休みなら未使用の予定をすべて取り消し、退勤時刻は記録しない。
- 量の指定は[件数](#新規起動する件数)、目的の指定は[目的の選択](#目的の選択)に従う。
- モデル指定は新規起動の `planned` のnoteに `model=<モデル>`、思考量も指定されたら `thinking=<思考量>` を足す。
  続行には効かないと伝える。
- 質問には予定・台帳・Issue・PRから答え、状態を変えない。
  Issue指定は[途中引き継ぎ](plan.md#issue指定の途中引き継ぎ)で候補の照会と着手の委任を区別する。

**予定の問いへの回答・種類の指定**は[決定メモ](#決めたことのメモ)に残して[再判定](plan.md#着手できるか判断する)する。
回答はその予定で聞いた問いに限る。
種類は `kind` を `research` か `implementation` に変更し、`ready` でも新しい種類で判定する。
ただし `running` は変更せずAppでworkerに伝えるよう返す。
`ready` なら再承認を求めず `planned`（`launch 答え`）と `approved`（`答え`）を記録する。
翌早朝に起動か[続行](continue.md)する。
着手できなければ不足を伝える。

**既存PRの引き継ぎ**はPR指定とIssueから特定した依頼が対象。
対象Issueの `pr` にURLを書き、`review_ready` にする。
自律委任中や稼働中のworkerがあれば重複起動しない。
停止中の同じPRのworkerがいれば依頼を決定メモに追記し、[続行](continue.md)する。
いなければ方針をメモし、`planned`（`launch 指定 引き継ぎ`）と `approved`（`担当外でOK`）を記録して翌朝起動する。

返事で新たに `planned` を記録したら、その場で[起動の確認](#起動の確認)の2〜5を確かめ、通らなければ理由と必要な返事を伝える。

### 目的の選択

1. スレッドで示した候補のうち、現在も優先順と起動の確認を通るものだけで[目的の検証](plan.md#明日の予定を作成する)を行う。
   個別に取り消した項目は明示的な再指定時だけ戻す。
2. 目的全体は `selection.purposes`、一部や個別Issueは `selection.keys` に指定する。
   目的内で件数だけ指定されたら優先順に選ぶ。
   `selection.count` は指定件数、省略時は一意に決まる件数に限る。
   `limit` は[枠](#新規起動する件数)から検証対象外で維持する起動数を引く。
3. 曖昧さ・不一致・枠超過・検証失敗なら記録せず確認する。
   成功時は「〜だけ」なら提示した目的別候補のうち結果以外の未使用の予定と有効なOKを取り消す。
   「〜も追加」なら既存の対象を残す。
   未提示の個別委任は本人が取り消すまで維持する。
4. 未予定分だけ `planned`（`launch 追加分`）を記録し、選択分に `approved` を記録する。
   積み方も予定時と同じ条件で確認する。
   選択肢の提示だけでは記録せず、続行には適用しない。

### 決めたことのメモ

`~/agent-desk/decisions/<itemのファイル名>.md` に問い・決定・理由、調査範囲・成果の書き先や実装移行の指示を残す。
未回答・無関係な依頼は除く。
変更は過去の判断を残し日付付きで追記する。

### OKの記録

Issueごとに `attempts` に `approved` を記録する。
[台帳の定型処理](state-tool.md#予定と自律委任)で未使用の予定と有効なOKを確認し、有効な間は翌日も聞き直さない。

### 新規起動する件数

枠は `limits.max_waiting_reviews` から `running` の件数を引き、下限は0。
[PRのある項目](item.md#prのある項目)は枠を使わない。
本人の件数指定を優先し、曖昧なら聞き返して確定後に `amount` に短く記録する。
指定に対する起動数は最新の予定以降の `launch_requested` を数える。

### 追加分と外れた仕事

- 枠が増えたら追加分を `planned` に記録し、対象と成果物を示してOKを聞く。
  OK済みの分は繰り返さない。
- 未使用の予定が `ready` を外れるか[起動の確認](#起動の確認)を通らなくなれば、`plan_cancelled` に変化を書き、明日は始めないと返す。

### 返事がなかった日

`no_reply: true` の翌早朝、予定にも返事がなかったと確認できた場合だけ自動承認する。
その予定の未使用の `planned` でOKも取り消しもない項目に `approved`（`返事なし`）を記録する。
対象・件数が曖昧な返事なら元の推奨も保留する。
Calendarで退勤予定を確認した日や退勤時刻の返事があった日はOKのない項目を始めない。

## 起動の確認

`ready` を予定に載せる前と起動直前に順に確認する。
通らなければ原則 `needs_decision` とし、状態変更を `attempts` に記録して次の項目へ進む。

1. `worker_thread` が空か。
   別PRのworkerは終了と成果を確認して履歴へ移す。
   既存なら新規起動せず[続行](continue.md)の `resume` として扱う。
2. Issue側と実装先に関連するopen PRがなく、本人以外の担当者もいないか。
   `planned` のnoteが `launch 指定` で始まれば担当者の確認を省く。
   `launch 指定 引き継ぎ` ではさらに台帳のPRだけを重複確認から外す。
3. `harnexus-crew state`（引数なし）に同じIssueの別の起動がないか。
   taskIdの別表記（`#456`・`456` など）とdocumentRefsのIssue URLも調べる。
   自律委任の終了と成果を確認済みで、起動中・稼働中のworkerがいない過去の起動は重複に数えない。
4. 積み先PR以外の依存先はすべて完了しているか。
   未完の依存先は `ready` のまま `next_action` に記す。
   `sources` のクエリにも `add` にも当たらないIssueは、有効なOKに `担当外でOK` が必要。
   追加候補の提示と承認前の検証に限り、本人担当の親配下で未割当ならこのOKを要しない。
5. `codex_app__list_projects` を一度呼び、`git remote get-url origin` が[実装先](item.md#implementation_repo)に一致するprojectが一つだけあるか。
6. 積み先（起動直前は `planned` のnote）が[段数と積み先](../../task-session-launch/references/stacking.md#段数と積み先)を満たすか。
   外れたら `plan_cancelled` で閉じ、次の予定で決め直す。

## 起動の手順

早朝に最新の予定・追加分・明示依頼の未使用の `planned` かつ[OK済み](#okの記録)を、[枠内](#新規起動する件数)で優先順に1件ずつ扱う。
未承認・枠超過は[朝の後始末](schedule.md#前日以前の後始末)まで残す。
`ready` でなければ `plan_cancelled` に変化を書く。
ただし `引き継ぎ` は `review_ready` で該当PRがopenなら対象とする。
[起動の確認](#起動の確認)を通らなければ確認番号を添えて予定を閉じる。

1. [自律委任の一覧](../SKILL.md#自律委任中の仕事を除く)を取り直し、委任中を飛ばす。
   台帳と同名の `requests/<file>.json` を[起動依頼JSON](../../task-session-launch/references/request.md)に従って作る。
   - taskIdはkeyから `gh:` を除くか `manual:` を `manual/` に変える。
   - documentRefsは子Issue、umbrella Issue、積み先か引き継ぐPRのURL、[決定メモ](#決めたことのメモ)の絶対パスの順で該当分を渡す。
     調査では最後に[調査の進め方](../../task-worker/references/research.md)の絶対パスを加える。
   - completionTargetは[到達点](item.md#completion_target)、projectIdは確認5の結果、displayNameは子Issueの題名か手動依頼の要約とする。
   - startingBranchは承認時の積み先か実装先で引き継ぐPRがある場合だけ、そのhead branchを渡す。
     `gh pr view <番号> --repo <owner>/<repo> --json headRefName` で取得する。
2. [起動前の確認・記録](state-tool.md#起動)を通す。
3. [task-session-launch](../../task-session-launch/SKILL.md)の手順3・4で起動する。
   `planned` のnoteの指定だけを `--model`・`--thinking` に渡す。
   同じIDでも依頼変更で拒否される場合がある。
   既存workerなら対象PR・作業branch・進捗を照合し、一致して停止中なら[続行](continue.md)、不一致なら送らず `needs_decision` とする。
4. 成功時は `threadId` を `worker_thread` と `launched` のnoteに保存し、待たずに次へ進む。
5. サンドボックス外での実行を拒否されたら[起動拒否を記録](state-tool.md#起動)し、その回の起動・送信を打ち切る。
   それ以外の失敗・結果不明・指定モデルとの不一致も再実行せず、`needs_decision` の `next_action` にAppでの確認事項を書く。
