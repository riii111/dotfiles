export const columns = ["対応待ち", "対応中", "停止", "CI待ち", "完了"] as const;
export type Task = {
  id: number;
  project: string;
  title: string;
  stage: (typeof columns)[number];
  status: string;
  minutes: number;
  draft?: boolean;
  merged?: boolean;
  closed?: boolean;
  parent?: number;
  depends?: number;
  question?: string;
  action?: string;
  note: string;
  answer?: string;
  acted?: boolean;
  reply?: string;
};
export const tasks: Task[] = [
  {
    id: 412,
    project: "Insights",
    title: "変更ファイルの収集範囲を広げる",
    stage: "対応待ち",
    status: "判断待ち",
    question: "収集元を変更してよいですか？",
    action: "Google Cloud に再ログインする",
    note: "現在の方法では main 以外を対象とするPRが集計から漏れます。",
    minutes: 2,
    parent: 406,
  },
  {
    id: 417,
    project: "Console",
    title: "検証環境のアクセス権を更新する",
    stage: "対応待ち",
    status: "操作依頼",
    action: "検証環境で招待を承認する",
    note: "承認後に担当が接続テストを再開します。",
    minutes: 8,
    draft: true,
    parent: 409,
  },
  {
    id: 418,
    project: "Dispatch",
    title: "朝報の未読バッジを整理する",
    stage: "対応待ち",
    status: "判断待ち",
    question: "新着回答をどこに表示しますか？",
    note: "一覧に表示すると詳細を開く前に判別できます。",
    minutes: 12,
    parent: 410,
  },
  {
    id: 414,
    project: "Console",
    title: "検索フィルターをURLに保存する",
    stage: "対応中",
    status: "レビュー待ち",
    minutes: 4,
    note: "独立レビューを依頼済みです。結果を受けて担当が続行します。",
    parent: 409,
  },
  {
    id: 416,
    project: "Insights",
    title: "週次レポートの集計を高速化する",
    stage: "対応中",
    status: "実装中",
    minutes: 7,
    note: "集計クエリの実行計画を比較しています。",
    draft: true,
    parent: 406,
  },
  {
    id: 419,
    project: "Dispatch",
    title: "下書きを案件ごとに復元する",
    stage: "停止",
    status: "競合",
    minutes: 5,
    note: "保存形式の変更と競合しています。先行PRの取り込みが必要です。",
    parent: 410,
    depends: 418,
  },
  {
    id: 421,
    project: "Insights",
    title: "日付境界のテストを追加する",
    stage: "停止",
    status: "CI失敗",
    minutes: 14,
    note: "日付が変わる時刻のテストで期待値が一致しません。",
    parent: 416,
  },
  {
    id: 422,
    project: "Console",
    title: "設定画面の配色を統一する",
    stage: "CI待ち",
    status: "CI実行中",
    minutes: 1,
    note: "最終コミットで必須テストを実行しています。",
    parent: 414,
  },
  {
    id: 406,
    project: "Insights",
    title: "PR集計の基盤を整える",
    stage: "完了",
    status: "マージ済み",
    minutes: 18,
    merged: true,
    note: "集計用のテーブルを追加しました。",
  },
  {
    id: 409,
    project: "Console",
    title: "共通ナビゲーションを更新する",
    stage: "完了",
    status: "マージ済み",
    minutes: 26,
    merged: true,
    note: "共通レイアウトを反映しました。",
  },
  {
    id: 423,
    project: "Dispatch",
    title: "旧方式の通知を追加する",
    stage: "完了",
    status: "クローズ済み",
    minutes: 40,
    closed: true,
    parent: 410,
    note: "別の方法を採用したためクローズしました。",
  },
  {
    id: 410,
    project: "Dispatch",
    title: "朝報の表示状態を保存する",
    stage: "完了",
    status: "Draft",
    minutes: 33,
    draft: true,
    note: "指定されたDraft PRまで完了しました。レビューと必須CIは通過済みです。",
  },
];
export function respond(
  task: Task,
  change: Partial<Pick<Task, "acted" | "answer" | "reply">>,
): Task {
  const t = { ...task, ...change };
  if (t.answer === "保留する") return { ...t, status: "保留中" };
  if (t.question && !t.answer) return { ...t, status: "判断待ち" };
  if (t.action && !t.acted) return { ...t, status: "操作依頼" };
  if (t.action || t.question) return { ...t, stage: "対応中", status: "担当が再開" };
  return t;
}
