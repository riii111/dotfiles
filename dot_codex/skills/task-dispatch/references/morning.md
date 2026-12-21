# 朝の報告画面

朝の報告の対象を確定した後、Codex内ブラウザが使える場合に開く。
画面を開けない場合は報告本文をチャットに返す。
選択した対象だけを保存し、別の関連IssueやPRを追加しない。

## 準備と表示

1. 通常の朝報を記録し、`runs/morning/` を作ってから `runs/morning/<報告スレッドID>-report.json` を作る。
   `reportThread` には実行環境の `CODEX_THREAD_ID` を使う。
   各行は本人の依頼に含まれた台帳の `key` と、報告で確認済みの情報だけを使う。
   詳細には本人の判断に必要な差分・制約・根拠を要約する。
   `question` は本人宛ての未解決の問いがある場合だけ指定する。
   `dependencies` は明示的に確認できた依存先のうち、この報告に含まれる項目の `key` だけを先行順に入れる。
   項目がなければ空配列にする。
2. 次のコマンドをサンドボックス外で実行し、出力されたURLをこのチャットのCodex内ブラウザで開く。
   一覧の初回取得が終わるまで前回値を表示する。
   未取得があれば画面とチャットに示す。
3. 報告スレッドには対象件数と、画面を開いたことを短く伝える。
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
      "dependencies": []
    }
  ]
}
```

`detail`・`question`・`dependencies` は省略できる。
同じ台帳項目は一度だけ登録し、PRは台帳から取得する。
画面の更新は初回と本人の「更新」で行う。
回答は画面を開いている間に反映される。
取得失敗時は前回値と情報源ごとの最終確認時刻を示す。
担当の最新報告は取得した本文を表示し、未確認の次の担当は推測しない。
独立レビューの工程は、Crewの担当・PR・対象版が一致した記録だけを使う。

画面は端末内に限定し、スレッドごとの記録を `runs/morning/` に保存する。
端末やHarnexusを再起動した後は、同じ報告スレッドで上のコマンドを再実行して新しいURLを開く。
通信断などで送達が不明な依頼は、送信前の位置と依頼番号を元に履歴を照合する。
照合できなければ自動再送せず、元のチャットで確認する。
送信前と同じターンへ届いた場合は、回答内の依頼番号も一致したときだけ取り込む。
別の依頼番号が含まれる回答は、ターンが異なる場合も取り込まず確認を待つ。
送信先が自律委任の担当、または一意に確認できない担当なら送信を止め、下書きと担当を開くための案内を残す。
質問・修正依頼・既読・確認終了は、マージやGitHubへの投稿の許可ではない。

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
