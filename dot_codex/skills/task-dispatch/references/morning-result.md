# 朝報用の結果

定時親から世代付きで起動された担当は、親への正式な返却に加え、[共通の作業報告](../../task-orchestration/references/work-report.md)に進捗と成果を記録する。
親による担当登録を確認できない場合は正式な返却を止めず、登録状況を親に伝える。
旧形式で起動された担当は従来どおり以下の形式を使う。

担当した作業の最終回答に、次の形式を1行で添える。
これは朝報での分類に使う記録であり、GitHubへの投稿やマージの許可ではない。

```text
朝報結果: {"outcome":"completed","questions":[],"commit":"0123456789abcdef0123456789abcdef01234567","tests":{"status":"passed","evidence":"実行したテストと結果"}}
朝報結果: {"outcome":"stopped","questions":[{"id":"login","kind":"action","text":"Google Cloudに再ログインする","reason":"認証が切れている","options":[],"notify":true,"recipient":"person"}],"reason":"認証待ち"}
朝報結果: {"outcome":"stopped","questions":[{"id":"source","kind":"decision","text":"収集方法を変更してよいですか？","reason":"現在の方法では対象を網羅できない","options":[{"text":"変更する","recommended":true,"reason":"対象を網羅できる"},{"text":"保留する","kind":"hold"}],"notify":true,"recipient":"person"},{"id":"review","kind":"decision","text":"レビューの基点を確認したい","reason":"候補が複数ある","options":[],"notify":true,"recipient":"coordinator"}],"reason":"判断待ち"}
```

`outcome` は依頼された到達点の達成時に `completed`、未達で作業を止めた場合に `stopped` とする。
`questions` は未処理の確認事項を一つずつ記録し、なければ空配列にする。
`id` はそのターン内で重複しない英数字・`_`・`-` の識別子とする。
`kind` は判断なら `decision`、操作なら `action` とする。
`text` は問いまたは操作、`reason` は判断に必要な理由とする。
`options` は判断の選択肢で、`recommended` とその `reason`、保留の `kind: hold` は必要な場合だけ指定する。
選択肢がなければ空配列にし、操作も空配列にする。
`notify` は操作完了を担当に知らせる必要があれば `true`、不要なら `false` とし、判断では `true` とする。
`recipient` は本人にしか決められない判断や操作なら `person`、任された範囲の手順相談なら `coordinator`、未判定なら `unknown` とする。
旧形式の `question` と `questionKind` は振り分け待ちとして扱う。
`commit` に検証対象の40桁SHAを入れる。
Draft PRの到達判定ではPRの現行headと照合する。
`tests` は依頼範囲のテスト結果を `status`（`passed`・`failed`・`not_run`）と、実行したテストや未実施の理由を記した `evidence` で表す。
停止時は `reason` に理由を入れる。
形式の記録に加え、結果・検証・残る判断は通常どおり最終回答に書く。
