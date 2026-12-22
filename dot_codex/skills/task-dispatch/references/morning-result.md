# 朝報用の結果

担当した作業の最終回答に、次の形式を1行で添える。
これは朝報での分類に使う記録であり、GitHubへの投稿やマージの許可ではない。

```text
朝報結果: {"outcome":"completed","question":null,"questionKind":null,"commit":"0123456789abcdef0123456789abcdef01234567","tests":{"status":"passed","evidence":"実行したテストと結果"}}
朝報結果: {"outcome":"stopped","question":"本人に必要な操作","questionKind":"action","reason":"停止した理由"}
```

`outcome` は依頼された到達点の達成時に `completed`、未達で作業を止めた場合に `stopped` とする。
`question` は本人に必要な判断や操作を1行で書き、なければ `null` とする。
`questionKind` は判断なら `decision`、操作なら `action`、問いがなければ `null` とする。
実装・検証・ローカルコミットまでの依頼を達成した場合、`commit` に対象の40桁SHAを入れる。
`tests` は依頼範囲のテスト結果を `status`（`passed`・`failed`・`not_run`）と、実行したテストや未実施の理由を記した `evidence` で表す。
停止時は `reason` に理由を入れる。
形式の記録に加え、結果・検証・残る判断は通常どおり最終回答に書く。
