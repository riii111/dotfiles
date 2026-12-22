import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { LayoutGroup, MotionConfig, motion } from "motion/react";
import * as Dialog from "@radix-ui/react-dialog";
import {
  Sunrise,
  Sun,
  Moon,
  RotateCw,
  Columns3,
  Workflow,
  Search,
  ChevronDown,
  X,
  CircleCheck,
  Clock3,
  MessageCircleQuestion,
  MousePointerClick,
  ArrowRight,
  TriangleAlert,
  Check,
  LoaderCircle,
  ListFilter,
  ArrowUpRight,
} from "lucide-react";
import { Button } from "./button";
import { tasks, columns, respond, type Task } from "./data";
import { Graph } from "./graph";
import { PrMark } from "./pr-mark";
import "./style.css";

const colors = ["orange", "blue", "red", "cyan", "green"];
const tones = ["Insights", "Console", "Dispatch"];
const elapsed = (t: Task) => t.minutes + "分前";
function Badges({ t }: { t: Task }) {
  const Icon =
    t.status === "判断待ち" || t.status === "保留中"
      ? MessageCircleQuestion
      : t.stage === "停止"
        ? TriangleAlert
        : t.stage === "完了"
          ? CircleCheck
          : t.stage === "対応中"
            ? LoaderCircle
            : Clock3;
  const workflow = !["操作依頼", "Draft", "マージ済み", "クローズ済み"].includes(t.status);
  return (
    <div className="flex flex-wrap gap-1.5">
      {workflow && (
        <span
          className={
            "badge " +
            (t.status === "判断待ち" || t.status === "保留中"
              ? "decision"
              : colors[columns.indexOf(t.stage)])
          }
        >
          <Icon />
          {t.status}
        </span>
      )}
      {t.action && !t.acted && (
        <span className="badge action">
          <MousePointerClick />
          操作依頼
        </span>
      )}
    </div>
  );
}
type Draft = { option?: string; other?: string; message?: string };
function Detail({
  t,
  update,
  draft,
  edit,
  restoreFocus,
}: {
  t: Task;
  update: (d: Partial<Task>) => void;
  draft: Draft;
  edit: (d: Draft) => void;
  restoreFocus: React.RefObject<boolean>;
}) {
  const options =
    t.id === 412
      ? ["収集元を変更する", "main 向けに限定する"]
      : ["一覧に表示する", "詳細だけに表示する"];
  const answer = draft.option === "その他" ? draft.other?.trim() : draft.option;
  return (
    <Dialog.Portal>
      <Dialog.Content
        className="sheet"
        aria-describedby={undefined}
        onInteractOutside={() => {
          restoreFocus.current = false;
        }}
        onEscapeKeyDown={() => {
          restoreFocus.current = true;
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
        }}
      >
        <div className="flex items-center gap-2 text-sm muted">
          <PrMark task={t} />
          　/　{t.project}
          <Dialog.Close asChild>
            <Button
              className="ml-auto"
              size="icon"
              variant="ghost"
              aria-label="閉じる"
              onClick={() => {
                restoreFocus.current = true;
              }}
            >
              <X />
            </Button>
          </Dialog.Close>
        </div>
        <Dialog.Title>{t.title}</Dialog.Title>
        <Badges t={t} />
        {t.question && (
          <section>
            <h3>
              <MessageCircleQuestion />
              {t.question}
            </h3>
            <p>{t.note}</p>
            {t.answer && t.answer !== "保留する" ? (
              <p className="receipt">回答済み · {t.answer}</p>
            ) : (
              <>
                {t.answer === "保留する" && <p>保留中です。選択し直すと回答できます。</p>}
                {[...options, "保留する", "その他"].map((s, i) => (
                  <label className="choice" key={s}>
                    <input
                      type="radio"
                      name="decision"
                      checked={draft.option === s}
                      onChange={() => edit({ option: s })}
                    />
                    {s}
                    {i === 0 && <small className="purple badge">推奨</small>}
                  </label>
                ))}
                {draft.option === "その他" && (
                  <textarea
                    placeholder="回答を入力"
                    value={draft.other || ""}
                    onChange={(e) => edit({ other: e.target.value })}
                  />
                )}
                <Button disabled={!answer} onClick={() => update({ answer })}>
                  担当に回答する
                  <ArrowRight />
                </Button>
              </>
            )}
          </section>
        )}
        {!t.question && <p>{t.note}</p>}
        {t.action && (
          <section>
            <h3>
              <MousePointerClick />
              必要な操作
            </h3>
            <p>{t.action}</p>
            {t.acted ? (
              <p className="receipt">対応済み</p>
            ) : (
              <Button variant="outline" onClick={() => update({ acted: true })}>
                <Check />
                対応した
              </Button>
            )}
          </section>
        )}
        <section>
          <h3>担当に相談</h3>
          {t.reply && <p className="receipt">{t.reply}</p>}
          <textarea
            value={draft.message || ""}
            placeholder="質問や修正依頼を書く"
            onChange={(e) => edit({ message: e.target.value })}
          />
          <Button
            variant="outline"
            disabled={!draft.message?.trim()}
            onClick={() => {
              update({ reply: draft.message?.trim() });
              edit({ message: "" });
            }}
          >
            送る
            <ArrowUpRight />
          </Button>
        </section>
        <p className="footnote">プレビューのため、回答・相談は送信されません。</p>
      </Dialog.Content>
    </Dialog.Portal>
  );
}
function App() {
  const [items, setItems] = useState(tasks);
  const [dark, setDark] = useState(() => matchMedia("(prefers-color-scheme: dark)").matches);
  const [map, setMap] = useState(false);
  const [project, setProject] = useState("");
  const [query, setQuery] = useState("");
  const [selected, select] = useState<number>();
  const [drafts, setDrafts] = useState<Record<number, Draft>>({});
  const [fresh, refresh] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);
  const restoreFocus = useRef(false);
  const open = (id: number) => {
    restoreFocus.current = false;
    select(id);
  };
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (
        event.key !== "/" ||
        event.isComposing ||
        event.keyCode === 229 ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey ||
        target?.isContentEditable ||
        target?.closest("input, textarea, select, [contenteditable=true]")
      )
        return;
      event.preventDefault();
      searchRef.current?.focus();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
  const visible = items.filter(
    (t) =>
      (!project || t.project === project) &&
      [t.title, t.project, "PR #" + t.id, t.status, t.action]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase().trim()),
  );
  const current = items.find((t) => t.id === selected);
  const done = visible.filter((t) => t.stage === "完了").length;
  const simulated = () => {
    refresh(true);
    setItems((old) =>
      old.map((t) =>
        t.id === 422
          ? {
              ...t,
              stage: "完了",
              status: "マージ済み",
              merged: true,
              note: "必須テスト通過後にマージしました。",
              minutes: 0,
            }
          : t,
      ),
    );
  };
  return (
    <MotionConfig reducedMotion="user">
      <div className="app" data-theme={dark ? "dark" : "light"}>
        <header className="flex items-center gap-3">
          <div className="logo">
            <Sunrise />
          </div>
          <h1>朝のレポート</h1>
          <span className="demo">プレビュー</span>
          <div className="ml-auto flex items-center gap-2">
            <small role="status">{fresh ? "更新済み · 1件完了" : "サンプルデータ"}</small>
            <Button variant="outline" onClick={simulated} disabled={fresh}>
              <RotateCw />
              更新
            </Button>
            <Button
              variant="ghost"
              size="icon"
              aria-label="配色を切り替える"
              onClick={() => setDark(!dark)}
            >
              {dark ? <Sun /> : <Moon />}
            </Button>
          </div>
        </header>
        <main>
          <div className="toolbar flex items-center gap-3">
            <div className="switch flex">
              {[Columns3, Workflow].map((Icon, i) => (
                <Button
                  key={i}
                  variant="ghost"
                  aria-pressed={map === !!i}
                  onClick={() => setMap(!!i)}
                >
                  <Icon />
                  {i ? "PRの関係図" : "カンバン"}
                </Button>
              ))}
            </div>
            <label className="search ml-auto">
              <Search />
              <input
                ref={searchRef}
                aria-label="検索"
                placeholder="タイトル・PR番号で検索"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <label className="filter">
              <ListFilter />
              <select
                aria-label="案件"
                value={project}
                onChange={(e) => setProject(e.target.value)}
              >
                <option value="">すべての案件</option>
                {tones.map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
              <ChevronDown />
            </label>
          </div>
          {!visible.length ? (
            <div className="empty">該当するPRがありません</div>
          ) : map ? (
            <Graph items={visible} open={select} selected={selected} dark={dark} />
          ) : (
            <LayoutGroup>
              <div className="board">
                {columns.map((name, i) => {
                  const group = visible.filter((t) => t.stage === name);
                  return (
                    <section key={name} className="lane" aria-labelledby={"lane-" + i}>
                      <h2 id={"lane-" + i}>
                        <i className={colors[i]} aria-hidden="true" />
                        {name}
                        <span aria-label={group.length + "件"}>{group.length}</span>
                      </h2>
                      {group.map((t) => (
                        <motion.button
                          layoutId={"task" + t.id}
                          transition={{ type: "spring", stiffness: 340, damping: 34 }}
                          className={"card " + (selected === t.id ? "selected" : "")}
                          data-task-id={t.id}
                          key={t.id}
                          onClick={() => open(t.id)}
                        >
                          <div className="meta flex items-center gap-1.5">
                            <PrMark task={t} compact />
                            <span className="project ml-auto">{t.project}</span>
                          </div>
                          <strong>{t.title}</strong>
                          <div className="flex items-center justify-between gap-1 flex-wrap">
                            <Badges t={t} />
                            <small>{elapsed(t)}</small>
                          </div>
                        </motion.button>
                      ))}
                      {!group.length && <div className="blank">該当なし</div>}
                    </section>
                  );
                })}
              </div>
            </LayoutGroup>
          )}
        </main>
        <footer className="flex items-center gap-4">
          <span>
            対応待ち <b>{visible.filter((t) => t.stage === "対応待ち").length}</b> 件
          </span>
          <span className="muted">全 {visible.length} 件</span>
          <div className="ml-auto flex items-center gap-3">
            <progress value={done} max={visible.length || 1} />
            {done} / {visible.length} 完了
          </div>
          <Button
            variant="ghost"
            onClick={() => {
              setItems(tasks);
              setDrafts({});
              refresh(false);
              setQuery("");
              setProject("");
            }}
          >
            初期状態に戻す
          </Button>
        </footer>
        <Dialog.Root
          modal={false}
          open={!!current}
          onOpenChange={(value) => {
            if (!value) {
              select(undefined);
              if (restoreFocus.current) {
                requestAnimationFrame(() =>
                  document
                    .querySelector<HTMLButtonElement>(`[data-task-id="${selected}"]`)
                    ?.focus(),
                );
              }
            }
          }}
        >
          {current && (
            <Detail
              key={current.id}
              t={current}
              restoreFocus={restoreFocus}
              draft={drafts[current.id] || {}}
              edit={(change) =>
                setDrafts((old) => ({ ...old, [current.id]: { ...old[current.id], ...change } }))
              }
              update={(change) =>
                setItems((old) => old.map((t) => (t.id === current.id ? respond(t, change) : t)))
              }
            />
          )}
        </Dialog.Root>
      </div>
    </MotionConfig>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
