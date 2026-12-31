# dotfiles の作業規約

- Skill の作成・変更には標準の `skill-creator` と [設計原則](docs/skill-design.md)を使う。
  CLI・hook などへ指示の責務を移す変更も含む。
- chezmoi の管理元を編集し、適用は変更対象に限定する。適用後は実ファイルと `chezmoi diff` を確認する。
- 変更後は `nix develop .#test -c ./bin/executable_dotctl test` を実行する。文書のみの変更では不要。
  `tests/ondemand/` はこれに含まれない。対象を変えたら `./bin/executable_dotctl test --ondemand <テスト>` で実行する（対応は `scripts/ci/selection.py`）。
- 通常のPRはローカル検証と独立レビューの後にReady for reviewにし、CIを実行する。
- PR 本文は参照行と短い目的の文で書く。
  箇条書きは必要なときだけ添える。
  検証セクションは付けない。

## 依存関係の更新

- Nix・Neovim の更新は Draft PR を作り、Ready for review で CI を起動する。マージとローカル適用は手動とする。
- プラグイン実行ジョブは読み取り専用を維持する。書き込みジョブでは lockfile を未信頼データとして検証し、更新前後の差分だけから本文を生成する。
- Actions の SHA 固定と `persist-credentials: false` を維持し、PAT は使わない。
- レビューは lockfile 差分とコミット SHA を基準にする。上流の自由文は本文に含めない。
- lockfile 外の取得・実行も確認する：blink.cmp のリリースバイナリ、telescope-fzf-native の `make`、Mason の未固定ツール、Nix インストーラ本体の実行時取得。
- ローカルの `scripts/nvim-plugins.py` は利用者権限で上流コードを実行する。一時 XDG ディレクトリはサンドボックスではない。更新確認には Actions の `Neovim Verify` の `update` 入力を利用できる。
  ローカル検証: `nix shell --inputs-from . nixpkgs#neovim nixpkgs#tree-sitter nixpkgs#lua-language-server nixpkgs#go_1_27 nixpkgs#ripgrep --command python3 scripts/nvim-plugins.py check`
- 更新適用は `chezmoi apply ~/.config/nvim/lazy-lock.json` 後に `nvim --headless '+Lazy! restore' +qa`。ロールバックも先に lockfile を戻し、同じ手順を使う。
- lockfile に変更がない月は PR を作らない。
