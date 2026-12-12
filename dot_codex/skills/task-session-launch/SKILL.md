---
name: task-session-launch
description: |
  開始対象taskのworker TaskをGit worktreeで作成する。`harnexus-crew`が定型promptを生成して送信する。
  `$task-orchestration`から開始対象を受け取ったときに使う。
---

# Task Session Launch

`harnexus-crew environment`が`"host":"claude"`を返す場合は、先に末尾の「Claude CodeのCloud」を読む。

## 手順

1. `list_projects`を一度呼び、repositoryに対応するprojectIdを決める。
   CodexはAppのツール、harnexus内のClaudeは`mcp__codex_link__list_projects`を使う。
   T3 Codeでは`t3_project_list`を使う。
2. [起動依頼JSON](references/request.md)を保存する。
3. `harnexus-crew launch --request <JSONの絶対パス>`をサンドボックス外で一度実行する。
   - harnexusの自律スレッドでは、`harnexus autonomy status`で有効と確かめた世代を`--autonomy-generation <世代>`に渡す。
     workerとreviewerへの決まりは、harnexus-crewが起動時の指示に加える。
     世代を確かめられない場合も結果不明の場合も、通常のlaunchへ切り替えない。
   - Codexは`sandbox_permissions: require_escalated`を付ける。
     Claudeはそのまま実行する（サンドボックス対象外）。
     パイプ・リダイレクト・`cd`などを付けず単独で実行する（付けると対象外にならない）。
   - モデルと思考量は`harnexus-crew`の既定に任せる。
     ユーザーが別モデルを指定した場合だけ`--model`・`--thinking`を渡す。
     Cursorを指定する場合は`harnexus cursor models --json`で得た`cursor-`付きの実在するモデルIDを`--model`に渡す。
     `--thinking`はそのモデルに対応する値を明示された場合だけ渡す。
     T3 Codeでは`--thinking`を渡さず、思考量の指定はworkerの作成後にT3 Codeで設定するようユーザーに伝える。
4. 成功したら出力のthreadId・model・effortを報告する。
   結果不明・モデル不一致なら再送せず、下記の手順で状態を確認する。
   失敗が確定したら理由を報告し、その起動を終了する。
   create_threadやT3 Codeの`t3_thread_launch`を直接呼ばない。

同じprojectIdとtaskIdの再実行は既存workerを返し、新規作成しない。
結果不明・モデル不一致は`harnexus-crew state --request <JSON>`で確認する。
最上位の`workerThreadId`・`pending`・`pendingThreadId`・`requested`/`actual`を見る。
ユーザーがAppで確認した結果だけを、承認を得て記録する。
送信済みなら`harnexus-crew resolve --request <JSON> --sent [--thread-id <ID>]`、未送信なら`--not-sent`で記録する。

Cursorの親からは、現時点でシェルを使えないため`harnexus-crew`やモデル一覧のCLIを実行できない。
利用可能な返却・委任ツールと元の許可の範囲で進め、CLIが必要な操作は依頼元に相談する。
ホストの`current_thread_id`は実際のスレッドIDを返すが、CLIが使えることを意味しない。

## PRの積み方

積むかどうかの基準は[PRの積み方](references/stacking.md)に従う。
積み方は呼び出す側が決め、この手順では決めない。
積むと決めた場合は、起動依頼JSONにstartingBranchと積み先のPRのURLを入れる。

## 参照文書

合意・制約・依存成果・担当境界は文書へ記録し、worktreeへ入らない資料や規約もdocumentRefsで渡す。
先頭はタスク管理元とする。
harnexus-crewが[起動依頼](references/worker.md)とtask-workerの実在するリンクから定型文を作り、そのまま送る。
未導入なら停止して不足を報告する。

## Claude CodeのCloud

`harnexus-crew environment`が`"host":"claude"`を返す場合、この節が手順1〜4と結果不明の確認・記録に代わる。
list_projects・起動依頼JSON・launch・state・resolveは使わない。
workerは1つのtaskにつき1つの新しいCloudセッションとして、`create_session`で起動する。

- source_url：対象リポジトリのURL
- source_revision：開始branch
  積む場合は積み先のPRのhead branch、どちらもなければ既定branchにする
  GitHubにあるbranchだけを指定する
  統括役のセッションの作業branchは、pushしていなければworkerから見えないので使わない
- title：`<displayName> [<owner>/<repo>#<タスクID>]`
  displayNameがなければ角括弧の部分だけにする
- permission_mode：統括役のセッションが`auto`のときだけ`auto`を指定し、それ以外は省略する
- prompt：[起動依頼](references/worker.md)の項目を埋めた本文
  `$task-worker`のリンク先は、`$HOME`を展開した`~/.codex/skills/task-worker/SKILL.md`の絶対パスにする

参照文書は、workerのVMから読めるHTTPSのURLか、source_revisionに含まれるリポジトリ内のパスにする。
統括役のVMにしかないファイルや、統括役がまだpushしていない変更は、workerからは読めない。
起動前に`list_sessions`で、titleの末尾が同じ`[<owner>/<repo>#<タスクID>]`のセッションを探す。
一覧が続く場合は最後まで読む。
あれば新しく作らず、そのsession IDを返す。
displayNameだけが同じセッションは別のworkerとして扱う。
起動したら`get_session`で状態を確かめる。
`last_init_error`があるか状態が`failed`なら、workerは動いていない。
原因を直せるなら直して起動し直し、直せなければそのエラーを報告して停止する。
session IDと、`https://claude.ai/code/<session ID>`のURLを報告する。
