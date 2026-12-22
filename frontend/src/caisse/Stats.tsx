import { useState } from "react";
import { Link } from "react-router-dom";
import { addDays, isoDate } from "../format";
import { eur, useCaisse, usePoll } from "./lib";
import { Bars, Columns, Empty, Money } from "./ui";

type Buyer = { id: number; name: string; proms: string; amount: string; quantity: number };
type Top = { label: string; quantity: number; amount: string };
type StatsData = {
  total: string; sales: number; quantity: number; margin: string | null; margin_share: number; new_accounts: number; average_balance: string;
  per_day: { day: string; amount: string }[]; per_hour: { hour: number; amount: string }[]; per_category: { label: string; amount: string }[];
  top_products: Top[]; top_revenue: Top[]; top_accounts: Buyer[]; by_proms: { proms: string; accounts: Buyer[] }[];
  chronos: { id: number; name: string; seconds: string }[];
};
type Balance = {
  entities: { id: number; name: string; sales: string; topups: string; adjustments: string; methods: { label: string; amount: string }[]; supplies: string; profit: string; owed: string }[];
};

const day = (n: number) => isoDate(addDays(new Date(), n));
const shortDay = (iso: string) => `${iso.slice(8)}/${iso.slice(5, 7)}`;

export default function Stats() {
  const { entity, session } = useCaisse();
  const [from, setFrom] = useState(day(-29));
  const [to, setTo] = useState(day(0));
  const [all, setAll] = useState(false);
  const [tab, setTab] = useState<"stats" | "bilan">("stats");
  const everywhere = session.is_admin;
  const query = `from=${from}&to=${to}${all ? "" : `&entity=${entity.id}`}`;
  const stats = usePoll<StatsData>(tab === "stats" ? `stats?${query}` : null);
  const bilan = usePoll<Balance>(tab === "bilan" ? `bilan?${query}` : null);
  const presets: [string, number][] = [["Aujourd'hui", 0], ["7 jours", -6], ["30 jours", -29], ["1 an", -364]];
  const s = stats.data;
  const error = tab === "stats" ? stats.error : bilan.error;
  return (
    <>
      <h1>Stats</h1>
      <div className="seg"><button className={tab === "stats" ? "on" : ""} onClick={() => setTab("stats")}>Ventes</button><button className={tab === "bilan" ? "on" : ""} onClick={() => setTab("bilan")}>Recettes et dépenses</button></div>
      <div className="ks-cats" role="group" aria-label="Période">
        {presets.map(([label, n]) => <button type="button" key={label} aria-pressed={from === day(n) && to === day(0)} onClick={() => { setFrom(day(n)); setTo(day(0)); }}>{label}</button>)}
      </div>
      <div className="row ks-period">
        <label>Du<input type="date" value={from} max={to} onChange={(e) => e.target.value && setFrom(e.target.value)} /></label>
        <label>Au<input type="date" value={to} min={from} max={day(0)} onChange={(e) => e.target.value && setTo(e.target.value)} /></label>
        {everywhere && <label className="check"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />Tous les lieux</label>}
      </div>
      <p className="small">Exporter pour Excel :{" "}
        <a href={`/api/caisse/export/historique?${query}`}>historique</a>, <a href={`/api/caisse/export/produits?${query}`}>produits</a>{everywhere && <>, <a href="/api/caisse/export/pg">PG et soldes</a></>}</p>
      {error && <p className="error">{error}</p>}
      {tab === "stats" && s && (
        <>
          <div className="ks-stats">
            <div><span className="muted small">Ventes</span><b>{eur(s.total)}</b><span className="muted small">{s.sales} débucquages</span></div>
            <div><span className="muted small">Marge brute</span><b>{s.margin === null ? "inconnue" : eur(s.margin)}</b><span className="muted small">prix de revient connu pour {s.margin_share} % des ventes</span></div>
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
      {tab === "bilan" && bilan.data && (
        <div className="ks-cards">
          {bilan.data.entities.map((e) => (
            <section key={e.id} className="card">
              <h2>{e.name}</h2>
              <dl className="ks-facts">
                <dt>Débucquages et repas</dt><dd><Money value={e.sales} /></dd>
                <dt>Appros et dépenses</dt><dd><Money value={e.supplies} /></dd>
                <dt><b>Bénéfice</b></dt><dd><b><Money value={e.profit} /></b></dd>
                <dt>Recharges encaissées</dt><dd><Money value={e.topups} /></dd>
                {e.methods.map((m) => <div key={m.label} className="sub"><dt>{m.label}</dt><dd><Money value={m.amount} /></dd></div>)}
                <dt>Corrections et crédits groupés</dt><dd><Money value={e.adjustments} /></dd>
                <dt><b>Ce que le Cercle doit à ce lieu</b></dt><dd><b><Money value={e.owed} /></b></dd>
              </dl>
              <p className="muted small">Débucquages moins recharges et corrections. Négatif : c'est ce lieu qui doit au Cercle.</p>
            </section>
          ))}
        </div>
      )}
    </>
  );
}

const Ranking = ({ rows }: { rows: Buyer[] }) => (
  <ol className="ks-rank">
    {rows.map((b) => <li key={b.id}><Link className="ks-grow" to={`/caisse/pg/${b.id}`}>{b.name}</Link><span className="ks-money">{eur(b.amount)}</span></li>)}
  </ol>
);
