# Codexでのマージ

本人の委任と対象全件・各head SHA・マージ可否の根拠・残る対応を確認する。
対象が曖昧なら保留し、変われば確認し直す。
自動マージは条件が揃うと再確認なしで実行される予約だと伝える。

## マージ先が `riii111` 所有と確定した場合

明示的な委任範囲では、[マージ判断の根拠](merge-evidence.md)と本人の許可を実行直前に照合し、操作ごとの確認を省いて専用CLIを使う。
最新headの独立レビューに合格していることを確認する。
自動マージで待つことを委任された必須CI等、GitHubが対象版について強制する条件だけは予約時点で未完でもよい。

localではNixで導入した `codex-personal-merge`、Cloudでは `command -v codex-personal-merge` で得た管理下の絶対パス（既定は `~/.local/bin/codex-personal-merge`）を使う。
汎用 `gh pr merge`・直接のAPI・GitHub連携を代替の実行経路にしない。
Cloudでは `~/.local/share/dotfiles-cloud/current/check` に配置先の絶対パスを渡して事前検査する。
単独コマンドとして実行し、JSONを標準入力に渡す。
ネットワークアクセスにsandbox外実行が必要なlocalでは `require_escalated` を指定する。
以下はlocalの例（Cloudではコマンド名を配置先の絶対パスに置き換える）。

```sh
codex-personal-merge <<'JSON'
{"repo":"riii111/REPO","operation":"merge","method":"squash","targets":[{"number":1,"head":"40桁のSHA"}]}
JSON
```

通常・積み上げは `merge`、自動マージの有効化は `auto`。
`riii111/dotfiles` で本人が対象PRの管理者マージを明示した場合に限り、`operation` に `admin` を指定する。
対象ごとに最新headの独立レビュー合格とSHAの一致を確認し、本人が許可した条件だけを省略する。
通常のマージ委任やCIの停滞だけでは管理者マージに切り替えない。
委任対象の未マージPRを下から順に全件指定し、最下段だけの委任ならその1件に限る。
照合後に下段のheadが変わる余地がある。
自動マージのSHA指定も予約時点の検証であり、更新後の未レビュー版がマージされない条件を確認できなければ予約しない。
実行できない場合はCLIの配置・実行ルール・ghの認証や通信・ホスト側の拒否のどれが阻害しているかを確認し、理由を報告して保留する。
無条件な権限変更や別経路での再実行はしない。

## それ以外・所有者不明

確認した対象全件・各head SHA・根拠・残る対応を本人に示し、操作ごとに確認する。
返事だけで直接実行せず、本人承認付きのGitHub連携を使う。
通常マージはhead SHAを指定し、自動マージでは固定できない点を伝える。
積み上げに対応する連携がなければ本人にGitHubの対象PRで操作を依頼する。

## 実行後

CLIの `completion: complete` は対象全件が指定headでマージ済みであることを示す。
`incomplete` の `remaining` は監視に引き継ぎ、各対象の `status` と最後の観測を確認する。
予約、head変更、取得不能、時間切れは完了ではない。
旧CLIには `completion` がなく、`verification: matched` はheadの一致だけを示すため、GitHubのPR読み取りで全件の状態を確認する。
結果不明なら再送せずGitHubを確認する。
