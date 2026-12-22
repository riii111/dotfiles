import {
  ReactFlow,
  Background,
  Controls,
  Handle,
  Position,
  MarkerType,
  type NodeProps,
  type Node,
} from "@xyflow/react";
import { GitMerge, GitPullRequest, GitPullRequestDraft } from "lucide-react";
import type { Task } from "./data";
import "@xyflow/react/dist/style.css";
type Pr = Node<{ task: Task; open: () => void; active: boolean }, "pr">;
function PrNode({ data: { task: t, open, active } }: NodeProps<Pr>) {
  const Icon = t.merged ? GitMerge : t.draft ? GitPullRequestDraft : GitPullRequest;
  const status = t.merged ? "Merged" : t.draft ? "Draft" : "Open";
  return (
    <button className={"prnode " + (active ? "active" : "")} onClick={open}>
      <Handle type="target" position={Position.Top} />
      <Handle type="source" id="bottom" position={Position.Bottom} />
      <Handle type="source" id="right" position={Position.Right} />
      <Handle type="target" id="left" position={Position.Left} />
      <span className={"flex items-center gap-2 " + status} title={status}>
        <Icon size={17} />
        PR #{t.id}
        <small className="ml-auto">{t.project}</small>
      </span>
      <strong>{t.title}</strong>
      {t.stage === "停止" && <span className="badge red">{t.status}</span>}
    </button>
  );
}
const types = { pr: PrNode };
const positions: Record<number, [number, number]> = {
  406: [139, 0],
  409: [693, 0],
  410: [1247, 0],
  412: [0, 198],
  416: [277, 198],
  417: [554, 198],
  414: [831, 198],
  418: [1108, 198],
  419: [1385, 198],
  421: [277, 396],
  422: [831, 396],
};
export function Graph({
  items,
  open,
  selected,
  dark,
}: {
  items: Task[];
  open: (n: number) => void;
  selected?: number;
  dark: boolean;
}) {
  const nodes: Pr[] = items.map((task) => {
    const [x, y] = positions[task.id];
    return {
      id: String(task.id),
      type: "pr",
      position: { x, y },
      data: { task, open: () => open(task.id), active: selected === task.id },
    };
  });
  const edges = items.flatMap((t) =>
    [t.parent, t.depends].flatMap((id, i) => {
      if (!id || !items.some((item) => item.id === id)) return [];
      const color = i ? "#9974ee" : "#929ab6";
      return [
        {
          id: id + "-" + t.id,
          source: String(id),
          target: String(t.id),
          sourceHandle: i ? "right" : "bottom",
          targetHandle: i ? "left" : undefined,
          style: { stroke: color, strokeWidth: 2, strokeDasharray: i ? "5 4" : undefined },
          markerEnd: { type: MarkerType.ArrowClosed, color },
        },
      ];
    }),
  );
  return (
    <div className="map">
      <div className="legend flex items-center gap-5">
        <span className="Open">● Open</span>
        <span className="Draft">◌ Draft</span>
        <span className="Merged">◆ Merged</span>
        <span>─→ 親子関係</span>
        <span>┄→ 作業上の依存</span>
      </div>
      <ReactFlow
        key={items
          .map((t) => t.id)
          .sort()
          .join()}
        nodes={nodes}
        edges={edges}
        nodeTypes={types}
        className={dark ? "dark" : "light"}
        fitView
        fitViewOptions={{ padding: 0.16, maxZoom: 1.15 }}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        minZoom={0.25}
      >
        <Background gap={18} />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
