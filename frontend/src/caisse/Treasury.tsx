import { useState } from "react";
import { api } from "../api";
import { fmtAgo } from "../format";
import { eur, post, useCaisse, usePoll } from "./lib";
import { day, Exports, Period, type Export } from "./Stats";
import { Empty, Modal, Money } from "./ui";

type Row = {
  month: string | null; id: number; name: string; sales: string; meals: string; topups: string; adjustments: string;
  methods: { label: string; amount: string }[]; supplies: string; profit: string; owed: string;
};
type Key = { id: number; name: string; created_at: string; used_at: string | null };
type Tab = "mois" | "periode" | "cles";

const COLUMNS = [["sales", "Ventes et repas"], ["topups", "Recharges encaissées"], ["adjustments", "Corrections"], ["supplies", "Dépenses"],
  ["profit", "Résultat"], ["owed", "À envoyer du compte O"]] as const;
const monthName = (m: string, options: Intl.DateTimeFormatOptions = { month: "long", year: "numeric" }) =>
  new Date(`${m}-15T12:00`).toLocaleDateString("fr-FR", options);
const sum = (rows: Row[], k: (typeof COLUMNS)[number][0]) => (rows.reduce((s, r) => s + Math.round(Number(r[k]) * 100), 0) / 100).toFixed(2);
/** Un lieu où il ne s'est rien passé n'encombre pas la fiche. */
const alive = (r: Row) => COLUMNS.some(([k]) => Number(r[k]) !== 0);

/** Trésoriers et admins : argent de chaque lieu, mois par mois, exports et clés d'export. */
export default function Treasury() {
  const { can } = useCaisse();
  const [tab, setTab] = useState<Tab>("mois");
  if (!can("treasury")) return <Empty>Réservé aux trésoriers.</Empty>;
  const tabs: [Tab, string][] = [["mois", "Fiche du mois"], ["periode", "Sur une période"], ["cles", "Exports automatiques"]];
  return (
    <>
      <h1>Trésorerie</h1>
      <div className="seg three">{tabs.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}</div>
      {tab === "mois" ? <Months /> : tab === "periode" ? <Range /> : <Keys />}
    </>
  );
}

const useScope = () => {
  const { entity, session } = useCaisse();
  return session.treasurer ? "" : `entity=${entity.id}`;
};

function Months() {
  const scope = useScope();
  const { data, error } = usePoll<{ rows: Row[] }>(`mois?${scope}`);
  const [chosen, setChosen] = useState("");
  const rows = (data?.rows ?? []).filter(alive);
  const months = [...new Set(rows.map((r) => r.month!))];
  const month = months.includes(chosen) ? chosen : months[0];
  const now = rows.filter((r) => r.month === month);
  const places = [...new Map(rows.map((r) => [r.id, r.name]))];
  const cell = (m: string, id: number) => rows.find((r) => r.month === m && r.id === id)?.supplies;
  if (error) return <p className="error">{error}</p>;
  if (data && !rows.length) return <Empty>Aucun mouvement ces 12 derniers mois.</Empty>;
  if (!month) return <Empty>Chargement…</Empty>;
  return (
    <>
      <div className="row ks-period">
        <label>Mois<select value={month} onChange={(e) => setChosen(e.target.value)}>{months.map((m) => <option key={m} value={m}>{monthName(m)}</option>)}</select></label>
        <a className="btn ghost sm" href={`/api/caisse/export/fiche-mensuelle?${scope}`}>Exporter les 12 mois pour Excel</a>
      </div>
      <SheetTable rows={now} caption={`Fiche de ${monthName(month)}`} />
      <Formula />
      <h2>Dépenses mois par mois</h2>
      <div className="ks-table-box">
        <table className="ks-table">
          <thead><tr><th>Mois</th>{places.map(([id, name]) => <th key={id} className="num">{name}</th>)}{places.length > 1 && <th className="num">Total</th>}</tr></thead>
          <tbody>
            {months.map((m) => (
              <tr key={m}><td><button type="button" className="ks-name" onClick={() => setChosen(m)}>{monthName(m, { month: "short", year: "numeric" })}</button></td>
                {places.map(([id]) => <td key={id} className="num">{Number(cell(m, id) ?? 0) ? eur(cell(m, id)!) : "0"}</td>)}
                {places.length > 1 && <td className="num"><b>{eur(sum(rows.filter((r) => r.month === m), "supplies"))}</b></td>}</tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">Les dépenses viennent de l'onglet Appros : produits achetés et « dépense sans produit ».</p>
    </>
  );
}

const Formula = () => (
  <p className="muted small">À envoyer du compte O = ventes et repas, moins ce qui a été rechargé ou corrigé sur place. Si c'est négatif, c'est le lieu qui doit cette somme au compte O.</p>
);

function SheetTable({ rows, caption }: { rows: Row[]; caption: string }) {
  return (
    <div className="ks-table-box">
      <table className="ks-table ks-sheet">
        <caption>{caption}</caption>
        <thead><tr><th>Lieu</th>{COLUMNS.map(([k, l]) => <th key={k} className="num">{l}</th>)}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}><td>{r.name}</td>
              {COLUMNS.map(([k]) => <td key={k} className="num" title={k === "topups" ? r.methods.map((m) => `${m.label} : ${eur(m.amount)}`).join("\n") : undefined}>
                {k === "owed" || k === "profit" ? <b><Money value={r[k]} /></b> : eur(r[k])}</td>)}</tr>
          ))}
        </tbody>
        {rows.length > 1 && <tfoot><tr><td>Total</td>{COLUMNS.map(([k]) => <td key={k} className="num">{eur(sum(rows, k))}</td>)}</tr></tfoot>}
      </table>
    </div>
  );
}

function Range() {
  const scope = useScope();
  const [from, setFrom] = useState(day(-29));
  const [to, setTo] = useState(day(0));
  const query = `from=${from}&to=${to}${scope && `&${scope}`}`;
  const { data, error } = usePoll<{ entities: Row[] }>(`bilan?${query}`);
  const rows = data?.entities.filter(alive) ?? [];
  return (
    <>
      <Period from={from} to={to} set={(a, b) => { setFrom(a); setTo(b); }} />
      <Exports query={query} />
      {error && <p className="error">{error}</p>}
      {data && !rows.length && <Empty>Aucun mouvement sur cette période.</Empty>}
      {rows.length > 0 && <><SheetTable rows={rows} caption="Recettes et dépenses" /><Formula /></>}
    </>
  );
}

function Keys() {
  const scope = useScope();
  const { say, session } = useCaisse();
  const keys = usePoll<Key[]>("cles");
  const list = usePoll<Export[]>(`export?${scope}`);
  const [add, setAdd] = useState(false);
  const [name, setName] = useState("");
  const [value, setValue] = useState("");
  const [drop, setDrop] = useState<Key | null>(null);
  const base = `${location.origin}/api/caisse/export/`;
  return (
    <>
      <p className="muted">Une clé permet à un tableur ou à un script de lire les exports tout seul, sans te connecter. Elle ne peut rien modifier, et elle s'arrête si tu n'es plus trésorier.</p>
      <div className="ks-title"><h2>Mes clés</h2><button className="btn sm" onClick={() => { setName(""); setValue(""); setAdd(true); }}>Créer une clé</button></div>
      {keys.data?.length === 0 && <Empty>Aucune clé.</Empty>}
      <ul className="ks-tickets">
        {keys.data?.map((k) => (
          <li key={k.id}><div className="ks-grow"><b>{k.name}</b><span className="muted small">créée {fmtAgo(k.created_at)}, {k.used_at ? `utilisée ${fmtAgo(k.used_at)}` : "jamais utilisée"}</span></div>
            <button type="button" className="link danger" onClick={() => setDrop(k)}>Supprimer</button></li>
        ))}
      </ul>
      <h2>Adresses à lire</h2>
      <p className="muted small">Dans Excel : Données, À partir du web, Avancé. Mets l'adresse, puis l'en-tête <code>Authorization</code> avec la valeur <code>Bearer</code> suivie d'un espace et de ta clé.
        On peut finir l'adresse par <code>?from=2026-09-01&amp;to=2026-09-30&amp;entity=1&amp;sortie=json</code> : dates, numéro du lieu, format pour un script.</p>
      <p className="muted small">Numéros des lieux : {session.entities.map((e) => `${e.name} ${e.id}`).join(", ")}.</p>
      <ul className="ks-orders ks-urls">
        {list.data?.map((x) => <li key={x.key}><span className="ks-grow">{x.label}</span><code>{base}{x.key}</code></li>)}
      </ul>
      {add && !value && (
        <Modal title="Créer une clé" action="Créer" disabled={!name.trim()} onClose={() => setAdd(false)}
          onSubmit={async () => { setValue((await post<Key & { value: string }>("cles", { name })).value); keys.reload(); }}>
          <label>À quoi elle sert<input autoFocus required maxLength={60} value={name} onChange={(e) => setName(e.target.value)} placeholder="Excel de la compta" /></label>
        </Modal>
      )}
      {value && (
        <Modal title="Ta clé" onClose={() => { setAdd(false); setValue(""); }}>
          <p>Copie-la maintenant : elle ne sera plus jamais affichée. Garde-la pour toi, elle donne accès aux soldes des PG.</p>
          <label>Clé<input readOnly value={value} onFocus={(e) => e.target.select()} /></label>
          <button type="button" className="btn ghost sm" onClick={() => navigator.clipboard.writeText(value).then(() => say("Clé copiée.")).catch(() => say("Copie impossible : sélectionne-la à la main.", true))}>Copier</button>
        </Modal>
      )}
      {drop && (
        <Modal title={`Supprimer « ${drop.name} » ?`} danger action="Supprimer" onClose={() => setDrop(null)}
          onSubmit={async () => { await api(`caisse/cles/${drop.id}`, { method: "DELETE" }); setDrop(null); keys.reload(); say("Clé supprimée."); }}>
          <p>Ce qui l'utilise ne pourra plus lire les exports.</p>
        </Modal>
      )}
    </>
  );
}
