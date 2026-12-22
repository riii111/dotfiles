type GraphItem<T> = { id: T; parents: T[] };

export function graphPositions<T extends string | number>(
  items: GraphItem<T>[],
): Map<T, [number, number]> {
  const ids = new Set(items.map((item) => item.id));
  const parents = new Map(items.map((item) => [item.id, item.parents.filter((id) => ids.has(id))]));
  const depths = new Map<T, number>();
  const visiting = new Set<T>();
  const depth = (id: T): number => {
    if (depths.has(id)) return depths.get(id)!;
    if (visiting.has(id)) return 0;
    visiting.add(id);
    const value = Math.max(0, ...(parents.get(id) || []).map((parent) => depth(parent) + 1));
    visiting.delete(id);
    depths.set(id, value);
    return value;
  };
  const counts = new Map<number, number>();
  const positions = new Map<T, [number, number]>();
  for (const item of items) {
    const level = depth(item.id);
    const index = counts.get(level) || 0;
    positions.set(item.id, [index * 277, level * 198]);
    counts.set(level, index + 1);
  }
  return positions;
}
