# Cloud 開発環境

`dot_codex/skills` と `.chezmoitemplates/agents-common.md` を共通の配布元とする。Cloud では同じ dotfiles commit を用意し、各セットアップを実行する。CLI の commit はセットアップの `HARNEXUS_CREW_REV` で固定する。

| 環境 | SKILL と開発ルール | CLI と hook |
| --- | --- | --- |
| ローカル | chezmoi で `~/.codex/skills` と `~/.codex/AGENTS.md` に適用 | Nix と chezmoi の管理対象を使う |
| Claude Code Cloud | `scripts/cloud-setup.sh` が `~/.claude/skills` と `~/.claude/CLAUDE.md` に配置 | 同スクリプトが CLI と `~/.claude/settings.json` の hook を用意し、SessionStart で更新する |
| Codex Cloud | `scripts/codex-cloud-setup.sh <対象リポジトリ>` が `.agents/skills` と `~/.codex/AGENTS.md` に配置 | 同スクリプトが CLI と `~/.codex/hooks.json` を用意する。CLI での読み込みとチャットでの自動発火は下記参照 |

Cloud のセットアップには Linux x86_64、Git、Python、hook ビルド用のネットワークが必要。CLI を設置する `~/.local/bin` を Cloud の PATH に含める。Codex の初回セットアップは既存の同名 SKILL、`task.json`、`hooks.json`、`AGENTS.md`、hook 本体があるか、CLI の版が異なるか不明なら停止する。新しい環境で実行し、セットアップが表示する dotfiles commit と CLI commit を記録する。`-dirty` は未コミット変更を含むことを示す。対象リポジトリに生成された SKILL は未追跡ファイルになるため、成果に含める前に確認する。

```sh
export PATH="$HOME/.local/bin:$PATH"
PR_LANGUAGE=ja PR_LANGUAGES='riii111=en' bash ./scripts/codex-cloud-setup.sh "$PROJECT_DIR"
cd "$PROJECT_DIR"
printf '%s' '{"tool_input":{"command":"gh pr create --draft --repo riii111/dotfiles"}}' | agent-hooks pr-format-preflight
```

上の例は dotfiles checkout で開始し、`PROJECT_DIR` に対象 checkout の絶対パスを指定する。両 Cloud は同じ PR 言語設定を使う。hook のビルドには `cli.moonbitlang.com`、`download.mooncakes.io` とそのリダイレクト先（現在は `d251robtodj7m8.cloudfront.net`）への HTTPS 接続も必要。

MoonBit 版の CLI は、セットアップが固定ツールチェーンと core を GitHub Releases から取得し、SHA-256 を検証してビルドする。ネットワーク制限では `github.com` と `release-assets.githubusercontent.com` を許可する。既定の CLI commit は `crew.sh` に固定されている。Claude Code Cloud で新 CLI を使う場合も `HARNEXUS_CREW_TOOLCHAIN=moon` と同じ commit を指定する。Codex の更新には Linux の `flock` も必要。

### Codex の起動時更新

旧版で構築した環境は一度だけ新規に作り直し、上のセットアップを環境の初期化時に実行する。対象 checkout は同じ絶対パスで使う。キャッシュ再利用時に Maintenance script を指定できる環境では、以下をその欄に一度登録する。チャットへの貼り付けは不要。

```sh
"$HOME/.local/share/dotfiles-cloud/current/refresh.sh" || echo "更新失敗。旧版を使用します。refresh.log を確認してください" >&2
```

セットアップは同じ処理を SessionStart（起動・再開）にも登録する。CLI は `/hooks` で内容を確認し信頼した場合に実行する。管理された Cloud チャットでの自動発火は未確認。どちらの起動経路も使えない場合は自動更新されない。起動後の変更は読み込み済みの指示や SKILL にすぐ反映されないことがある。

更新時は `https://github.com/riii111/dotfiles.git`（初回に `DOTFILES_REPO` で変更可）の既定ブランチから最新版のセットアップを取得して実行するため、信頼できる配布元のみ指定する。取得・ビルドに失敗すると旧版が残る。結果は `~/.local/share/dotfiles-cloud/refresh.log` と `current/revision` で確認する。管理対象はリンクで配置し、リンク先のファイルを直接編集すると更新は停止する。個人の SKILL は別名で置く。

Claude Code Cloud の Harnexus チャットで選んだ SKILL は、Cloud 側の `~/.claude/skills/<名前>/SKILL.md` に解決する。配置されていない名前は Cloud 側で読めない。Codex Cloud は `.agents/skills` を利用するが、セットアップ後に作った SKILL が同じセッションの選択欄と明示呼び出しに反映されるかは未確認。

## local と Cloud で確認した差

Cloud VM の新しい HOME で、local 用は chezmoi の personal 設定（`tests/chezmoi/personal.toml`）、Cloud 用は各 setup を実行して比較した。本人の Mac と Claude Code サービス上のセッションは未測定。Codex CLI は 0.172.0-alpha.2。

| 項目 | 実行結果と利用条件 |
| --- | --- |
| 指示とプロンプト | checkout の `AGENTS.md` は repo 固有。個人の指示は setup が生成する `~/.codex/AGENTS.md` または `~/.claude/CLAUDE.md` から読む。初期状態の検証 VM に個人の AGENTS.md はなかった。Codex の Issue 候補ルール、worker・reviewer のテンプレート、PR 校正基準を同じ配布元から取得する。両 Cloud のテンプレートの配置先は `harnexus-crew check`、モデル指定は `$XDG_CONFIG_HOME/harnexus/models.json`（既定は `~/.config` 以下）で確認できる。 |
| skills | 新規構築時に checkout 内の `dot_codex/skills/` を列挙し、[local 専用の例外](local-only-skills.list) を除いてディレクトリ単位で配布する。通常の skill や配下の script・参照資料の追加、変更、削除に配布リストの更新は不要。検証時の対象は26件。Codex CLI の `skills/list` で検出でき、Claude 側からも同じファイルを読める。Issue 検証コマンドと関連文書も配置する。明示呼び出しや、既に開いている Cloud チャットの選択欄への反映は未確認。 |
| 除外した skills | `macos-storage-triage` は macOS、`rex-agent-chat`・`cloud-session` はホストのアプリ、`permission-analyze`・`task-discovery`・`work-retro` は端末のログや台帳、`alert-check`・`deploy-preflight` は業務のツール・認証に依存する。local 側でも personal/work で構成が変わる。配布済みの `task-dispatch` で自動起動まで行うには本人の台帳とホスト側の機能が別途必要。 |
| Codex hooks | CLI の `hooks/list` は local の PreToolUse・PermissionRequest・PostToolUse、Cloud の前二者と SessionStartを列挙した。新しい HOME ではすべて `untrusted`。CLI の手順は再起動して `/hooks` で信頼する。判定器に入力すると `git status --short` は通り、`gh pr comment` は拒否された。管理されたチャットがこれを起動したかは未確認。local の PostToolUse は作成した PR をホストの監視へ登録するため、Cloud への配布対象外。 |
| Claude hooks | local の PR 校正用 prompt hook は、Cloud でも同じ校正テキストを指示から読める。Cloud の設定では PreToolUse の検査、UserPromptSubmit の返信規約、PostToolUse の PR 署名処理、SessionStart の認証・更新を生成する。local の worktree 初期化、権限ログ、自律委任の承認は端末の状態に依存する。Claude 本体による発火は未確認。 |
| コマンドと権限 | Codex の `prompt`・`forbidden` は [共通ルール](../../dot_codex/rules/command-constraints.rules) を読む。`codex execpolicy check` で両方とも `gh pr comment` は forbidden、`curl` は prompt。local の `gh pr view` は allow、Cloud 配布分では一致なし。最終判断はホストの sandbox と承認設定による。Claude は local の permissions から端末パスに依存する項目を除いて生成する。 |
| ツールとスレッド | 初期 VM には Git・gh・rg があり、fd・yq・gh-loupe・Nix・pr-wake はなかった。ファイル名検索は `rg --files`、GitHub 読み取りは接続済み GitHub ツールで行える。独立したスレッドを新規作成・送信するツールは検証した Cloud チャットに存在しなかった。同一タスクの reviewer 起動と再レビューは利用できた。 |

### 通信先

- **セットアップ**では `github.com`（dotfiles・Crew・固定リリース）、`release-assets.githubusercontent.com`、前述の MoonBit 配布先を利用する。実際に Crew と agent-hooks を取得・ビルドした。Claude の例のように setup スクリプトを URL から起動する場合は `raw.githubusercontent.com` も必要。
- **GitHub の作業**では Git over HTTPS は `github.com`、gh は `api.github.com` を使う。この VM では通常 sandbox の Git fetch が接続エラー、承認経路の fetch と `gh api user` は成功。接続済みの GitHub ツールには別の認証・権限が適用される。
- **local Claude の sandbox** は上記のうち GitHub・GitHub API に加えて `registry.npmjs.org`、`pypi.org`、`proxy.golang.org`、`results-receiver.actions.githubusercontent.com`、`chatgpt.com` を列挙する。Claude Cloud の認証用設定例には `chatgpt.com`、`*.chatgpt.com`、`auth.openai.com`、`api.openai.com` がある。実際のサービス認証、各プロジェクトの追加 registry、VPN 内の接続先は未検証。これらのドメインの許可は Cloud 環境の管理設定で行う。

管理されたセッションでは、環境のセットアップ段階で HOME と対象 checkout に書き込み、次のセッションで利用する。検証時の通常シェルは実 HOME と `/workspace/.agents` が書き込み制限付きだった。隔離 HOME での成功は現在のチャットへの適用を意味しない。

## 実環境での確認

使い捨ての Cloud 環境で、対象コミットと製品・CLI の版を記録する。実環境の hook 発火と、判定バイナリを直接呼んだ結果は別に記録する。

1. hook の一時的な観測用ラッパーを用意し、イベント名と判定のみを保存して元の `agent-hooks` に入力を渡す。入力本文や環境変数は保存しない。設定を作業用環境に限ってラッパーへ向け、製品の仕様に従い hook を読み直す。
2. 一時 Git リポジトリで `git status --short` を実行し、PreToolUse が発火して処理が通ることを確認する。`gh pr comment --help` を実行し、投稿せずに hook の拒否を確認する。hook が動かなくても対象ファイルやリモートに変更が生じない条件にする。
3. Codex の PermissionRequest は承認が必要な操作でのみ発火する。信頼済みの一時 checkout で `git status --short` を承認要求付きで実行し、イベントと許可を観測する。通常の実行でイベントが出ないことも区別する。承認経路がない環境では未検証と記録する。
4. 新規・再開した各 Cloud で `task-worker` と `task-review-cycle` の本文と参照ファイルを確かめ、固定 base/head の独立レビューを実行する。Codex Cloud は同じ VM のサブエージェントを使い、Claude Code Cloud は `harnexus-crew` の固定 commit を確かめて別の Codex CLI を使う。Claude の選択 SKILL と Codex の選択欄・明示呼び出しも確認する。

Claude Code Cloud の独立レビューは実環境で未確認。
