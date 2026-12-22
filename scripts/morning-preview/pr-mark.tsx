import { GitMerge, GitPullRequest, GitPullRequestClosed, GitPullRequestDraft } from "lucide-react";
import type { Task } from "./data";

const marks = {
  Open: GitPullRequest,
  Merged: GitMerge,
  Draft: GitPullRequestDraft,
  Closed: GitPullRequestClosed,
};

function prStatus(t: Task): keyof typeof marks {
  return t.merged ? "Merged" : t.closed ? "Closed" : t.draft ? "Draft" : "Open";
}

export function PrMark({ task, compact = false }: { task: Task; compact?: boolean }) {
  const status = prStatus(task);
  const Icon = marks[status];
  return (
    <span
      className={`pr-mark ${status}${compact ? " compact" : ""}`}
      aria-label={`${status} PR #${task.id}`}
      title={status}
    >
      <Icon size={compact ? 15 : 17} aria-hidden="true" />
      {compact ? "" : "PR "}#{task.id}
      {(!compact || status !== "Open") && <span className="pr-state">{status}</span>}
    </span>
  );
}

export function PrLegend() {
  return Object.entries(marks).map(([status, Icon]) => (
    <span className={`pr-mark ${status}`} key={status}>
      <Icon size={16} aria-hidden="true" />
      {status}
    </span>
  ));
}
