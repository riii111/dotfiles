export type PrGraphEntry = {
  url: string;
  title?: string;
  titleStale?: boolean;
  error?: string;
  stale?: boolean;
  dependsOn?: string[];
  stage?: { head: string; label: string };
  branches?: {
    baseRepository: string;
    headRepository: string;
    baseName: string;
    headName: string;
    title?: string;
  };
  snapshot?: {
    state?: string;
    head?: string;
    base?: string;
    draft?: boolean;
    merge?: string;
    ci?: string;
    ciStale?: boolean;
    reviewDecision?: string;
  };
};

export function prGraphRelations(entries: PrGraphEntry[]) {
  const byUrl = new Map(entries.map((entry) => [entry.url.toLowerCase(), entry]));
  const parents = new Map<string, string>();
  const cyclic = new Set<string>();
  for (const child of entries) {
    if (!child.branches || child.error || !child.snapshot?.base) continue;
    const matches = entries.filter(
      (parent) =>
        parent !== child &&
        !parent.error &&
        parent.branches &&
        parent.snapshot?.head &&
        parent.branches.headRepository === child.branches?.baseRepository &&
        parent.branches.headName === child.branches?.baseName &&
        parent.snapshot?.head === child.snapshot?.base,
    );
    if (matches.length === 1) parents.set(child.url.toLowerCase(), matches[0].url.toLowerCase());
  }
  for (const entry of entries) {
    const visited = new Set<string>();
    let current: string | undefined = entry.url.toLowerCase();
    while (current && !visited.has(current)) {
      visited.add(current);
      current = parents.get(current);
    }
    if (current) {
      let member = current;
      do {
        cyclic.add(member);
        member = parents.get(member)!;
      } while (member !== current);
    }
  }
  for (const url of cyclic) parents.delete(url);
  const dependencies = entries.flatMap((entry) =>
    (entry.dependsOn || []).flatMap((url) =>
      byUrl.has(url.toLowerCase())
        ? [{ from: url.toLowerCase(), to: entry.url.toLowerCase() }]
        : [],
    ),
  );
  return { byUrl, parents, cyclic, dependencies };
}

export function prGraphView(entries: PrGraphEntry[], visible: PrGraphEntry[]) {
  const relations = prGraphRelations(entries);
  const shown = new Set(visible.map((entry) => entry.url.toLowerCase()));
  return {
    ...relations,
    shown,
    visibleParents: [...relations.parents].filter(
      ([child, parent]) => shown.has(child) && shown.has(parent),
    ),
    visibleDependencies: relations.dependencies.filter(
      ({ from, to }) => shown.has(from) && shown.has(to),
    ),
  };
}
