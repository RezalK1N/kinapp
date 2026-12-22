import { useEffect, useRef, useState } from "react";
import { fmtAgo } from "../format";
import {
  eur, find, newKey, norm, parseAmount, pgSub, post, useCaisse, usePoll, type Catalog, type Pg, type Product,
} from "./lib";
import { Empty, Modal, Money, PgSearch, Suggest } from "./ui";

type Batch = { batch: string; kind: string; reason: string; operator: string; count: number; total: string; date: string; cancelled: boolean };
type Mode = "produit" | "montant" | "repas";

export default function Group() {
  const { entity, pgs, reloadPgs, say, can } = useCaisse();
  const [mode, setMode] = useState<Mode>("produit");
  const [people, setPeople] = useState<Pg[]>([]);
  const [paste, setPaste] = useState("");
  const [lost, setLost] = useState<string[]>([]);
  const [product, setProduct] = useState<Product | null>(null);
  const [q, setQ] = useState("");
  const [text, setText] = useState("");
  const [minus, setMinus] = useState(false);
  const [reason, setReason] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [cancel, setCancel] = useState<Batch | null>(null);
  const catalog = usePoll<Catalog>(`produits?entity=${entity.id}`);
  const batches = usePoll<Batch[]>(`lots?entity=${entity.id}`);
  const key = useRef(newKey());
  useEffect(() => { key.current = newKey(); }, [people, product, text, minus, reason, mode]);

  const amount = parseAmount(text);
  const n = people.length;
  const cents = Math.round(Number(amount ?? 0) * 100);
  // Même répartition que le serveur : les premiers de la liste paient le centime qui reste.
  const share = (i: number) => (mode === "repas" ? -(Math.floor(cents / n) + (i < cents % n ? 1 : 0)) / 100
    : mode === "montant" ? (minus ? -cents : cents) / 100 : -Number(product?.quote ?? product?.price ?? amount ?? 0));
  const ready = n > 0 && (mode === "produit" ? !!product && (!!product.price || !!amount) : !!amount && !!reason.trim());

  /** Liste collée : bucques séparées par des points-virgules ou des retours à la ligne. */
  function readPaste() {
    const missing: string[] = [];
    const found: Pg[] = [];
    for (const raw of new Set(paste.split(/[;\n]/).map((x) => x.trim()).filter(Boolean))) {
      const same = pgs.filter((p) => norm(p.bucque).trim() === norm(raw) || norm(`${p.bucque} ${p.fams}`).trim() === norm(raw));
      // Deux PG de même bucque : on ne devine pas.
      if (same.length === 1) found.push(same[0]);
      else missing.push(same.length ? `${raw} (${same.length} PG portent cette bucque)` : raw);
    }
    setPeople((old) => [...old, ...found.filter((p, i) => !old.some((o) => o.id === p.id) && found.findIndex((f) => f.id === p.id) === i)]);
    setLost(missing);
    setPaste("");
  }

  async function send() {
    const base = { key: key.current, entity: entity.id, accounts: people.map((p) => p.id) };
    const r = mode === "produit" ? await post<{ count: number; total: string }>("groupe/debucquer", { ...base, product: product!.id, price: product!.quote ?? product!.price ?? amount })
      : mode === "montant" ? await post<{ count: number; total: string }>("groupe", { ...base, amount: `${minus ? "-" : ""}${amount}`, reason })
      : await post<{ count: number; total: string }>("repas", { ...base, total: amount, title: reason });
    setConfirm(false);
    setPeople([]);
    setText("");
    setReason("");
    setLost([]);
    say(`Fait : ${r.count} PG, ${eur(r.total)} au total.`);
    batches.reload();
    reloadPgs();
  }

  const modes: [Mode, string][] = [["produit", "Un produit"], ...(can("topup") ? [["montant", "Un montant"], ["repas", "Un repas"]] as [Mode, string][] : [])];
  return (
    <>
      <h1>Groupé et repas</h1>
      <div className={`seg${modes.length === 3 ? " three" : ""}`}>{modes.map(([k, l]) => <button key={k} className={mode === k ? "on" : ""} onClick={() => setMode(k)}>{l}</button>)}</div>
      <p className="muted">{mode === "produit" ? "Débucque le même produit à chacun." : mode === "montant" ? "Crédite ou débite le même montant à chacun, par exemple un reste de soirée." : "Répartit le coût total entre les participants, au centime près."}</p>
      <div className="form">
        {mode === "produit" ? (product ? (
          <p><b>{product.name}</b>, {eur(product.quote ?? product.price)} <button className="link" onClick={() => setProduct(null)}>changer</button></p>
        ) : (
          <Suggest value={q} onChange={setQ} label="Produit" placeholder="Quel produit ?" options={find(catalog.data?.products ?? [], q, (p) => norm(`${p.code} ${p.name}`))}
            keyOf={(p) => p.id} render={(p) => <><span className="ks-grow">{p.name}</span><span className="ks-money">{eur(p.price)}</span></>} onPick={(p) => { setProduct(p); setQ(""); }} />
        )) : null}
        {mode === "montant" && (
          <div className="seg"><button className={minus ? "" : "on"} onClick={() => setMinus(false)}>Créditer</button><button className={minus ? "on" : ""} onClick={() => setMinus(true)}>Débiter</button></div>
        )}
        {(mode !== "produit" || (product && !product.price)) && (
          <label>{mode === "repas" ? "Coût total (€)" : "Montant par PG (€)"}<input inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)} placeholder="0,00" /></label>
        )}
        {mode !== "produit" && <label>{mode === "repas" ? "Nom du repas" : "Motif (obligatoire)"}<input maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} /></label>}
        <div><b className="small">Participants</b><PgSearch placeholder="Ajouter un PG" skip={people.map((p) => p.id)} onPick={(p) => setPeople([...people, p])} /></div>
        <details>
          <summary>Coller une liste de bucques</summary>
          <label><span className="muted small">Séparées par des points-virgules ou des retours à la ligne.</span>
            <textarea rows={4} value={paste} onChange={(e) => setPaste(e.target.value)} placeholder={"Clio;Zorro\nMars"} /></label>
          <button type="button" className="btn ghost sm" disabled={!paste.trim()} onClick={readPaste}>Ajouter la liste</button>
        </details>
        {lost.length > 0 && <p className="ks-alert">Introuvables, à ajouter à la main : {lost.join(", ")}</p>}
      </div>
      {n > 0 && (
        <>
          <ul className="ks-people">
            {people.map((p, i) => (
              <li key={p.id}><span className="ks-grow"><b>{p.name}</b> <span className="muted small">{pgSub(p)}</span></span>
                {share(i) !== 0 && <><Money value={share(i).toFixed(2)} plus /><span className="muted small">reste {eur((Number(p.balance) + share(i)).toFixed(2))}</span></>}
                <button type="button" className="ks-x" aria-label={`Retirer ${p.name}`} onClick={() => setPeople(people.filter((x) => x !== p))}>×</button></li>
            ))}
          </ul>
          <button className="btn" disabled={!ready || !entity.can_write} onClick={() => setConfirm(true)}>Vérifier et valider ({n} PG)</button>
        </>
      )}
      <h2>Dernières opérations groupées</h2>
      {batches.data?.length === 0 && <Empty>Aucune pour l'instant.</Empty>}
      <ul className="ks-tickets">
        {batches.data?.map((b) => (
          <li key={b.batch} className={b.cancelled ? "off" : ""}>
            <div className="ks-grow"><b>{b.kind === "meal" ? `Repas : ${b.reason}` : b.reason || "Débucquage groupé"}</b>
              <span className="muted small">{b.count} PG, {fmtAgo(b.date)}, {b.operator}{b.cancelled && ", annulé"}</span></div>
            <div className="ks-ticket-end"><Money value={b.total} plus />{!b.cancelled && can("topup") && <button className="link small" onClick={() => setCancel(b)}>Annuler</button>}</div>
          </li>
        ))}
      </ul>
      {confirm && (
        <Modal title="Valider pour tout le groupe ?" action="Valider" onClose={() => setConfirm(false)} onSubmit={send}>
          <p>{n} PG, {eur(people.reduce((s, _, i) => s + Math.round(share(i) * 100), 0) / 100)} au total
            {mode === "produit" ? ` (${product!.name})` : ` (${reason})`}.</p>
          <p className="muted small">Si un seul PG ne peut pas être débité, rien n'est débité à personne.</p>
        </Modal>
      )}
      {cancel && (
        <Modal title="Annuler pour tout le groupe ?" danger action="Annuler l'opération" onClose={() => setCancel(null)} onSubmit={async () => {
          await post(`lots/${cancel.batch}/annuler`);
          setCancel(null);
          batches.reload();
          reloadPgs();
          say("Opération groupée annulée.");
        }}><p>{cancel.reason || "Débucquage groupé"} : {cancel.count} PG, {eur(cancel.total)}.</p></Modal>
      )}
    </>
  );
}

