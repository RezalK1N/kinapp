// Placement de l'arbre d'une fam's : une rangée par prom's, la plus jeune en bas (le tronc),
// les plus anciennes en haut (les branches). Les liens vont du plus jeune au plus ancien.
import type { FamsEdge, FamsNode } from "./api";

export const ROW = 96; // écart vertical entre deux prom's (unités du monde)
export const GAP = 112; // écart horizontal minimal entre deux PG d'une même prom's

export type Placed = FamsNode & { x: number; y: number; weight: number };
export type Layout = { nodes: Placed[]; edges: FamsEdge[]; years: { proms: number; y: number }[]; byId: Map<number, Placed> };

const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;

export function layout(nodes: FamsNode[], edges: FamsEdge[]): Layout {
  const years = [...new Set(nodes.map((n) => n.proms))].sort((a, b) => b - a); // 226, 225, …
  const rank = new Map(years.map((p, i) => [p, i]));
  const parents = new Map<number, number[]>(); // plus anciens
  const children = new Map<number, number[]>(); // plus jeunes
  for (const e of edges) {
    (parents.get(e.from) ?? parents.set(e.from, []).get(e.from)!).push(e.to);
    (children.get(e.to) ?? children.set(e.to, []).get(e.to)!).push(e.from);
  }
  const rows: FamsNode[][] = years.map((p) => nodes.filter((n) => n.proms === p));
  // Une même fam's reste côte à côte, rangée par numéro de fam's puis par bucque (Rézal,
  // 2026-12-16 : plus de simple ordre alphabétique des bucques).
  const byFams = (a: FamsNode, b: FamsNode) =>
    a.fams.localeCompare(b.fams, "fr", { numeric: true }) || (a.bucque || a.last_name).localeCompare(b.bucque || b.last_name, "fr");
  rows.forEach((r) => r.sort(byFams));

  // Ordre dans chaque rangée : barycentre des voisins déjà placés (quelques allers-retours).
  const order = new Map<number, number>();
  const setOrder = (row: FamsNode[]) => row.forEach((n, i) => order.set(n.id, i - (row.length - 1) / 2));
  rows.forEach(setOrder);
  const sortBy = (row: FamsNode[], near: Map<number, number[]>) => {
    const key = (n: FamsNode) => {
      const ns = (near.get(n.id) ?? []).filter((id) => order.has(id));
      return ns.length ? mean(ns.map((id) => order.get(id)!)) : order.get(n.id)!;
    };
    // Barycentre par fam's (groupe de PG qui l'écrivent pareil), pas par PG : ils ne se séparent pas.
    const groups = new Map<string, number[]>();
    for (const n of row) (groups.get(n.fams) ?? groups.set(n.fams, []).get(n.fams)!).push(key(n));
    const gkey = new Map([...groups].map(([f, ks]) => [f, mean(ks)]));
    row.sort((a, b) => gkey.get(a.fams)! - gkey.get(b.fams)! || byFams(a, b));
    setOrder(row);
  };
  for (let pass = 0; pass < 4; pass++) {
    for (let i = 1; i < rows.length; i++) sortBy(rows[i], children);
    for (let i = rows.length - 2; i >= 0; i--) sortBy(rows[i], parents);
  }

  // Abscisses : chaque PG va vers la moyenne de ses voisins, sans chevauchement.
  const x = new Map<number, number>();
  rows.forEach((row) => row.forEach((n) => x.set(n.id, order.get(n.id)! * GAP)));
  for (let it = 0; it < 40; it++) {
    const list = it % 2 ? [...rows].reverse() : rows;
    for (const row of list) {
      const want = row.map((n) => {
        const ns = [...(parents.get(n.id) ?? []), ...(children.get(n.id) ?? [])];
        return ns.length ? mean(ns.map((id) => x.get(id)!)) : x.get(n.id)!;
      });
      const pos = [...want];
      for (let i = 1; i < pos.length; i++) pos[i] = Math.max(pos[i], pos[i - 1] + GAP);
      for (let i = pos.length - 2; i >= 0; i--) pos[i] = Math.min(pos[i], pos[i + 1] - GAP);
      const shift = mean(want) - mean(pos);
      row.forEach((n, i) => x.set(n.id, pos[i] + shift));
    }
  }
  // Tronc centré sur 0.
  const base = rows[0]?.length ? mean(rows[0].map((n) => x.get(n.id)!)) : 0;

  // Poids d'un PG = lui + tous ses anciens : épaisseur de la branche qui y mène.
  const micro = new Set(nodes.filter((n) => n.micro).map((n) => n.id));
  const memo = new Map<number, Set<number>>();
  const ancestors = (id: number): Set<number> => {
    const known = memo.get(id);
    if (known) return known;
    const out = new Set<number>([id]);
    memo.set(id, out);
    // Les micros ne comptent pas : ils n'épaississent pas les branches de la fam's.
    for (const p of parents.get(id) ?? []) if (!micro.has(p)) ancestors(p).forEach((a) => out.add(a));
    return out;
  };
  const placed: Placed[] = nodes.map((n) => ({
    ...n,
    x: x.get(n.id)! - base,
    y: -rank.get(n.proms)! * ROW,
    weight: ancestors(n.id).size,
  }));
  return {
    nodes: placed,
    edges,
    years: years.map((p) => ({ proms: p, y: -rank.get(p)! * ROW })),
    byId: new Map(placed.map((n) => [n.id, n])),
  };
}

export function bounds(l: Layout) {
  const xs = l.nodes.map((n) => n.x);
  const ys = l.nodes.map((n) => n.y);
  return { minX: Math.min(...xs), maxX: Math.max(...xs), minY: Math.min(...ys), maxY: Math.max(...ys) };
}
