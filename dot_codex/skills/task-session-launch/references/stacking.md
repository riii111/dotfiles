# PRの積み方

`$task-session-launch` の呼び出し側が起動前に決め、起動後は積み直さない。

## 基準

依存（blocked by・先行PRのコード利用）があるか、変更ファイルが重なり競合が見込まれる場合だけ積む。
ほかは迷う場合も含め、mainから独立して出す。

## 段数と積み先

PRのbaseをmainまでたどり、新しいPRを含め3段までとする。
積み先はopenで2段目まで、かつそのbranchをbaseにするopen PRがない最上段に限る。
同じ予定・起動回で積み先を重ねない。
条件に合わなければ待つか、独立できればmainから出す。
積み先PRが未作成なら起動せず待つ。

## 起動依頼への反映

積む場合は確認した積み先のhead branchを `startingBranch`、PRのURLを `stackPullRequest` と `documentRefs` に加える。
参照資料のPRや引き継ぐPRだけでは積み先とみなさない。
依存なしと確認できた場合は `stackPullRequest: null` を渡し、不明なら省く。
開始branchの指定がなければ `startingBranch` も省く。
[worker](../../task-worker/SKILL.md#積んだpr)は積み先をbaseにPRを作り、`gh stack link` で登録する。
