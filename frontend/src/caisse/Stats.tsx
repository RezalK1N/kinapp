import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { addDays, isoDate } from "../format";
import { eur, useCaisse, usePoll } from "./lib";
import { Bars, Columns, Empty } from "./ui";

type Buyer = { id: number; name: string; proms: string; amount: string; quantity: number };
type Top = { label: string; quantity: number; amount: string };
type StatsData = {
  total: string; sales: number; quantity: number; margin: string | null; margin_share: number; new_accounts: number; average_balance: string;
  per_day: { day: string; amount: string }[]; per_hour: { hour: number; amount: string }[]; per_category: { label: string; amount: string }[];
  top_products: Top[]; top_revenue: Top[]; top_accounts: Buyer[]; by_proms: { proms: string; accounts: Buyer[] }[];
  chronos: { id: number; name: string; seconds: string }[];
};

export const day = (n: number) => isoDate(addDays(new Date(), n));
const shortDay = (iso: string) => `${iso.slice(8)}/${iso.slice(5, 7)}`;

export default function Stats() {
  const { entity, session, can } = useCaisse();
  const [from, setFrom] = useState(day(-29));
  const [to, setTo] = useState(day(0));
  const [all, setAll] = useState(false);
  const query = `from=${from}&to=${to}${all ? "" : `&entity=${entity.id}`}`;
  const stats = usePoll<StatsData>(`stats?${query}`);
  const s = stats.data;
  return (
    <>
      <h1>Stats</h1>
      <Period from={from} to={to} set={(a, b) => { setFrom(a); setTo(b); }}>
        {session.sees_all_stats && <label className="check"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />Tous les lieux</label>}
      </Period>
      <Exports query={query} />
      {stats.error && <p className="error">{stats.error}</p>}
      {s && (
        <>
          <div className="ks-stats">
            <div><span className="muted small">Ventes</span><b>{eur(s.total)}</b><span className="muted small">{s.sales} débucquages</span></div>
            {can("treasury") && <div><span className="muted small">Marge brute</span><b>{s.margin === null ? "inconnue" : eur(s.margin)}</b><span className="muted small">prix de revient connu pour {s.margin_share} % des ventes</span></div>}
            <div><span className="muted small">Solde moyen</span><b>{eur(s.average_balance)}</b><span className="muted small">tous les PG</span></div>
            <div><span className="muted small">Nouveaux PG</span><b>{s.new_accounts}</b></div>
          </div>
          {s.sales === 0 ? <Empty>Aucune vente sur cette période.</Empty> : (
            <div className="ks-cards">
              <section className="card span"><h2>Ventes par jour</h2><Columns label="Ventes par jour" rows={s.per_day.map((d) => ({ label: shortDay(d.day), value: Number(d.amount) }))} /></section>
              <section className="card span"><h2>Ventes par heure</h2><Columns label="Ventes par heure" rows={s.per_hour.map((h) => ({ label: `${h.hour} h`, value: Number(h.amount) }))} /></section>
              <section className="card"><h2>Par catégorie</h2><Bars rows={s.per_category.map((c) => ({ label: c.label, value: Number(c.amount) }))} /></section>
              <section className="card"><h2>Les plus vendus</h2><Bars rows={s.top_products.map((p) => ({ label: p.label, value: p.quantity }))} unit={(v) => `× ${v}`} /></section>
              <section className="card"><h2>Les plus gros revenus</h2><Bars rows={s.top_revenue.map((p) => ({ label: p.label, value: Number(p.amount) }))} /></section>
              <section className="card"><h2>Plus gros consommateurs</h2><Ranking rows={s.top_accounts} /></section>
              {s.by_proms.map((g) => <section key={g.proms} className="card"><h2>Prom's {g.proms}</h2><Ranking rows={g.accounts} /></section>)}
            </div>
          )}
          {s.chronos.length > 0 && <section className="card"><h2>ChronoPlax</h2><ol className="ks-rank">{s.chronos.map((c) => <li key={c.id}><Link className="ks-grow" to={`/caisse/pg/${c.id}`}>{c.name}</Link><span className="ks-money">{c.seconds.replace(".", ",")} s</span></li>)}</ol></section>}
        </>
      )}
    </>
  );
}

/** Choix de la période, avec ses raccourcis. */
export function Period({ from, to, set, children }: { from: string; to: string; set: (from: string, to: string) => void; children?: ReactNode }) {
  const presets: [string, number][] = [["Aujourd'hui", 0], ["7 jours", -6], ["30 jours", -29], ["1 an", -364]];
  return (
    <>
      <div className="ks-cats" role="group" aria-label="Période">
        {presets.map(([label, n]) => <button type="button" key={label} aria-pressed={from === day(n) && to === day(0)} onClick={() => set(day(n), day(0))}>{label}</button>)}
      </div>
      <div className="row ks-period">
        <label>Du<input type="date" value={from} max={to} onChange={(e) => e.target.value && set(e.target.value, to)} /></label>
        <label>Au<input type="date" value={to} min={from} max={day(0)} onChange={(e) => e.target.value && set(from, e.target.value)} /></label>
        {children}
      </div>
    </>
  );
}

export type Export = { key: string; label: string };

/** Fichiers pour Excel, sur la période et le lieu affichés. */
export function Exports({ query }: { query: string }) {
  const { data } = usePoll<Export[]>(`export?${query}`);
  return (
    <details className="ks-exports">
      <summary>Exporter pour Excel</summary>
      <ul>{data?.map((x) => <li key={x.key}><a href={`/api/caisse/export/${x.key}?${query}`}>{x.label}</a></li>)}</ul>
    </details>
  );
}

const Ranking = ({ rows }: { rows: Buyer[] }) => (
  <ol className="ks-rank">
    {rows.map((b) => <li key={b.id}><Link className="ks-grow" to={`/caisse/pg/${b.id}`}>{b.name}</Link><span className="ks-money">{eur(b.amount)}</span></li>)}
  </ol>
);
