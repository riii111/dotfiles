---
name: task-issue
description: GitHub Issueの構成、下書き、作成リンク、起票・更新を扱う。
---

# task-issue

## 依頼と構成

- 投稿・更新は明示された範囲だけ。
  構成への合意だけなら下書きまで。
  本人が起票する場合は[作成リンク](references/create-link.md)を渡す。
- 別件は末尾で一行だけ提案し、断られた案は繰り返さない。
- 既存Issueと照合し、独立して採否を決める変更は分け、同じ成果の調査・実装・検証はまとめる。
  実装が未定なら調査だけでもよい。
- 複数件の新設、親・中間の新設、親子の付け替えは、執筆前に親子関係と各件の用途・着手可否・完了条件を示し、未合意の点だけ確認する。
  中間Issueは横断判断が必要な場合に限る。

## 下書き

[書き方](references/writing.md)に沿って会話と原稿を照合する。
[例](references/examples.md)
実装は1件1リポジトリ・1 PRで変更先を、PR不要ならその旨を明記する。
非公開情報を除き、このスキルのディレクトリを `SKILL_DIR` として警告を確認する。

```bash
python3 "$SKILL_DIR/scripts/validate.py" draft --title "$title" --body-file "$body"
```

## 投稿と確認

`gh issue create` または `gh issue edit` で合意した関係と既存ラベルを設定する。
ラベルが不明なら本人に確認する。

作成・関係変更ごとに本文・依存関係・ラベルも照合する。
親なしは `expected_parent=none`、親ありは `expected_parent=OWNER/REPO#123`。

```bash
gh-loupe issue overview "$issue" --repo "$repo"
gh-loupe issue relations "$issue" --repo "$repo" > "$relations" &&
  python3 "$SKILL_DIR/scripts/validate.py" parent --relations-file "$relations" --expected-parent "$expected_parent"
```

失敗・不一致・一覧の省略時は後続処理を止め、再作成前に投稿済みか確認する。
