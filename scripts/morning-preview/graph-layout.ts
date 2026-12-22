type GraphItem<T> = { id: T; parents: T[] };

export function graphPositions<T extends string | number>(
  items: GraphItem<T>[],
): Map<T, [number, number]> {
  const ids = new Set(items.map((item) => item.id));
  const depths = new Map<T, number>();
  const remaining = new Map<T, number>();
  const children = new Map<T, T[]>();
  for (const item of items) {
    const parents = [...new Set(item.parents.filter((id) => ids.has(id)))];
    remaining.set(item.id, parents.length);
    for (const parent of parents) {
      const list = children.get(parent) || [];
      list.push(item.id);
      children.set(parent, list);
    }
  }
  const queue = items.filter((item) => remaining.get(item.id) === 0).map((item) => item.id);
  for (let i = 0; i < queue.length; i++) {
    const id = queue[i];
    for (const child of children.get(id) || []) {
      depths.set(child, Math.max(depths.get(child) || 0, (depths.get(id) || 0) + 1));
      remaining.set(child, remaining.get(child)! - 1);
      if (remaining.get(child) === 0) queue.push(child);
    }
  }
  const counts = new Map<number, number>();
  const positions = new Map<T, [number, number]>();
  for (const item of items) {
    const level = depths.get(item.id) || 0;
    const index = counts.get(level) || 0;
    positions.set(item.id, [index * 277, level * 198]);
    counts.set(level, index + 1);
  }
  return positions;
}
