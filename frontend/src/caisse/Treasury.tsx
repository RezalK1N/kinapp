import { useState } from "react";
import { api } from "../api";
import { fmtAgo } from "../format";
import { eur, post, useCaisse, usePoll } from "./lib";
import { day, Exports, Period, type Export } from "./Stats";
import { Empty, Modal, Money } from "./ui";

type Row = {
  month: string | null; id: number; name: string; sales: string; meals: string; topups: string; adjustments: string;
  methods: { label: string; amount: string }[]; supplies: string; profit: string;
};
type Key = { id: number; name: string; created_at: string; used_at: string | null };
type Tab = "mois" | "periode" | "cles";

const COLUMNS = [["sales", "Chiffre d'affaires"], ["topups", "Recharges encaissées"], ["adjustments", "Corrections"], ["supplies", "Dépenses"],
  ["profit", "Résultat"]] as const;
const monthName = (m: string) => new Date(`${m}-15T12:00`).toLocaleDateString("fr-FR", { month: "long", year: "numeric" });
const sum = (rows: Row[], k: (typeof COLUMNS)[number][0]) => (rows.reduce((s, r) => s + Math.round(Number(r[k]) * 100), 0) / 100).toFixed(2);
/** Un lieu où il ne s'est rien passé n'encombre pas la fiche. */
const alive = (r: Row) => COLUMNS.some(([k]) => Number(r[k]) !== 0);

/** Trésoriers et admins : argent de chaque lieu, mois par mois, exports et clés d'export. */
export default function Treasury() {
  const { can } = useCaisse();
  const [tab, setTab] = useState<Tab>("mois");
  if (!can("treasury")) return <Empty>Réservé aux trésoriers.</Empty>;
  const tabs: [Tab, string][] = [["mois", "Par mois"], ["periode", "Sur une période"], ["cles", "Exports automatiques"]];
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
  const rows = (data?.rows ?? []).filter(alive);
  if (error) return <p className="error">{error}</p>;
  if (!data) return <Empty>Chargement…</Empty>;
  if (!rows.length) return <Empty>Aucun mouvement ces 12 derniers mois.</Empty>;
  return (
    <>
      <div className="ks-title"><h2>Chiffre d'affaires par mois</h2>
        <a className="btn ghost sm" href={`/api/caisse/export/fiche-mensuelle?${scope}`}>Exporter pour Excel</a></div>
      <MonthTable rows={rows} of="sales" />
      <p className="muted small">Tout ce qui a été débité dans chaque lieu, repas compris et annulations déduites. C'est le chiffre à prendre pour équilibrer les comptes O.</p>
      <h2>Dépenses par mois</h2>
      <MonthTable rows={rows} of="supplies" />
      <p className="muted small">Les dépenses viennent de l'onglet Appros : produits achetés et « dépense sans produit ».</p>
    </>
  );
}

/** Une ligne par mois, une colonne par lieu où ce montant existe. */
function MonthTable({ rows, of }: { rows: Row[]; of: "sales" | "supplies" }) {
  const used = rows.filter((r) => Number(r[of]) !== 0);
  const months = [...new Set(used.map((r) => r.month!))];
  const places = [...new Map(used.map((r) => [r.id, r.name]))];
  const cell = (m: string, id: number) => used.find((r) => r.month === m && r.id === id)?.[of];
  if (!used.length) return <Empty>Rien pour l'instant.</Empty>;
  return (
    <div className="ks-table-box">
      <table className="ks-table ks-sheet">
        <thead><tr><th>Mois</th>{places.map(([id, name]) => <th key={id} className="num">{name}</th>)}{places.length > 1 && <th className="num">Total</th>}</tr></thead>
        <tbody>
          {months.map((m) => (
            <tr key={m}><td>{monthName(m)}</td>
              {places.map(([id]) => <td key={id} className="num">{eur(cell(m, id) ?? "0")}</td>)}
              {places.length > 1 && <td className="num"><b>{eur(sum(used.filter((r) => r.month === m), of))}</b></td>}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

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
                {k === "profit" ? <b><Money value={r[k]} /></b> : eur(r[k])}</td>)}</tr>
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
      {rows.length > 0 && <SheetTable rows={rows} caption="Recettes et dépenses" />}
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
