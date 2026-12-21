---
name: task-issue
description: GitHub Issueの構成と本文を検討し、依頼に応じて改善候補の提示、下書き、作成リンク、許可された起票まで行う。
---

# task-issue

## 依頼と許可

- 作業中に見つけた別件は現在の作業に加えず、返答末尾に候補を1行で示す。
  候補探しの追加調査や、同じ会話で断られた候補の再掲はしない。
- 「Issueの文章ちょうだい」は起票先・題名・本文の下書きを示す。
  「自分で起票する」は確定内容の作成リンクを渡す。
  「Issue切っといて」は投稿の許可として扱う。
  意図が曖昧なら下書きまでにする。
- 構成の承認は投稿の許可ではない。
  投稿の明確な許可がある範囲だけGitHubに書き込む。

## 構成と本文

1. 既存Issueを照合し、片方だけ採用できる変更を分け、同じ成果の調査・実装・検証をまとめる。
   調査結果で実装の要否が変わるなら調査だけで閉じてよい。
2. 共通方針・担当境界・着手順を示す必要がある場合だけ中間Issueを置く。
   親に横断情報、子に個別の根拠を置く。
3. 複数件の新規作成、親・中間の新設、既存の親子関係の付け替えでは、本文を書く前に本人の確認を待つ。
   親子関係が分かる一覧を示し、各題名・用途・着手可否・完了条件を1行で提示する。
   承認済みの構成や一括起票の方針の範囲では再確認しない。
   これらに該当しない単発起票はこの確認を要しない。
4. 未合意の方針は件数に関係なく、その点だけ本人に聞く。
   本文は[書き方](references/writing.md)を用い、必要なら[架空例](references/examples.md)を参照する。
   実装は1件1リポジトリ・1 PRとし、変更先を明示する。
   PR不要の場合は本文にその旨を明記し、対象リポジトリの既存ラベルから用途に合うものを確認して使う。
   該当するものが分からなければ本人に確認する。
5. 確定前に次のコマンドを実行し、警告は文脈を見て修正する。

   ```bash
   python3 ~/.codex/skills/task-issue/scripts/validate.py draft --title '<題名>' --body-file <本文ファイル>
   ```

   秘密情報や非公開の内容を公開先へ含めない。

## 作成リンク

本人が自分で投稿する場合、確定本文をファイルに保存し、次のコマンドを実行する。

```bash
python3 ~/.codex/skills/task-issue/scripts/issue-url.py --title '<題名>' --body-file <本文ファイル> --repo OWNER/REPO
```

`repo` と `url` を示し、開いた画面での確認と投稿を本人に依頼する。
終了コード2は起票先などを確認し、3は長すぎるため短縮案を本人に確認する。
確定本文を無断で切り詰めない。
変更した本文はURLを再生成し、既に開いた画面は更新されないと伝える。

## 投稿と読み戻し

明確な投稿許可がある場合だけ `gh issue create --repo OWNER/REPO --title '<題名>' --body-file <本文ファイル>` を使う。
必要に応じ `--parent`、`--blocked-by` と既存ラベルを指定する。
既存Issueへの親子関係・依存関係の変更も、その変更を含む許可がある場合に限り `gh issue edit` で行う。

作成・関係の更新の都度 `gh-loupe issue overview` と `gh-loupe issue relations` で読み戻す。
親を指定した場合も親なしを意図した場合もrelationsのJSONをファイルに保存し、後続の登録に進む前に次で照合する。

```bash
gh-loupe issue relations <Issue番号またはURL> --repo OWNER/REPO > <relations.json>
python3 ~/.codex/skills/task-issue/scripts/validate.py parent --relations-file <relations.json> --expected-parent OWNER/REPO#123
```

親なしなら `--expected-parent none` を使う。
不一致、取得失敗、形式不正は停止し、実際の状態を確認する。
依存関係・ラベルも読み戻し、一覧が省略されている場合や足りない場合は後続処理を止める。
途中失敗時は既に作成されたIssueを確認し、重複作成しない。
