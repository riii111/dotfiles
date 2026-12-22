import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { LayoutGroup, MotionConfig, motion } from "motion/react";
import {
  ReactFlow,
  Background,
  Controls,
  MarkerType,
  Handle,
  Position,
  BaseEdge,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import {
  Columns3,
  Workflow,
  Sunrise,
  Sun,
  Moon,
  RotateCw,
  Search,
  GitPullRequest,
  GitPullRequestDraft,
  GitPullRequestClosed,
  GitMerge,
  CircleHelp,
} from "lucide-react";
import { Button } from "./button";
import { graphPositions } from "./graph-layout";
import { prGraphView, type PrGraphEntry } from "./pr-graph";
import "@xyflow/react/dist/style.css";
import "./style.css";

type Item = {
  key: string;
  group: string;
  title: string;
  error?: string;
  observation?: {
    pr?: {
      url?: string;
      state?: string;
      draft?: boolean;
      merge?: string;
      ci?: string;
      ciStale?: boolean;
    };
    prUrl?: string;
    prRequired?: boolean;
  };
};
type Row = {
  item: Item;
  column: string;
  priority: [string, boolean];
  unread: boolean;
  summary?: string;
  status: string;
  hasDraft: boolean;
  kinds: string[];
};
type Snapshot = {
  state: {
    excluded: string[];
    hideDone?: boolean;
    refreshing: boolean;
    prGraph?: PrGraphEntry[];
    team?: { state: string }[];
  };
  selected: string | null;
  showingDetail: boolean;
  columns: [string, string][];
  stamp: string;
  failure: string;
  notice: string;
  items: Row[];
};
type Bridge = {
  snapshot: () => Snapshot;
  open: (key: string) => void;
  close: () => void;
  scope: () => void;
  team: () => void;
  nextUnread: () => void;
  missing: () => void;
  refresh: () => void;
  theme: () => void;
};
declare global {
  var morningLive: Bridge;
}

type GraphNode = Node<{ entry: PrGraphEntry; onSelect: () => void; cyclic: boolean }, "live">;
function LiveNode({ data: { entry, onSelect, cyclic } }: NodeProps<GraphNode>) {
  const status =
    entry.snapshot?.state === "MERGED"
      ? "Merged"
      : entry.snapshot?.state === "CLOSED"
        ? "Closed"
        : entry.snapshot?.state === "OPEN"
          ? entry.snapshot.draft
            ? "Draft"
            : "Open"
          : "未確認";
  const Icon =
    status === "Merged"
      ? GitMerge
      : status === "Closed"
        ? GitPullRequestClosed
        : status === "Draft"
          ? GitPullRequestDraft
          : status === "Open"
            ? GitPullRequest
            : CircleHelp;
  const indicators = [
    entry.snapshot?.ci && (entry.snapshot.ciStale ? "前回確認: " : "") + entry.snapshot.ci,
    entry.snapshot?.reviewDecision === "APPROVED"
      ? "レビュー承認済み"
      : entry.snapshot?.reviewDecision === "CHANGES_REQUESTED"
        ? "変更依頼"
        : entry.snapshot?.reviewDecision === "REVIEW_REQUIRED"
          ? "レビュー待ち"
          : "",
    entry.snapshot?.merge === "DIRTY" ? "競合" : "",
    entry.error || (cyclic ? "関係が循環しています" : ""),
  ].filter(Boolean);
  return (
    <button className="prnode" onClick={onSelect}>
      <Handle type="target" position={Position.Top} />
      <Handle type="source" id="bottom" position={Position.Bottom} />
      <Handle type="source" id="right" position={Position.Right} />
      <Handle type="target" id="left" position={Position.Left} />
      <span
        className={`pr-mark ${status}`}
        aria-label={`${status} PR #${entry.url.split("/").pop()}`}
      >
        <Icon size={14} />
        {status} · #{entry.url.split("/").pop()}
      </span>
      <small> {entry.branches?.headRepository || entry.url.split("/").slice(3, 5).join("/")}</small>
      <strong>
        {entry.title || entry.branches?.title || "タイトル取得不可"}
        {entry.titleStale ? "（前回確認）" : ""}
      </strong>
      <small>
        {entry.stale ? "前回確認 · " : ""}
        {indicators.join(" · ")}
      </small>
    </button>
  );
}
const graphNodeTypes = { live: LiveNode };

type DependencyEdge = Edge<{ lane: number }, "dependency">;
function DependencyWire({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  markerEnd,
  data,
}: EdgeProps<DependencyEdge>) {
  const lane = data!.lane;
  const path = `M ${sourceX} ${sourceY} H ${sourceX + 16} V ${sourceY + 95} H ${lane} V ${targetY + 95} H ${targetX - 16} V ${targetY} H ${targetX}`;
  return (
    <BaseEdge
      id={id}
      path={path}
      markerEnd={markerEnd}
      style={{ stroke: "#9974ee", strokeDasharray: "5 4", strokeWidth: 2 }}
    />
  );
}
const graphEdgeTypes = { dependency: DependencyWire };

function PrGraph({
  entries,
  allEntries,
  items,
  open,
}: {
  entries: PrGraphEntry[];
  allEntries: PrGraphEntry[];
  items: Row[];
  open: (key: string) => void;
}) {
  const [selected, select] = useState<string>();
  useEffect(() => {
    if (!selected) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") select(undefined);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [selected]);
  const { byUrl, parents, cyclic, shown, visibleParents, visibleDependencies } = prGraphView(
    allEntries,
    entries,
  );
  const positions = graphPositions(
    entries.map((entry) => {
      const id = entry.url.toLowerCase();
      return {
        id,
        parents: [parents.get(id)].filter((value): value is string => !!value),
      };
    }),
  );
  const nodes: GraphNode[] = entries.map((entry) => {
    const id = entry.url.toLowerCase(),
      [x, y] = positions.get(id)!;
    return {
      id,
      type: "live",
      position: { x, y },
      data: { entry, onSelect: () => select(id), cyclic: cyclic.has(id) },
    };
  });
  let dependencyLane = 282;
  for (const [x] of positions.values()) dependencyLane = Math.max(dependencyLane, x + 282);
  const edges = [
    ...visibleParents.map(([to, from]) => ({
      id: `branch:${from}:${to}`,
      source: from,
      target: to,
      sourceHandle: "bottom",
      markerEnd: { type: MarkerType.ArrowClosed },
    })),
    ...visibleDependencies.map(({ from, to }) => ({
      id: `dependency:${from}:${to}`,
      source: from,
      target: to,
      sourceHandle: "right",
      targetHandle: "left",
      type: "dependency",
      data: { lane: dependencyLane },
      markerEnd: { type: MarkerType.ArrowClosed },
    })),
  ];
  const chosen = selected && shown.has(selected) && byUrl.get(selected);
  const associated = chosen
    ? items.filter(
        ({ item }) =>
          (item.observation?.pr?.url || item.observation?.prUrl || "").toLowerCase() === selected,
      )
    : [];
  const parent = chosen ? byUrl.get(parents.get(chosen.url.toLowerCase()) || "") : undefined;
  const children = chosen
    ? entries.filter(
        (entry) =>
          parents.get(entry.url.toLowerCase()) === selected ||
          (entry.dependsOn || []).some((url) => url.toLowerCase() === selected),
      )
    : [];
  const blockers: string[] = [];
  if (chosen) {
    const p = chosen.snapshot || {};
    if (cyclic.has(chosen.url.toLowerCase())) blockers.push("ブランチ関係が循環しています");
    if (chosen.error) blockers.push(chosen.error);
    if (p.state === "OPEN" && parent)
      blockers.push(
        parent.snapshot?.state === "MERGED"
          ? "マージ後の取り込み先を確認"
          : `PR #${parent.url.split("/").pop()}待ち`,
      );
    if (p.state === "OPEN" && p.merge === "DIRTY") blockers.push("競合の解消待ち");
    if (p.state === "OPEN" && p.ci?.includes("失敗"))
      blockers.push(p.ciStale ? "CIの再確認待ち" : "CIの修正待ち");
    if (p.state === "OPEN" && p.reviewDecision === "REVIEW_REQUIRED") blockers.push("レビュー待ち");
    if (p.state === "OPEN" && p.merge === "BLOCKED") blockers.push("GitHubのマージ条件を確認");
    if (p.state === "OPEN" && p.merge === "BEHIND") blockers.push("取り込み先の更新待ち");
    if (p.state === "OPEN" && !["CLEAN", "DIRTY", "BLOCKED", "BEHIND"].includes(p.merge || ""))
      blockers.push("マージ可否を確認");
  }
  return (
    <div className="map">
      <div className="legend">
        {entries.filter((entry) => entry.snapshot?.state === "MERGED").length} / {entries.length}{" "}
        件マージ済み　 Open · Draft · Merged · Closed · 未確認　━━▶ 親子関係　┄┄▶ 作業上の依存
      </div>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={graphNodeTypes}
        edgeTypes={graphEdgeTypes}
        fitView
        fitViewOptions={{ padding: 0.35, maxZoom: 1.15 }}
        nodesDraggable={false}
        nodesConnectable={false}
        onPaneClick={() => select(undefined)}
      >
        <Background />
        <Controls showInteractive={false} />
      </ReactFlow>
      {chosen && (
        <aside className="graph-detail">
          <button onClick={() => select(undefined)}>閉じる</button>
          <h2>{chosen.title || chosen.branches?.title || "タイトル取得不可"}</h2>
          <p>{chosen.stale ? "前回確認の情報" : ""}</p>
          <p>
            ブランチ:{" "}
            {chosen.branches
              ? `${chosen.branches.baseName} ← ${chosen.branches.headName}`
              : "未確認"}
          </p>
          <p>
            CI:{" "}
            {chosen.snapshot?.ci
              ? (chosen.snapshot.ciStale ? "前回確認: " : "") + chosen.snapshot.ci
              : "未確認"}
          </p>
          <p>
            レビュー:{" "}
            {(
              {
                APPROVED: "承認済み",
                CHANGES_REQUESTED: "変更依頼",
                REVIEW_REQUIRED: "レビュー待ち",
              } as Record<string, string>
            )[chosen.snapshot?.reviewDecision || ""] || "未確認"}
          </p>
          {blockers.length > 0 && <p>阻害要因: {blockers.join("・")}</p>}
          {parent && <p>親: PR #{parent.url.split("/").pop()}</p>}
          {children.length > 0 && <h3>後続のPR</h3>}
          {children.map((child) => (
            <button key={child.url} onClick={() => select(child.url.toLowerCase())}>
              #{child.url.split("/").pop()}{" "}
              {child.title || child.branches?.title || "タイトル取得不可"}（
              {[
                parents.get(child.url.toLowerCase()) === selected ? "子ブランチ" : "",
                (child.dependsOn || []).some((url) => url.toLowerCase() === selected)
                  ? "作業依存"
                  : "",
              ]
                .filter(Boolean)
                .join("・")}
              ）
            </button>
          ))}
          {!!chosen.dependsOn?.length && (
            <p>
              作業上の依存:{" "}
              {chosen.dependsOn.map((url) => `PR #${url.split("/").pop()}`).join("、")}
            </p>
          )}
          {chosen.stage && (
            <p>
              {chosen.stage.head === chosen.snapshot?.head
                ? `統括役の確認: ${chosen.stage.label}`
                : "統括役の工程: 対象版が変わったため未確認"}
            </p>
          )}
          {associated.map(({ item }) => (
            <button key={item.key} onClick={() => open(item.key)}>
              案件詳細: {item.title}
            </button>
          ))}
          <p>
            <a href={chosen.url} target="_blank" rel="noopener noreferrer">
              GitHubで開く ↗
            </a>
          </p>
        </aside>
      )}
    </div>
  );
}

function App() {
  const [snapshot, setSnapshot] = useState(() => morningLive.snapshot());
  const [dark, setDark] = useState(() => matchMedia("(prefers-color-scheme: dark)").matches);
  const [map, setMap] = useState(false);
  const [query, setQuery] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    document.getElementById("live-root")!.dataset.theme = dark ? "dark" : "light";
  }, [dark]);
  useEffect(() => {
    const update = () => setSnapshot(morningLive.snapshot());
    document.addEventListener("morning-state", update);
    update();
    return () => document.removeEventListener("morning-state", update);
  }, []);
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.composedPath()[0] as HTMLElement | undefined;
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
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);
  const term = query.trim().toLowerCase();
  const matchesRow = ({ item, priority, summary, status, kinds }: Row) =>
    [
      item.title,
      item.group,
      item.key,
      item.observation?.pr?.url,
      item.observation?.prUrl,
      `PR #${(item.observation?.pr?.url || item.observation?.prUrl || "").split("/").pop()}`,
      priority[0],
      summary,
      status,
      kinds.includes("action") ? "操作依頼" : "",
      kinds.includes("decision") ? "判断待ち" : "",
    ]
      .join(" ")
      .toLowerCase()
      .includes(term);
  const eligible = snapshot.items.filter(
    ({ item }) => !snapshot.state.excluded.includes(item.group),
  );
  const visible = eligible.filter(
    (row) => !(snapshot.state.hideDone && row.column === "done") && matchesRow(row),
  );
  const graph = (snapshot.state.prGraph || []).filter((entry) => {
    const url = entry.url.toLowerCase();
    const matchesEntry = [
      entry.url,
      `PR #${entry.url.split("/").pop()}`,
      entry.title,
      entry.branches?.title,
      entry.branches?.baseRepository,
      entry.branches?.headRepository,
      entry.snapshot?.state,
      entry.snapshot?.ci,
    ]
      .join(" ")
      .toLowerCase()
      .includes(term);
    return (
      matchesEntry ||
      eligible.some(
        (row) =>
          (row.item.observation?.pr?.url || row.item.observation?.prUrl || "").toLowerCase() ===
            url && matchesRow(row),
      )
    );
  });
  const done = visible.filter((row) => row.column === "done").length;
  const colors = ["orange", "blue", "red", "cyan", "green"];
  return (
    <MotionConfig reducedMotion="user">
      <div
        className="app"
        data-theme={dark ? "dark" : "light"}
        onClick={(event) => {
          if (
            snapshot.showingDetail &&
            !(event.target as HTMLElement).closest("button, a, article")
          )
            morningLive.close();
        }}
      >
        <header className="flex items-center gap-3">
          <div className="logo">
            <Sunrise />
          </div>
          <h1>朝のレポート</h1>
          <div className="ml-auto flex items-center gap-2">
            {snapshot.notice && (
              <small role="status" className="copy-notice">
                {snapshot.notice}
              </small>
            )}
            <small role="status">
              {snapshot.state.refreshing
                ? "更新中"
                : snapshot.stamp
                  ? new Date(snapshot.stamp).toLocaleString()
                  : "未確認"}
            </small>
            <Button
              variant="outline"
              disabled={snapshot.state.refreshing}
              onClick={morningLive.refresh}
            >
              <RotateCw />
              更新
            </Button>
            <Button
              variant="ghost"
              size="icon"
              aria-label="配色を切り替える"
              onClick={() => {
                morningLive.theme();
                setDark(!dark);
              }}
            >
              {dark ? <Sun /> : <Moon />}
            </Button>
          </div>
        </header>
        <main>
          <div className="toolbar flex items-center gap-3">
            <div className="switch flex">
              <Button variant="ghost" aria-pressed={!map} onClick={() => setMap(false)}>
                <Columns3 />
                カンバン
              </Button>
              <Button variant="ghost" aria-pressed={map} onClick={() => setMap(true)}>
                <Workflow />
                PRの関係図
              </Button>
            </div>
            <label className="search ml-auto">
              <Search />
              <input
                ref={searchRef}
                aria-label="検索"
                placeholder="タイトル・PR番号で検索"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
            </label>
            <Button variant="outline" onClick={morningLive.scope}>
              フィルター
            </Button>
            {snapshot.items.filter(
              ({ item }) => !snapshot.state.excluded.includes(item.group) && item.error,
            ).length > 0 && (
              <Button variant="outline" onClick={morningLive.missing}>
                未取得{" "}
                {
                  snapshot.items.filter(
                    ({ item }) => !snapshot.state.excluded.includes(item.group) && item.error,
                  ).length
                }
                件
              </Button>
            )}
            {snapshot.items.some(
              (row) => row.unread && !snapshot.state.excluded.includes(row.item.group),
            ) && (
              <Button variant="outline" onClick={morningLive.nextUnread}>
                次の未読
              </Button>
            )}
          </div>
          {snapshot.failure && <p role="alert">{snapshot.failure}</p>}
          {map ? (
            <PrGraph
              entries={graph}
              allEntries={snapshot.state.prGraph || []}
              items={eligible}
              open={morningLive.open}
            />
          ) : (
            <LayoutGroup>
              <div className="board">
                {snapshot.columns.map(([key, label], index) => {
                  const group = visible.filter((row) => row.column === key);
                  return (
                    <section key={key} className="lane">
                      <h2>
                        <i className={colors[index]} />
                        {label}
                        <span>{group.length}</span>
                      </h2>
                      {group.map(({ item, priority, unread, summary, kinds, hasDraft }) => {
                        const pr = item.observation?.pr?.url || item.observation?.prUrl;
                        const pull = item.observation?.pr;
                        const status =
                          pull?.state === "MERGED"
                            ? "Merged"
                            : pull?.state === "CLOSED"
                              ? "Closed"
                              : pull?.state === "OPEN"
                                ? pull.draft
                                  ? "Draft"
                                  : "Open"
                                : "Unknown";
                        const Icon =
                          status === "Merged"
                            ? GitMerge
                            : status === "Closed"
                              ? GitPullRequestClosed
                              : status === "Draft"
                                ? GitPullRequestDraft
                                : status === "Open"
                                  ? GitPullRequest
                                  : CircleHelp;
                        return (
                          <motion.article
                            key={item.key}
                            layoutId={item.key}
                            transition={{ type: "spring", stiffness: 340, damping: 34 }}
                            tabIndex={0}
                            role="button"
                            aria-label={item.title + "の詳細を開く"}
                            data-item-key={item.key}
                            className={`card ${snapshot.showingDetail && snapshot.selected === item.key ? "selected" : ""}`}
                            onClick={() => morningLive.open(item.key)}
                            onKeyDown={(event) => {
                              if (
                                event.target === event.currentTarget &&
                                (event.key === "Enter" || event.key === " ")
                              ) {
                                event.preventDefault();
                                morningLive.open(item.key);
                              }
                            }}
                          >
                            <div className="meta flex items-center gap-1.5">
                              {pr ? (
                                <a
                                  href={pr}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className={`pr-mark ${status}`}
                                  onClick={(event) => event.stopPropagation()}
                                >
                                  <Icon size={14} />
                                  PR #{pr.split("/").pop()} ↗
                                </a>
                              ) : (
                                item.observation?.prRequired && <span>PR未作成</span>
                              )}
                              <span className="project ml-auto">{item.group}</span>
                              {unread && <span aria-label="未読">●</span>}
                              {hasDraft && <span>下書きあり</span>}
                            </div>
                            <strong>{item.title}</strong>
                            <span className={`badge ${priority[1] ? "red" : colors[index]}`}>
                              {priority[0]}
                            </span>
                            {kinds.includes("decision") && kinds.includes("action") && (
                              <span className="badge action">
                                {priority[0] === "操作依頼" ? "判断待ち" : "操作依頼"}
                              </span>
                            )}
                            {summary && <p>{summary}</p>}
                            {["self", "stopped"].includes(key) && pull?.merge === "DIRTY" && (
                              <small className="red">競合</small>
                            )}
                            {["self", "stopped"].includes(key) && pull?.ci?.includes("CI失敗") && (
                              <small className="red">
                                {pull.ciStale ? "前回確認: " : ""}CI失敗
                              </small>
                            )}
                            {item.error && <small> 更新できない情報あり</small>}
                          </motion.article>
                        );
                      })}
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
            対応待ち <b>{visible.filter((row) => row.column === "self").length}</b> 件
          </span>
          <span className="muted">全 {visible.length} 件</span>
          <div className="ml-auto">
            {done} / {visible.length} 完了
          </div>
          <Button onClick={morningLive.team}>
            {snapshot.state.team?.some((row) => row.state === "unread")
              ? "統括役から回答"
              : "統括役に相談"}
          </Button>
        </footer>
      </div>
    </MotionConfig>
  );
}

const host = document.getElementById("live-root")!;
const shadow = host.attachShadow({ mode: "open" });
const css = document.getElementById("live-css") as HTMLTemplateElement;
shadow.append(css.content.cloneNode(true));
const root = document.createElement("div");
shadow.append(root);
createRoot(root).render(<App />);
