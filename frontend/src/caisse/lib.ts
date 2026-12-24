import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";

// Nouveau site Kfet : types de l'API `/api/caisse/…` et petits outils partagés.

export type Perm = "debit" | "negative" | "products" | "accounts" | "stats" | "treasury" | "market" | "admin"
  // Ouverts par le degré de la personne, pas par une case à cocher.
  | "topup" | "gift" | "adjust";
export type Entity = { id: number; name: string; perms: Perm[]; level: number; register_ips: string; here: boolean; can_write: boolean };
export type Session = {
  entities: Entity[]; is_admin: boolean; treasurer: boolean; sees_all_stats: boolean; perm_labels: Partial<Record<Perm, string>>; operator: string; ip: string | null;
  test_mode: boolean; max_amount: number; imported_at: string | null; methods: { key: string; label: string }[];
  /** Interface graphique de la base (/admin), si la personne y a accès. */
  database_url: string | null;
};
export type Pg = {
  id: number; name: string; bucque: string; full_name: string; fams: string; proms: string; balance: string;
  debitable: boolean; archived: boolean; negative_since: string | null; chrono: string | null;
};
export type PgFull = Pg & { note: string; first_name: string; last_name: string; email?: string; phone?: string };
export type Product = {
  id: number; name: string; code: string; category: number; category_name: string; price: string | null; /** null si inconnu, ou si la personne n'est pas trésorier. */ cost: string | null;
  stock: number | null; low_stock: number; level: number; active: boolean; quote?: string | null;
};
export type Category = { id: number; name: string; color: string; kitchen: boolean; count: number };
export type Catalog = { products: Product[]; categories: Category[] };
export type Ticket = {
  id: string; seq: number; kind: string; date: string; label: string; reason: string; batch: string | null; amount: string;
  balance_after: string; color: string; account: { id: number; name: string }; entity: string; operator: string;
  cancelled: boolean; can_cancel: boolean;
};
export type Guest = {
  id: number; name: string; fams: string; proms: string; balance: string; debitable: boolean; added_by: string; share: string; can_remove: boolean;
};
export type Meal = {
  id: string; title: string; total: string; min_balance: string; status: "open" | "closed" | "dropped"; count: number; created_by: string;
  created_at: string; closed_by: string; closed_at: string | null; cancelled: boolean; guests?: Guest[];
};
export type MarketState = {
  id: number; started_at: string; running: boolean; pot: string; interval: number; left: number; krach_ago: number | null;
  items: { product: number; name: string; base: string; price: string; low: string; high: string; history: string[] }[];
};

export type Shared = {
  session: Session;
  entity: Entity;
  pgs: Pg[];
  reloadSession: () => void;
  reloadPgs: () => void;
  /** Remplace une fiche par sa version à jour, sans recharger la liste. */
  updatePg: (pg: Pg) => void;
  say: (message: string, bad?: boolean) => void;
  can: (p: Perm) => boolean;
};
export const CaisseContext = createContext<Shared | null>(null);
export const useCaisse = () => useContext(CaisseContext)!;

const EUR = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" });
export const eur = (v: string | number | null) => (v === null ? "prix libre" : EUR.format(Number(v)));
export const signed = (v: string) => (Number(v) > 0 ? `+${eur(v)}` : eur(v));

export const norm = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
export const pgText = (p: Pg) => norm(`${p.bucque} ${p.fams} ${p.proms} ${p.full_name}`);
export const pgSub = (p: Pg) => [p.fams, p.proms, p.bucque ? p.full_name : ""].filter(Boolean).join(" · ");

/** Tous les mots tapés doivent être là ; ceux qui commencent par la saisie passent devant. */
export function find<T>(list: T[], q: string, text: (x: T) => string, max = 8): T[] {
  const query = norm(q).trim();
  if (!query) return [];
  const words = query.split(/\s+/);
  const hits = list.filter((x) => words.every((w) => text(x).includes(w)));
  return hits.sort((a, b) => Number(text(b).startsWith(query)) - Number(text(a).startsWith(query))).slice(0, max);
}

/** « 5 », « 5,20 » -> "5.20" ; null si ce n'est pas un montant. */
export function parseAmount(s: string): string | null {
  const t = s.replace(/[\s€]/g, "").replace(",", ".");
  return /^\d{1,5}(\.\d{1,2})?$/.test(t) && Number(t) > 0 ? Number(t).toFixed(2) : null;
}

export const post = <T,>(path: string, json: object = {}) => api<T>(`caisse/${path}`, { method: "POST", json });
/** Degrés de pouvoir, comme sur l'ancien site. */
export const LEVELS = [0, 1, 2, 3, 4, 5];
export const newKey = () => crypto.randomUUID?.() ??
  "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) =>
    (Number(c) ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (Number(c) / 4)))).toString(16));
export const errorCode = (e: unknown) => (e instanceof ApiError ? (e.data as { code?: string } | null)?.code : undefined);
export const errorText = (e: unknown) =>
  e instanceof ApiError ? e.message : "Connexion perdue. Réessaie : l'opération ne passera pas deux fois.";

/** Lit `path` maintenant, puis toutes les `ms` tant que l'onglet est visible. */
export function usePoll<T>(path: string | null, ms = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const shown = useRef<string | null>(null);
  useEffect(() => {
    if (!path) return;
    let alive = true;
    let timer = 0;
    if (shown.current !== path) setData(null);
    const load = async () => {
      if (document.visibilityState === "visible") {
        try {
          const d = await api<T>(`caisse/${path}`);
          if (!alive) return;
          shown.current = path;
          setData(d);
          setError(null);
        } catch (e) {
          if (alive) setError(errorText(e));
        }
      }
      if (alive && ms) timer = window.setTimeout(load, ms);
    };
    load();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [path, ms, tick]);
  return { data, error, reload: useCallback(() => setTick((t) => t + 1), []) };
}

/** Raccourcis : « alt+1 », « alt+shift+n », « ctrl+k », « alt+enter »… Les chiffres sont lus par
 *  touche physique (sur un clavier français, Alt+1 envoie « & »). */
export function useKeys(map: Record<string, (() => void) | undefined | false>) {
  const ref = useRef(map);
  ref.current = map;
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const digit = /^Digit(\d)$/.exec(e.code);
      const key = e.altKey && digit ? digit[1] : e.key.toLowerCase();
      const combo = [(e.ctrlKey || e.metaKey) && "ctrl", e.altKey && "alt", e.shiftKey && "shift", key].filter(Boolean).join("+");
      const fn = ref.current[combo];
      if (!fn || document.querySelector("dialog[open]")) return;
      e.preventDefault();
      fn();
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, []);
}
