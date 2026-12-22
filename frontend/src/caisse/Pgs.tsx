import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { fmtDay } from "../format";
import { errorText, eur, norm, pgSub, pgText, post, useCaisse, usePoll, type Pg, type PgFull, type Ticket } from "./lib";
import { TicketList } from "./Till";
import { Bars, Columns, Empty, Modal, Money } from "./ui";

const days = (iso: string) => Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 86400000));

type Sort = "name" | "proms" | "balance";
const FILTERS = [["tous", "Tous"], ["negats", "En négat's"], ["cinq", "Moins de 5 €"], ["bloques", "Bloqués"]] as const;

export default function PgList() {
  const { pgs, can, updatePg, say } = useCaisse();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<{ by: Sort; down: boolean }>({ by: "name", down: false });
  const filter = params.get("filtre") ?? "tous";
  const words = norm(q).split(/\s+/).filter(Boolean);
  const rows = pgs.filter((p) =>
    words.every((w) => pgText(p).includes(w))
    && (filter !== "negats" || Number(p.balance) < 0)
    && (filter !== "cinq" || (Number(p.balance) >= 0 && Number(p.balance) < 5))
    && (filter !== "bloques" || !p.debitable));
  rows.sort((a, b) => (sort.by === "balance" ? Number(a.balance) - Number(b.balance)
    : sort.by === "proms" ? a.proms.localeCompare(b.proms, "fr", { numeric: true }) : a.name.localeCompare(b.name, "fr")) * (sort.down ? -1 : 1));
  const total = rows.reduce((s, p) => s + Math.round(Number(p.balance) * 100), 0) / 100;
  const [limit, setLimit] = useState(100);
  const head = (by: Sort, label: string, num = false) => (
    <th className={num ? "num" : ""} aria-sort={sort.by === by ? (sort.down ? "descending" : "ascending") : undefined}>
      <button type="button" onClick={() => setSort({ by, down: sort.by === by && !sort.down })}>{label}{sort.by === by && (sort.down ? " ↓" : " ↑")}</button>
    </th>
  );
  return (
    <>
      <div className="ks-title"><h1>PG</h1>{can("accounts") && <button className="btn sm" onClick={() => setParams({ ajouter: "1" })}>Ajouter un PG</button>}</div>
      <input className="ks-input" type="search" aria-label="Chercher un PG" placeholder="Bucque, fam's, prom's, nom" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
      <div className="ks-cats" role="group" aria-label="Filtre">
        {FILTERS.map(([k, label]) => <button type="button" key={k} aria-pressed={filter === k} onClick={() => setParams(k === "tous" ? {} : { filtre: k })}>{label}</button>)}
      </div>
      <p className="muted small">{rows.length} PG, {eur(total)} au total</p>
      <div className="ks-table-box">
        <table className="ks-table">
          <thead><tr>{head("name", "PG")}{head("proms", "Prom's")}<th className="wide-only">Nom</th>{head("balance", "Solde", true)}</tr></thead>
          <tbody>
            {rows.slice(0, limit).map((p) => (
              <tr key={p.id}>
                <td><Link to={`/caisse/pg/${p.id}`}>{p.name}</Link> <span className="muted small">{p.fams}</span>{!p.debitable && <span className="ks-tag bad">bloqué</span>}</td>
                <td>{p.proms}</td><td className="wide-only">{p.full_name}</td>
                <td className="num"><Money value={p.balance} />{p.negative_since && <div className="muted small">{days(p.negative_since)} j</div>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > limit && <button className="btn ghost" onClick={() => setLimit(limit + 200)}>Voir plus</button>}
      {params.get("ajouter") && can("accounts") && (
        <AccountForm close={() => setParams({})} done={(a) => { updatePg(a); say(`${a.name} ajouté.`); navigate(`/caisse?pg=${a.id}`); }} />
      )}
    </>
  );
}

export function NegativeList({ onPick }: { onPick: (p: Pg) => void }) {
  const { pgs } = useCaisse();
  const rows = pgs.filter((p) => Number(p.balance) < 0).sort((a, b) => Number(a.balance) - Number(b.balance));
  if (!rows.length) return <Empty>Personne n'est en négat's.</Empty>;
  return (
    <ul className="ks-picklist">
      {rows.map((p) => (
        <li key={p.id}><button type="button" onClick={() => onPick(p)}>
          <span className="ks-grow"><b>{p.name}</b> <span className="muted small">{pgSub(p)}</span></span>
          {p.negative_since && <span className="muted small">{days(p.negative_since)} j</span>}<Money value={p.balance} />
        </button></li>
      ))}
    </ul>
  );
}

type AccountStats = { months: { month: string; amount: string }[]; top: { label: string; quantity: number; amount: string }[]; topups: { label: string; amount: string }[] };

export function PgPage() {
  const id = Number(useParams().id);
  const { can, updatePg, say, pgs } = useCaisse();
  const pg = usePoll<PgFull>(`pg/${id}`);
  const stats = usePoll<AccountStats>(`pg/${id}/stats`);
  const [tab, setTab] = useState<"historique" | "stats">("historique");
  const [edit, setEdit] = useState(false);
  const [items, setItems] = useState<Ticket[] | undefined>();
  const [next, setNext] = useState<number | null>(null);
  const load = (before?: number) => api<{ items: Ticket[]; next: number | null }>(`caisse/operations?account=${id}${before ? `&before=${before}` : ""}`)
    .then((d) => { setItems((o) => (before ? [...(o ?? []), ...d.items] : d.items)); setNext(d.next); })
    .catch((e) => say(errorText(e), true));
  useEffect(() => { void load(); }, [id]);
  if (pg.error) return <p className="error">{pg.error}</p>;
  if (!pg.data) return <Empty>Chargement…</Empty>;
  const p = pg.data;
  const live = pgs.find((x) => x.id === id);
  return (
    <>
      <div className={`ks-pg${Number(p.balance) < 0 ? " neg" : ""}`}>
        <div className="ks-grow"><h1>{p.name}</h1><p className="muted">{pgSub(p)}</p></div>
        <div className="ks-balance">{eur((live ?? p).balance)}</div>
      </div>
      <div className="row">
        {!p.archived && <Link className="btn" to={`/caisse?pg=${id}`}>Débucquer</Link>}
        {can("accounts") && <button className="btn ghost" onClick={() => setEdit(true)}>Modifier ou bloquer</button>}
      </div>
      <dl className="ks-facts">
        {p.negative_since && <><dt>En négat's depuis</dt><dd>{fmtDay(p.negative_since)} ({days(p.negative_since)} jours)</dd></>}
        <dt>Débucquable</dt><dd>{p.archived ? "archivé" : p.debitable ? "oui" : "non"}</dd>
        {p.chrono && <><dt>ChronoPlax</dt><dd>{p.chrono.replace(".", ",")} s</dd></>}
        {p.phone && <><dt>Blairal</dt><dd>{p.phone}</dd></>}
        {p.email && <><dt>Mail</dt><dd>{p.email}</dd></>}
      </dl>
      {p.note && <p className="ks-alert">{p.note}</p>}
      <div className="seg">
        <button className={tab === "historique" ? "on" : ""} onClick={() => setTab("historique")}>Historique</button>
        <button className={tab === "stats" ? "on" : ""} onClick={() => setTab("stats")}>Stats</button>
      </div>
      {tab === "historique" ? (
        <><TicketList items={items} hidePg />{next && <button className="btn ghost" onClick={() => load(next)}>Plus ancien</button>}</>
      ) : stats.data ? (
        <div className="ks-cards">
          <section className="card"><h2>Dépenses par mois</h2>
            {stats.data.months.length ? <Columns label="Dépenses par mois" rows={stats.data.months.map((m) => ({ label: m.month, value: Number(m.amount) }))} /> : <Empty>Aucune dépense.</Empty>}</section>
          <section className="card"><h2>Produits préférés</h2><Bars rows={stats.data.top.map((t) => ({ label: t.label, value: t.quantity }))} unit={(v) => `× ${v}`} /></section>
          <section className="card"><h2>Recharges</h2><Bars rows={stats.data.topups.map((t) => ({ label: t.label, value: Number(t.amount) }))} /></section>
        </div>
      ) : <Empty>Chargement…</Empty>}
      {edit && <AccountForm id={id} close={() => setEdit(false)} done={(a) => { setEdit(false); updatePg(a); pg.reload(); say("Fiche enregistrée."); }} />}
    </>
  );
}

const FIELDS = [["bucque", "Bucque"], ["fams", "Fam's"], ["proms", "Prom's"], ["first_name", "Prénom"], ["last_name", "Nom"], ["phone", "Blairal"], ["email", "Mail"]] as const;

export function AccountForm({ id, close, done }: { id?: number; close: () => void; done: (a: PgFull) => void }) {
  const [v, setV] = useState<Record<string, string | boolean> | null>(id ? null : { debitable: true });
  useEffect(() => { if (id) api<PgFull>(`caisse/pg/${id}`).then((p) => setV({ ...p } as never)).catch(() => close()); }, [id]);
  if (!v) return null;
  const set = (k: string, x: string | boolean) => setV({ ...v, [k]: x });
  return (
    <Modal title={id ? "Modifier la fiche" : "Ajouter un PG"} action="Enregistrer" onClose={close} onSubmit={async () => {
      const json: Record<string, unknown> = { debitable: v.debitable, note: v.note ?? "" };
      if (id) json.archived = v.archived;
      for (const [k] of FIELDS) json[k] = v[k] ?? "";
      done(id ? await api<PgFull>(`caisse/pg/${id}`, { method: "PATCH", json }) : await post<PgFull>("pg", json));
    }}>
      <div className="ks-two">
        {FIELDS.map(([k, label], i) => <label key={k}>{label}<input autoFocus={!i} value={String(v[k] ?? "")} onChange={(e) => set(k, e.target.value)} /></label>)}
      </div>
      <label>Note interne (visible à la caisse)<textarea rows={2} maxLength={1000} value={String(v.note ?? "")} onChange={(e) => set("note", e.target.value)} /></label>
      <label className="check"><input type="checkbox" checked={!!v.debitable} onChange={(e) => set("debitable", e.target.checked)} />Débucquable (décoché = bloqué)</label>
      {id && <label className="check"><input type="checkbox" checked={!!v.archived} onChange={(e) => set("archived", e.target.checked)} />Archivé (solde à 0 € obligatoire)</label>}
    </Modal>
  );
}
