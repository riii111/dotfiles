# 朝の報告画面

朝の報告の対象を確定した後、Codex内ブラウザが使える場合に開く。
画面を開けない場合は報告本文をチャットに返す。
選択した対象だけを保存し、別の関連IssueやPRを追加しない。

## 準備と表示

初回起動時は `gh` の認証を使って画面の固定版を取得し、以後はローカルのキャッシュを使う。

1. 通常の朝報を記録し、`runs/morning/` を作ってから `runs/morning/<報告スレッドID>-report.json` を作る。
   `reportThread` には実行環境の `CODEX_THREAD_ID` を使う。
   各行は本人の依頼に含まれた台帳の `key` と、報告で確認済みの情報だけを使う。
   `group` は作業内容を表す案件名にし、繰り越した時期や集計区分を含めない。
   詳細には本人の判断に必要な差分・制約・根拠を要約する。
   `question` は本人宛ての未解決の問いがある場合だけ指定する。
   判断理由が朝報にしかない場合は `questionReason` に必要な一文を指定する。
   `workerThread` と `workerTurn` はその問いを確認した担当とターンのIDを指定する。
   `questionKind` は判断なら `decision`、操作なら `action` を指定する。
   `dependencies` は明示的に確認できた依存先のうち、この報告に含まれる項目の `key` だけを先行順に入れる。
   項目がなければ空配列にする。
2. 次のコマンドをサンドボックス外で実行し、出力されたURLを控える。
3. 初回取得後に `reconcile-list` を実行し、保留の照合をこの統括役が引き取る。
   自動通知の送達が不明でも直接引き取る。
   各案件を `reconcile-claim` で記録し、担当の報告・コミット・検証結果を依頼範囲と照合して `assess` または `reconcile-stop` に結果を保存する。
   取得中と返った場合は初回取得が終わってから再実行する。
   照合後にURLをこのチャットのCodex内ブラウザで開き、未取得があれば画面とチャットに示す。
   報告スレッドには対象件数と、画面を開いたことを短く伝える。
   画面を閉じても下書き・送信記録・未読と除外は残る。

```sh
python3 ~/.codex/skills/task-dispatch/references/morning-report.py \
  --report "$HOME/agent-desk/runs/morning/$CODEX_THREAD_ID-report.json" start
```

```json
{
  "reportThread": "<CODEX_THREAD_ID>",
  "items": [
    {
      "key": "gh:owner/repo#123",
      "group": "案件名",
      "title": "本人が対象を見分けられる題名",
      "summary": "何が変わり、次に誰が何をするか",
      "detail": "判断に必要な差分と根拠",
      "question": "本人宛ての未解決の問い",
      "workerThread": "確認した担当のID",
      "workerTurn": "確認した担当のターンID",
      "questionKind": "decision",
      "dependencies": []
    }
  ]
}
```

`detail`・`question`・`questionReason`・`workerThread`・`workerTurn`・`questionKind`・`dependencies` は省略できる。
確認時の担当ターンと一致しない朝報時の問いは、現在の問いとして表示しない。
同じ台帳項目は一度だけ登録し、PRは台帳から取得する。
画面の更新は初回と本人の「更新」で行う。
回答は画面を開いている間に反映される。
取得失敗時は前回値と情報源ごとの最終確認時刻を示す。
担当の最新報告は取得した本文を表示し、未確認の次の担当は推測しない。
独立レビューの工程は、Crewの担当・PR・対象版が一致した記録だけを使う。

## PRの関係図

複数PRの関係図は、通常は朝報の台帳項目にあるPRだけを対象にする。
統括役が別途確定した対象を表示するときは、朝報JSONのトップレベルに `prGraph` を指定する。
指定時はその一覧だけを対象とし、先行URLも一覧内から選ぶ。
`stage` は統括役が確認済みの工程と対象headを記録し、省略できる。

```json
"prGraph": [
  {"url": "https://github.com/owner/repo/pull/101", "dependsOn": []},
  {"url": "https://github.com/owner/repo/pull/102", "dependsOn": ["https://github.com/owner/repo/pull/101"], "stage": {"head": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "label": "反映待ち"}}
]
```

一覧の更新で現在のPR・CIとブランチ関係を確認する。
実線は現在確認できたbaseとheadの関係、破線は明示された作業上の依存を表す。
取得不能や対象版の変更は未確認と表示する。
画面を開いてもGitHubの変更・マージ・予約は行わない。

画面は端末内に限定し、スレッドごとの記録を `runs/morning/` に保存する。
端末やHarnexusを再起動した後は、同じ報告スレッドで上のコマンドを再実行して新しいURLを開く。
新しい相談や回答は本文だけを担当へ送り、送達が不明な場合や送信前と同じターンが返った場合は、同じ本文の別の依頼と区別できないため自動照合・再送せず、担当チャットで確認する。
依頼番号を含む旧形式の送信は、送信前の位置と依頼番号を元に従来どおり照合する。
旧形式で送信前と同じターンへ届いた場合は、回答内の依頼番号も一致したときだけ取り込む。
旧形式で別の依頼番号が含まれる回答は、ターンが異なる場合も取り込まず確認を待つ。
送信先が自律委任の担当、または一意に確認できない担当なら送信を止め、下書きと担当を開くための案内を残す。
質問・修正依頼・既読・確認終了は、マージやGitHubへの投稿の許可ではない。

## 確認事項の振り分け

担当の確認事項は `question-list` で一覧し、本人にしかできない判断や操作以外を統括役が引き取る。
表示された `item`・`worker`・`turn`・`id` をそのまま指定する。
引き取り中も、同じ案件の本人宛ての問いは対応待ちに残る。

```sh
python3 ~/.codex/skills/task-dispatch/references/morning-report.py --report "$HOME/agent-desk/runs/morning/$CODEX_THREAD_ID-report.json" question-list
python3 ~/.codex/skills/task-dispatch/references/morning-report.py --report "$HOME/agent-desk/runs/morning/$CODEX_THREAD_ID-report.json" question-claim '<item>' '<worker>' '<turn>' '<id>'
python3 ~/.codex/skills/task-dispatch/references/morning-report.py --report "$HOME/agent-desk/runs/morning/$CODEX_THREAD_ID-report.json" question-reply '<item>' '<worker>' '<turn>' '<id>' < '<回答ファイル>'
python3 ~/.codex/skills/task-dispatch/references/morning-report.py --report "$HOME/agent-desk/runs/morning/$CODEX_THREAD_ID-report.json" question-escalate '<item>' '<worker>' '<turn>' '<id>' < '<確認事項JSON>'
```

回答は担当に届け、送達不明なら再送せず履歴を確認する。
本人へ差し戻すJSONは `morning-result.md` の確認事項と同じ形式で `kind`・`text`・`reason`・`options`・`notify` を指定する。

## 報告スレッドへの返事

「相談した」を受け取ったら、次で保存された質問と対象を読む。
未処理が1件なら番号は不要。
複数件なら表示された依頼番号を本人に確認する。
番号を指定するときは `team-read` の後ろに付ける。

```sh
python3 ~/.codex/skills/task-dispatch/references/morning-report.py \
  --report "$HOME/agent-desk/runs/morning/$CODEX_THREAD_ID-report.json" team-read
```

回答をまとめたら同じIDに保存し、同じ内容をチャットに返す。
保存済みの回答は画面にも未読で現れる。
本人が選んだ対象だけを相談の範囲とし、マージやGitHub投稿は行わない。

```sh
python3 ~/.codex/skills/task-dispatch/references/morning-report.py \
  --report "$HOME/agent-desk/runs/morning/$CODEX_THREAD_ID-report.json" team-reply <依頼番号> < <回答ファイル>
```

「担当を開いて <key>」を受け取ったら、同じ報告対象の台帳とCrewの起動記録を次のコマンドで再照合する。
一致した `thread` を `codex_app__navigate_to_codex_page` に渡す。
不一致・取得不能なら開かず理由を返す。

```sh
python3 ~/.codex/skills/task-dispatch/references/morning-report.py \
  --report "$HOME/agent-desk/runs/morning/$CODEX_THREAD_ID-report.json" worker-info '<key>'
```

## 旧形式の回答の補完

更新時の自動照合が失敗した案件は `reconcile-list` に残る。
統括役への通知は一度だけ試み、送達が不明でも自動再送しない。
通知を受けた統括役は `reconcile-claim` で引き取りを記録してから調べる。
通知を受けられない場合も、報告スレッドの統括役は `reconcile-list` を直接確認して引き取れる。
対象の `worker`・`turn` は一覧に表示された値をそのまま渡す（空文字も含む）。
照合できない場合は、阻害要因・次の担当・再開条件を `reconcile-stop` に保存する。

```sh
python3 ~/.codex/skills/task-dispatch/references/morning-report.py --report "$HOME/agent-desk/runs/morning/$CODEX_THREAD_ID-report.json" reconcile-list
python3 ~/.codex/skills/task-dispatch/references/morning-report.py --report "$HOME/agent-desk/runs/morning/$CODEX_THREAD_ID-report.json" reconcile-claim '<key>' '<worker>' '<turn>'
python3 ~/.codex/skills/task-dispatch/references/morning-report.py --report "$HOME/agent-desk/runs/morning/$CODEX_THREAD_ID-report.json" reconcile-stop '<key>' '<worker>' '<turn>' '対象テストの結果がないため、担当が再実行すると再開できる'
```

結果形式がない回答は、担当とターンを `worker-info` で確認し、報告と到達の根拠を照合してから補完する。
問いと到達点は別々に確認・保存できる。
続行後に依頼範囲が起動時と異なる場合は、同じ担当・ターンの依頼本文で範囲を確認し、`scope` の `kind`・`target`・`evidence` に結果と根拠を保存する。
照合できない場合は未確認のままにする。
`completed` ではコミットを実際の担当worktreeのHEAD・作業状態・リポジトリと照合し、依頼範囲のテスト成功とその根拠を `tests` に記録する。
コミットの一致だけからテスト成功を推定しない。
補完後に画面を更新すると、同じ担当・ターンだけに反映する。

```sh
printf '%s' '{"question":null}' | \
  python3 ~/.codex/skills/task-dispatch/references/morning-report.py \
  --report "$HOME/agent-desk/runs/morning/$CODEX_THREAD_ID-report.json" assess '<key>' '<worker>' '<turn>'
```
