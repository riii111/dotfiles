# Rexの入力ソース切り替え試験

隔離したmacOSゲストの1つのローカルセッションでのみ使う。
このディレクトリはchezmoiの適用対象外で、常駐設定や自動起動は行わない。
実際のパスワードや認証情報を入力しない。

## 前提と起動

[MeltypeOffline](https://github.com/riii111/Meltype/tree/16beb1d19c8496bfe6ea15f98f2528fb028bb36b/mac/Offline) とABCがゲストで有効になっていることを確認する。
Swiftコンパイラと [macism の TSMUtils.swift](https://github.com/laishulu/macism/blob/11f46e6b78410258708fce2eae9f959a2e343a90/TSMUtils.swift) を同じゲストに用意する。
macismの非公開TSM APIを使うため、OS更新時は実際の入力で再確認する。
一時ウィンドウやキー送出による代替処理は使わない。

このディレクトリのファイルと上記のSwiftソースをゲストの ~/Lab/442 に置く。
ゲストのRexで次を実行する。rex はゲストのRexに同梱されたCLIを指す。

```sh
cd ~/Lab/442
swiftc main.swift TSMUtils.swift -o switch
rex do ./watch.lua --fail-fast &
watcher=$!
nvim -u ~/Lab/442/nvim.lua /tmp/test.md
```

## 挙動と確認項目

- [Rexのイベント](https://www.superlogical.com/rex/docs/reference/events) を受けたら [Lua API](https://www.superlogical.com/rex/docs/reference/lua) でアクティブなウィンドウのフォーカス先と前景PIDを読み直す。いずれかが変わるとABCを選ぶ。画面や入力文字列は取得しない。
- Codexの会話欄と承認画面はプロセスだけでは区別できない。会話欄を目視して手動でMeltypeOfflineを選ぶ。同一プロセス内での画面遷移やエコー停止は検知できない。
- NeovimではInsertを抜けるとABCにする。直前がMeltypeOfflineなら同じバッファのInsert再入時に復元する。記憶はバッファ内だけで、SSH環境のNeovimでは連携を有効にしない。
- テスト時は入力を実行しない read で git status を受け、クリックと Ctrl+; → h/j/k/l の両方で照合する。移動直後の連続打鍵とABCの表示確認後を分ける。非アクティブなペインを終了する場合や他アプリに移る場合にも確認する。

## 制限と停止

イベントは非同期に届くため、切り替えと同時に打つと移動元に文字が残ったり先頭が欠けたりする。
他アプリが前面なら切り替えを見送る。Rexへの復帰だけでは再判定されない場合がある。
複数セッション、フォーカス通知の欠落、同一PIDでの入力用途の変化、SSH先の入力欄には依存できない。
入力ソースを保護機構として扱わず、ABCへの復帰を確認する。

起動したシェルで `kill "$watcher"` を実行し、試験用Neovimを閉じてABCを選ぶ。
通常のNeovim設定とRexの設定にこの連携を読み込ませる必要はない。
