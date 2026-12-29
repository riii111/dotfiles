# Cloud 開発環境

`dot_codex/skills` と `.chezmoitemplates/agents-common.md` を共通の配布元とする。Cloud では同じ dotfiles commit を用意し、各セットアップを実行する。CLI の commit はセットアップの `HARNEXUS_CREW_REV` で固定する。

| 環境 | SKILL と開発ルール | CLI と hook |
| --- | --- | --- |
| ローカル | chezmoi で `~/.codex/skills` と `~/.codex/AGENTS.md` に適用 | Nix と chezmoi の管理対象を使う |
| Claude Code Cloud | `scripts/cloud-setup.sh` が `~/.claude/skills` と `~/.claude/CLAUDE.md` に配置 | 同スクリプトが CLI と `~/.claude/settings.json` の hook を用意し、SessionStart で更新する |
| Codex Cloud | `scripts/codex-cloud-setup.sh` が `~/.agents/skills` と `~/.codex/AGENTS.md` に配置 | 同スクリプトが CLI と `~/.codex/hooks.json` を用意する。CLI での読み込みとチャットでの自動発火は下記参照 |

Cloud のセットアップには Linux x86_64、Git、Python と GitHub への接続が必要。CLI を設置する `~/.local/bin` を Cloud の PATH に含める。Codex の初回セットアップは既存の同名 SKILL、`task.json`、`hooks.json`、`AGENTS.md`、hook 本体があるか、CLI の版が異なるか不明なら停止する。新しい環境で実行し、セットアップが表示する dotfiles commit と CLI commit を記録する。`-dirty` は未コミット変更を含むことを示す。SKILL は HOME で共有し、各 checkout に書き込まない。

### Codex Cloud の初期設定

環境の Setup script に以下を追加する。作業リポジトリから独立して dotfiles の既定ブランチを取得する。初回に `codex`、`flock` と GitHub への接続が必要。セットアップと作業の両方で同じ HOME を使う。

```sh
(
  set -eu
  cd "$HOME"
  src=$(mktemp -d)
  trap 'rm -rf "$src"' EXIT
  git clone -q --depth 1 https://github.com/riii111/dotfiles.git "$src"
  PR_LANGUAGE=ja PR_LANGUAGES='riii111=en' bash "$src/scripts/codex-cloud-setup.sh"
)
```

「設定 → パーソナライズ → カスタム指示 → Codex」に [persona-codex.md](../../.chezmoitemplates/persona-codex.md)、[agents-common.md](../../.chezmoitemplates/agents-common.md) の内容と以下を追加する。既存の指示は残す。個人設定は VM の更新とは別に保存され、原文を変更したときは再反映が必要。

```text
Cloud では作業前に ~/.agents/skills の該当する SKILL.md を読み、明示呼び出し専用の指定を守る。
hook の自動発火を前提にせず、履歴変更・削除・外部送信・依存追加前に ~/.local/share/dotfiles-cloud/current/check コマンド 引数... で検査する。拒否なら実行せず、承認が必要なら確認する。検査できない場合も許可とみなさない。
```

`check` は引数を実行せず、単一のコマンドを CLI の rules と PreToolUse の両方で調べる。例は `~/.local/share/dotfiles-cloud/current/check gh pr comment --help`。終了値 2 は拒否、1 は要確認または検査失敗。0 は両方で拒否・要確認がなかった場合で、ホストの承認は別途必要。パイプや連結したシェル式、MCP の操作を一括で検査する機能はない。チャット全体への強制力はない。

両 Cloud は同じ PR 言語設定を使う。Claude の hook は MoonBit 本体と core を GitHub Releases から、async を固定 commit の `codeload.github.com` から取得する。各アーカイブの SHA-256 を照合し、ローカルの MoonBit workspace でビルドする。

Claude の MoonBit 版 CLI は、セットアップが固定ツールチェーンと core を GitHub Releases から取得し、SHA-256 を検証してビルドする。既定の CLI commit は `crew.sh` に固定されている。Claude Code Cloud で新 CLI を使う場合も `HARNEXUS_CREW_TOOLCHAIN=moon` と同じ commit を指定する。Codex は main の Actions が固定入力からビルド・検査して公開した Linux x86_64 用バイナリを使用する。ビルド入力を変更する PR は Ready for review 後、読み取り専用の Actions で同じビルドを検証する。ネットワーク制限では `github.com` と `release-assets.githubusercontent.com` を許可する。Codex の更新には Linux の `flock` も必要。

### 委任済みの個人PRマージ

Codex Cloud は `/usr/bin/gh` を固定した `codex-personal-merge` を `~/.local/bin`（または指定した prefix）に配置する。`/usr/bin/gh` が実行できない環境ではセットアップを停止する。専用 CLI の絶対パスだけを実行ルールに追加する。local の Nix 版と同じ入力・SHA 照合を使う。既存の汎用マージ禁止は維持する。

CLIが動くにはCloud側で `gh` の認証・ネットワーク・書き込み権限が必要。セットアップは認証情報を新規に配布しない。管理チャットの実行許可は別途ホストに依存する。

マージを実行せずに、専用 CLI の配置と実行許可を確認できる。

```sh
command -v codex-personal-merge
~/.local/share/dotfiles-cloud/current/check ~/.local/bin/codex-personal-merge
```

1 行目でセットアップ先の絶対パスを確認し、prefix を変更した場合は 2 行目にもそのパスを指定する。
`rules: allow, hook: unmatched` は、実行ルールが許可し、PreToolUse に該当する制限がないことを示す。

### Codex Cloud の hook 信頼設定

セットアップ前に `codex app-server` を使える Codex CLI を PATH に追加する。動作確認版は `0.172.0-alpha.2`。設定先は `~/.codex` で、セットアップ中に起動する App Server もこのディレクトリを使う。

`scripts/codex-cloud-setup.sh` は `hooks.json` の生成後、CLI の [`/hooks` と同じ手順](https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/tui/src/hooks_rpc.rs#L64-L99) で信頼設定を保存する。

1. 専用の状態ディレクトリで取得した `hooks/list` から、生成したユーザー設定の `SessionStart`、`PreToolUse`、`PermissionRequest` を照合する。コマンド、matcher、タイムアウトなどが一致する有効な定義が各1件必要。プロジェクトやプラグインの hook は信頼対象外。
2. `config/batchWrite` で対象の `currentHash` を `~/.codex/config.toml` の `hooks.state` に `trusted_hash` として保存する。既存の他の設定は保持する。ハッシュは環境ごとに取得する。
3. 別の App Server を起動して3件の `trustStatus` が `trusted` なら `Codex CLI: SessionStart, PreToolUse and PermissionRequest trusted` と表示する。

CLI がない場合は配置前に停止する。信頼設定が失敗した場合（60秒のタイムアウトを含む）は直前の世代へリンクを戻す。CLI が既に保存した設定は残る。配置済みの現行形式の環境で信頼設定だけを再確認・追加する場合は、配布元と `current/refresh.sh`、`current/hooks/agent-hooks` の内容を確認し、dotfiles のルートで以下を実行する。

```sh
python3 scripts/cloud-setup/codex-settings.py --trust-only "$HOME/.local/share/dotfiles-cloud"
```

この操作は `hooks.json` が生成予定の内容と異なる場合に停止する。コマンド定義の信頼は、参照先の実行ファイルの改変検知を保証しない。

### Codex Cloud チャットでの観測結果

dotfiles `cff9799e`、Codex CLI `0.172.0-alpha.2` の Cloud VM で、起動済みチャットから当時の2件の hook（PreToolUse と PermissionRequest） を `untrusted` から `trusted` に変更し、別の CLI プロセスでも保存結果を確認した。変更前は観測用ラッパー、変更後は定義を変えずに Linux の inotify で `agent-hooks` のオープンを監視した。変更後の試験の前後に判定器を直接起動し、どちらも監視で検出できた。

| チャットでの操作 | 信頼設定後の結果 |
| --- | --- |
| `git status --short` | 成功。hook の起動記録なし |
| `gh pr comment --help` | ヘルプを表示。拒否も起動記録もなし。投稿なし |
| 信頼条件を満たす一時 checkout で承認要求付きの `git status --short` | 成功。hook の起動記録なし |

同じ入力を判定器に直接渡すと、コメント操作は `deny`、承認要求は `allow` だった。チャットからの自動発火は信頼設定の前後とも観測できなかった。`reloadUserConfig` は [呼び出した App Server が管理するスレッド](https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/app-server/src/request_processors/config_processor.rs#L434-L458) を更新する。起動済みの管理チャットが設定を読み直したか、発火しなかった原因、セットアップ済みの新規チャットでの挙動は未確認。別の新規チャットでは初期状態で設定・バイナリとも存在せず、発火の測定はできなかった。

### Codex の起動時更新

キャッシュを再利用する環境ではチャット起動前の Maintenance script を優先し、以下を一度登録する。#407 の旧形式は新しい環境で初期設定を実行する。#409 の環境では更新成功後に旧 checkout 内の管理リンクだけを取り除く。

```sh
"$HOME/.local/share/dotfiles-cloud/current/refresh.sh" || echo "更新失敗。旧版を使用します。refresh.log を確認してください" >&2
```

セットアップは同じ処理を SessionStart（起動・再開）にも登録する。CLI の信頼設定もセットアップで行う。管理された Cloud チャットでの自動発火は未確認。どちらの起動経路も使えない場合は自動更新されない。起動後の変更は読み込み済みの指示や SKILL にすぐ反映されないことがある。

更新時は `https://github.com/riii111/dotfiles.git`（初回に `DOTFILES_REPO` で変更可）の既定ブランチから最新版を取得するため、信頼できる配布元のみ指定する。配布入力が変わらなければ導入済み世代を検査し、確認した commit を `refresh-seen` に記録する。SKILL や指示だけが変わった場合は既存バイナリを再利用する。バイナリの入力が変わった場合は、入力の識別子に対応する公開 Release の SHA-256 を照合して取得する。Release とそのチェックサムは main の書き込み権限を持つ配布元を信頼する。Codex では Crew の固定リポジトリ・commit を変更できず、ローカルでの暗黙のビルドは行わない。Release の公開待ちや取得・検証失敗時は旧版が残る。結果は `~/.local/share/dotfiles-cloud/refresh.log` と `current/revision` で確認する。`current/revision` は配置した世代の commit、`refresh-seen` の最終行は同じ配布入力と確認した後続 commit を示す。管理対象はリンクで配置し、リンク先のファイルを直接編集すると更新は停止する。個人の SKILL は別名で置く。

Claude Code Cloud の Harnexus チャットで選んだ SKILL は、Cloud 側の `~/.claude/skills/<名前>/SKILL.md` に解決する。配置されていない名前は Cloud 側で読めない。Codex Cloud は `~/.agents/skills` を利用するが、セットアップ後に作った SKILL が同じセッションの選択欄と明示呼び出しに反映されるかは未確認。

## local と Cloud で確認した差

Cloud VM の新しい HOME で、local 用は chezmoi の personal 設定（`tests/chezmoi/personal.toml`）、Cloud 用は各 setup を実行して比較した。本人の Mac と Claude Code サービス上のセッションは未測定。Codex CLI は 0.172.0-alpha.2。

| 項目 | 実行結果と利用条件 |
| --- | --- |
| 指示とプロンプト | checkout の `AGENTS.md` は repo 固有。個人の指示は setup が生成する `~/.codex/AGENTS.md` または `~/.claude/CLAUDE.md` から読む。初期状態の検証 VM に個人の AGENTS.md はなかった。Codex の Issue 候補ルール、worker・reviewer のテンプレート、PR 校正基準を同じ配布元から取得する。両 Cloud のテンプレートの配置先は `harnexus-crew check`、モデル指定は `$XDG_CONFIG_HOME/harnexus/models.json`（既定は `~/.config` 以下）で確認できる。 |
| skills | 新規構築時に checkout 内の `dot_codex/skills/` を列挙し、[local 専用の例外](local-only-skills.list) を除いてディレクトリ単位で配布する。通常の skill や配下の script・参照資料の追加、変更、削除に配布リストの更新は不要。検証時の対象は26件。Codex CLI の `skills/list` で検出でき、Claude 側からも同じファイルを読める。Issue 検証コマンドと関連文書も配置する。明示呼び出しや、既に開いている Cloud チャットの選択欄への反映は未確認。 |
| 除外した skills | `macos-storage-triage` は macOS、`rex-agent-chat`・`cloud-session` はホストのアプリ、`permission-analyze`・`task-discovery`・`work-retro` は端末のログや台帳、`alert-check`・`deploy-preflight` は業務のツール・認証に依存する。local 側でも personal/work で構成が変わる。配布済みの `task-dispatch` で自動起動まで行うには本人の台帳とホスト側の機能が別途必要。 |
| Codex hooks | Cloud のセットアップは SessionStart・PreToolUse・PermissionRequest を信頼し、CLI の再起動後にも確認する。管理チャットでの観測結果は上記参照。local の PostToolUse は作成した PR をホストの監視へ登録するため、Cloud への配布対象外。 |
| Claude hooks | local の PR 校正用 prompt hook は、Cloud でも同じ校正テキストを指示から読める。Cloud の設定では PreToolUse の検査、UserPromptSubmit の返信規約、PostToolUse の PR 署名処理、SessionStart の認証・更新を生成する。local の worktree 初期化、権限ログ、自律委任の承認は端末の状態に依存する。Claude 本体による発火は未確認。 |
| コマンドと権限 | Codex の `prompt`・`forbidden` は [共通ルール](../../dot_codex/rules/command-constraints.rules) を読む。`codex execpolicy check` で両方とも `gh pr comment` は forbidden、`curl` は prompt。local の `gh pr view` は allow、Cloud 配布分では一致なし。最終判断はホストの sandbox と承認設定による。Claude は local の permissions から端末パスに依存する項目を除いて生成する。 |
| ツールとスレッド | 初期 VM には Git・gh・rg があり、fd・yq・gh-loupe・Nix・pr-wake はなかった。ファイル名検索は `rg --files`、GitHub 読み取りは接続済み GitHub ツールで行える。独立したスレッドを新規作成・送信するツールは検証した Cloud チャットに存在しなかった。同一タスクの reviewer 起動と再レビューは利用できた。 |

### 通信先

- **セットアップ**では `github.com`（dotfiles・Crew・固定リリース）、`release-assets.githubusercontent.com`、`codeload.github.com`を利用する。実際に Crew と agent-hooks を取得・ビルドした。Claude の例のように setup スクリプトを URL から起動する場合は `raw.githubusercontent.com` も必要。
- **GitHub の作業**では Git over HTTPS は `github.com`、gh は `api.github.com` を使う。この VM では通常 sandbox の Git fetch が接続エラー、承認経路の fetch と `gh api user` は成功。接続済みの GitHub ツールには別の認証・権限が適用される。
- **local Claude の sandbox** は上記のうち GitHub・GitHub API に加えて `registry.npmjs.org`、`pypi.org`、`proxy.golang.org`、`results-receiver.actions.githubusercontent.com`、`chatgpt.com` を列挙する。Claude Cloud の認証用設定例には `chatgpt.com`、`*.chatgpt.com`、`auth.openai.com`、`api.openai.com` がある。実際のサービス認証、各プロジェクトの追加 registry、VPN 内の接続先は未検証。これらのドメインの許可は Cloud 環境の管理設定で行う。

管理されたセッションでは、環境のセットアップ段階で HOME に書き込み、次のセッションで利用する。検証時の通常シェルは実 HOME と `/workspace/.agents` が書き込み制限付きだった。隔離 HOME での成功は現在のチャットへの適用を意味しない。

## 実環境での確認

使い捨ての Cloud 環境で、対象コミットと製品・CLI の版を記録する。実環境の hook 発火と、判定バイナリを直接呼んだ結果は別に記録する。

1. Codex ではまず Linux の inotify で実行ファイルを監視し、試験の前後で直接実行の検出を確認する。イベント別の判定が必要なら一時的な観測用ラッパーを用意し、イベント名と判定のみを保存して元の `agent-hooks` に入力を渡す。入力本文や環境変数は保存しない。設定を作業用環境に限ってラッパーへ向け、変更したコマンド定義の信頼状態を確認して hook を読み直す。試験後は元の設定に戻す。
2. 一時 Git リポジトリで `git status --short` を実行し、PreToolUse が発火して処理が通ることを確認する。`gh pr comment --help` を実行し、投稿せずに hook の拒否を確認する。hook が動かなくても対象ファイルやリモートに変更が生じない条件にする。
3. Codex の PermissionRequest は承認が必要な操作でのみ発火する。信頼済みの一時 checkout で `git status --short` を承認要求付きで実行し、イベントと許可を観測する。通常の実行でイベントが出ないことも区別する。承認経路がない環境では未検証と記録する。
4. 新規・再開した各 Cloud で `task-worker` と `task-review-cycle` の本文と参照ファイルを確かめ、固定 base/head の独立レビューを実行する。Codex Cloud は同じ VM のサブエージェントを使い、Claude Code Cloud は `harnexus-crew` の固定 commit を確かめて別の Codex CLI を使う。Claude の選択 SKILL と Codex の選択欄・明示呼び出しも確認する。

Claude Code Cloud の独立レビューは実環境で未確認。
