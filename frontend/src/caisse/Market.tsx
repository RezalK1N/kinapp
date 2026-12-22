import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { errorText, eur, norm, post, signed, useCaisse, usePoll, type Catalog, type MarketState } from "./lib";
import { Empty, Modal, Money } from "./ui";

type Reply = { market: MarketState | null; last: MarketState | null };

const SETTINGS = [
  ["sensitivity", "Sensibilité (1 à 10)", "5", "Centimes de hausse par unité achetée."],
  ["max_step", "Hausse max par achat (€)", "0,40", "Bloque les variations extrêmes."],
  ["down_ratio", "Part redistribuée en baisse (0 à 1)", "0,70", "0,70 : 1 € de hausse fait baisser les autres de 0,70 €."],
  ["splash", "Produits qui baissent", "5", "Tirés au hasard à chaque achat."],
  ["interval", "Durée d'un cycle (s)", "180", "Un krach peut tomber à la fin de chaque cycle."],
  ["krach_chance", "Chance de krach par cycle (%)", "2", "0 pour désactiver."],
  ["krach_pot", "Cagnotte min pour un krach (€)", "15", "Le krach se paie avec ce que la Bourse a rapporté."],
] as const;

export default function Market() {
  const { entity, can, say } = useCaisse();
  const state = usePoll<Reply>(`bourse?entity=${entity.id}`, 4000);
  const catalog = usePoll<Catalog>(can("market") ? `produits?entity=${entity.id}` : null);
  const [conf, setConf] = useState<Record<string, string>>(Object.fromEntries(SETTINGS.map(([k, , v]) => [k, v])));
  const [picked, setPicked] = useState<Record<number, { low: string; high: string }>>({});
  const [q, setQ] = useState("");
  const [ask, setAsk] = useState<"stop" | "krach" | null>(null);
  const m = state.data?.market;
  const last = state.data?.last;
  const priced = (catalog.data?.products ?? []).filter((p) => Number(p.price) > 0);
  const n = Object.keys(picked).length;

  async function start() {
    try {
      await post("bourse", { entity: entity.id, ...conf, items: Object.entries(picked).map(([product, r]) => ({ product: Number(product), ...r })) });
      state.reload();
      say("La Bourse est ouverte. Les cours remplacent les prix à la caisse.");
    } catch (e) {
      say(errorText(e), true);
    }
  }

  return (
    <>
      <div className="ks-title"><h1>Bourse de Wall Street</h1><Link className="btn sm" to="/caisse/bourse/ecran" target="_blank">Écran projecteur</Link></div>
      {state.error && <p className="error">{state.error}</p>}
      {m ? (
        <>
          <div className="ks-stats"><div><span className="muted small">Cagnotte</span><Money value={m.pot} plus /></div>
            <div><span className="muted small">Fin du cycle</span><b>{m.left} s</b></div></div>
          {can("market") && <div className="row"><button className="btn ks-danger" onClick={() => setAsk("krach")}>Déclencher un krach</button><button className="btn ghost" onClick={() => setAsk("stop")}>Fermer la Bourse</button></div>}
          <div className="ks-table-box">
            <table className="ks-table">
              <thead><tr><th>Produit</th><th className="num">Normal</th><th className="num">Cours</th><th className="num">Écart</th><th className="num wide-only">Min</th><th className="num wide-only">Max</th></tr></thead>
              <tbody>{m.items.map((i) => (
                <tr key={i.product}><td>{i.name}</td><td className="num">{eur(i.base)}</td><td className="num"><b>{eur(i.price)}</b></td>
                  <td className="num">{signed((Number(i.price) - Number(i.base)).toFixed(2))}</td><td className="num wide-only">{eur(i.low)}</td><td className="num wide-only">{eur(i.high)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </>
      ) : state.data && (
        <>
          {last && <p>Dernière Bourse : cagnotte finale <Money value={last.pot} plus />.</p>}
          {!can("market") ? <Empty>Aucune Bourse ouverte.</Empty> : (
            <form className="form" onSubmit={(e) => { e.preventDefault(); void start(); }}>
              <p className="muted">Chaque achat fait monter le produit et baisser quelques autres. Les prix de la carte ne changent pas et reviennent à la fermeture.</p>
              <div className="ks-two">
                {SETTINGS.map(([k, label, , help]) => (
                  <label key={k}>{label}<input inputMode="decimal" value={conf[k]} onChange={(e) => setConf({ ...conf, [k]: e.target.value })} /><span className="muted small">{help}</span></label>
                ))}
              </div>
              <h2>Produits en Bourse ({n})</h2>
              <input className="ks-input" type="search" aria-label="Filtrer les produits" placeholder="Filtrer les produits" value={q} onChange={(e) => setQ(e.target.value)} />
              <div className="ks-table-box ks-tall">
                <table className="ks-table">
                  <thead><tr><th>Produit</th><th className="num">Prix</th><th>Min (€)</th><th>Max (€)</th></tr></thead>
                  <tbody>{priced.filter((p) => norm(`${p.name} ${p.category_name}`).includes(norm(q))).map((p) => {
                    const r = picked[p.id];
                    const price = Number(p.price);
                    return (
                      <tr key={p.id}>
                        <td><label className="check"><input type="checkbox" checked={!!r} onChange={(e) => {
                          const next = { ...picked };
                          if (e.target.checked) next[p.id] = { low: Math.max(0.01, price / 2).toFixed(2).replace(".", ","), high: (price * 2).toFixed(2).replace(".", ",") };
                          else delete next[p.id];
                          setPicked(next);
                        }} />{p.name}</label></td>
                        <td className="num">{eur(p.price)}</td>
                        {(["low", "high"] as const).map((k) => <td key={k}>{r && <input inputMode="decimal" aria-label={`${k === "low" ? "Min" : "Max"} de ${p.name}`} value={r[k]} onChange={(e) => setPicked({ ...picked, [p.id]: { ...r, [k]: e.target.value } })} />}</td>)}
                      </tr>
                    );
                  })}</tbody>
                </table>
              </div>
              <button className="btn" disabled={n < 2}>Ouvrir la Bourse avec {n} produits</button>
            </form>
          )}
        </>
      )}
      {ask === "krach" && <Modal title="Déclencher un krach ?" danger action="Krach" onClose={() => setAsk(null)} onSubmit={async () => { await post("bourse/krach", { entity: entity.id }); setAsk(null); state.reload(); }}><p>Tous les cours tombent à leur minimum, et l'écran du bar l'annonce.</p></Modal>}
      {ask === "stop" && <Modal title="Fermer la Bourse ?" action="Fermer la Bourse" onClose={() => setAsk(null)} onSubmit={async () => { await api(`caisse/bourse?entity=${entity.id}`, { method: "DELETE" }); setAsk(null); state.reload(); }}><p>Les prix normaux reviennent tout de suite.</p></Modal>}
    </>
  );
}

function Spark({ points }: { points: string[] }) {
  const v = points.map(Number);
  if (v.length < 2) return <svg className="ks-spark" viewBox="0 0 100 30" aria-hidden="true" />;
  const min = Math.min(...v);
  const span = Math.max(...v) - min || 1;
  return (
    <svg className="ks-spark" viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden="true">
      <polyline points={v.map((x, i) => `${(i / (v.length - 1)) * 100},${28 - ((x - min) / span) * 26}`).join(" ")} />
    </svg>
  );
}

/** Écran du bar : plein écran, lisible de loin. Vert = moins cher que d'habitude, bonne affaire. */
export function Projector() {
  const { entity } = useCaisse();
  const { data, error } = usePoll<Reply>(`bourse?entity=${entity.id}`, 3000);
  const m = data?.market;
  const [left, setLeft] = useState(0);
  useEffect(() => {
    if (!m) return;
    setLeft(m.left);
    const t = setInterval(() => setLeft((x) => Math.max(0, x - 1)), 1000);
    return () => clearInterval(t);
  }, [m]);
  const krach = m?.krach_ago !== null && m?.krach_ago !== undefined && m.krach_ago < 12;
  return (
    <div className="ks-wall">
      <header><h1>Wall Street {entity.name}</h1><span className={m ? "open" : "closed"}>{m ? "Marché ouvert" : "Marché fermé"}</span>
        <button type="button" onClick={() => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen())}>Plein écran</button></header>
      {error && <p>{error}</p>}
      <div className="ks-wall-grid">
        {m?.items.map((i) => {
          const d = Number(i.price) - Number(i.base);
          return (
            <div key={i.product} className={d > 0 ? "up" : d < 0 ? "down" : ""}>
              <span className="name">{i.name}</span>
              <span className="price">{eur(i.price)} <small>{d > 0 ? "▲" : d < 0 ? "▼" : ""}</small></span>
              <Spark points={i.history} />
            </div>
          );
        })}
      </div>
      {m && <div className="ks-wall-timer"><span style={{ width: `${100 - (left / m.interval) * 100}%` }} /></div>}
      {krach && <div className="ks-krach" role="alert"><b>Krach boursier</b><span>Tous les prix s'effondrent. Foncez au bar !</span></div>}
    </div>
  );
}
