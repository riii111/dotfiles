---
name: task-issue
description: GitHub Issueの構成と本文を検討し、依頼に応じて改善候補の提示、下書き、作成リンク、許可された起票まで行う。
---

# task-issue

以下のコマンドの `SKILL_DIR` には、読み込んだ task-issue の `SKILL.md` があるディレクトリを指定する。

## 依頼と許可

- 別件は作業に加えず、返答末尾に候補を1行だけ示す。
  追加調査や同じ会話で断られた候補の再掲はしない。
- 「文章ちょうだい」や意図不明なら起票先・題名・本文の下書きまで。
  「自分で起票する」なら確定後に[作成リンク](references/create-link.md)を渡す。
- 「Issue切っといて」など明確な投稿許可の範囲でだけ書き込む。
  構成の承認は投稿許可に含めない。

## 構成と本文

1. 既存Issueと照合し、独立して採用できる変更は分け、同じ成果の調査・実装・検証はまとめる。
   実装の要否が未定なら調査だけで閉じてよい。
   横断方針・担当境界・着手順に必要な場合だけ中間Issueを置き、個別の根拠は子に書く。
2. 複数件の新設、親・中間の新設、親子の付け替えでは、執筆前に構成の確認を待つ。
   親子関係を示し、各題名・用途・着手可否・完了条件を1行にまとめる。
   承認済みの構成・一括方針は再確認せず、件数を問わず未合意の方針だけ聞く。
3. [書き方](references/writing.md)に従い、必要なら[例](references/examples.md)を参照する。
   実装は1件1リポジトリ・1 PRで変更先を明示する。
   PR不要なら本文に明記し、用途に合う既存ラベルを使う（不明なら本人に確認）。
4. 公開先に秘密や非公開情報を含めず、確定前に次を実行し、警告は文脈を見て修正する。

   ```bash
   python3 "$SKILL_DIR/scripts/validate.py" draft --title '<題名>' --body-file <本文ファイル>
   ```

## 投稿と読み戻し

投稿には `gh issue create --repo OWNER/REPO --title '<題名>' --body-file <本文ファイル>` を使う。
必要に応じ `--parent`、`--blocked-by` と既存ラベルを指定する。
既存Issueへの親子関係・依存関係の変更も、その変更を含む許可がある場合に限り `gh issue edit` で行う。

作成・関係更新ごとに `gh-loupe issue overview` と次のコマンドで確認する。

```bash
gh-loupe issue relations <Issue番号またはURL> --repo OWNER/REPO > <relations.json>
python3 "$SKILL_DIR/scripts/validate.py" parent --relations-file <relations.json> --expected-parent OWNER/REPO#123
```

親なしなら `--expected-parent none` を使う。
不一致、取得失敗、形式不正は停止し、実際の状態を確認する。
依存関係・ラベルも読み戻し、一覧が省略されている場合や足りない場合は後続処理を止める。
途中失敗時は既に作成されたIssueを確認し、重複作成しない。
