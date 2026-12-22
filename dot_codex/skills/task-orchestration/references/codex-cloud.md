# Codex Cloud workerをローカルから追う

ローカルで `sqlite3` が PATH にあることを確認し、管理元のリポジトリとタスクIDを指定する。

```sh
harnexus-crew codex-cloud-worker <操作> <owner/repo> <task-id> [<thread-id>]
```

まず `get` で登録を読む。
取得失敗は理由を報告する。

- `attached` は既存workerの `hostId` と `threadId` を `mcp__codex_app__wait_threads` に渡す。
  履歴は `read_thread`、許可済みの追加指示は `send_message_to_thread` で同じIDを使う。
- `pending` は本人から起動済みのCloudチャットのURLを受け取る。
  どちらも追加起動しない。
- `null` は既存のローカルworkerがいれば追い、いなければ通常の起動判断へ進む。

## 手動起動

Codex Cloud指定なら `prepare` で予約し、`created: true` のときだけ次の[依頼](../../task-session-launch/references/worker.md)を渡す。

- リポジトリ・開始branchと、そのbranch内のパスかCloudで読めるURLを示す。
- リンクはVMの `$HOME/.agents/skills/task-worker/SKILL.md` を優先する。
  なければcheckoutの `.agents/skills/task-worker/SKILL.md` を使う。
  task-review-cycleも同じ配布先を使い、両方の「Codex Cloud」に従う。
- 本人に1件の起動とURLの返却を頼む。

URLのチャットIDを `mcp__codex_app__read_thread` に `hostId: durable` と渡す。
起動依頼のリポジトリ・タスクIDが一致した場合だけ `attach` にそのIDを追加引数で渡し、登録先を追う。
別IDと衝突したら報告する。

起動失敗時は本人とチャット未作成を確認してから `cancel` する。
同じMacのXDG stateを共有するため、書き込めなければ既定の承認経路を使う。

## PR監視

`attach` 済みのworkerが監視対象リポジトリに作成したPRはMacのpr-wakeが自動登録する。
`pr-wake watch status --json` で通知先 `cloud:<workerのチャットID>` を確認する。

統括が監視中のPRと、明示的に監視を頼まれた既存PRは、統括から担当workerへ通知を中継し送信結果を確認する。
後者は担当とPRを照合し、統括チャットで [pr-watch-link](../../pr-watch-link/SKILL.md) に従い登録する。
