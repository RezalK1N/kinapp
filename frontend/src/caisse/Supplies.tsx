import { useState } from "react";
import { fmtDay } from "../format";
import { errorText, eur, find, norm, parseAmount, post, useCaisse, usePoll, type Catalog, type Product } from "./lib";
import { Empty, Suggest } from "./ui";

type Supply = { id: number; date: string; supplier: string; total: string | null; operator: string; lines: { label: string; quantity: number }[] };

export default function Supplies() {
  const { entity, say, can } = useCaisse();
  const catalog = usePoll<Catalog>(`produits?entity=${entity.id}`);
  const past = usePoll<Supply[]>(`appros?entity=${entity.id}`);
  const [supplier, setSupplier] = useState("");
  const [q, setQ] = useState("");
  const [lines, setLines] = useState<{ product: Product; quantity: string; total: string }[]>([]);
  const [expense, setExpense] = useState("");
  const [vat, setVat] = useState("0");
  const [reprice, setReprice] = useState(false);
  const [margin, setMargin] = useState("5");
  const [busy, setBusy] = useState(false);
  const factor = 1 + (Number(vat.replace(",", ".")) || 0) / 100;
  const sum = lines.reduce((s, l) => s + Number(parseAmount(l.total) ?? 0) * factor, 0) + Number(parseAmount(expense) ?? 0);
  const change = (i: number, k: "quantity" | "total", v: string) => setLines(lines.map((l, n) => (n === i ? { ...l, [k]: v } : l)));

  async function save() {
    setBusy(true);
    try {
      await post("appros", {
        entity: entity.id, supplier, vat, margin: reprice ? margin : null, expense: expense.trim() || null,
        lines: lines.map((l) => ({ product: l.product.id, quantity: l.quantity, total: l.total || "0" })),
      });
      say("Appro enregistré, stocks à jour.");
      setLines([]);
      setExpense("");
      setSupplier("");
      past.reload();
      catalog.reload();
    } catch (e) {
      say(errorText(e), true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>Appros</h1>
      {can("products") && <form className="form" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <div className="ks-two">
          <label>Fournisseur ou motif<input maxLength={80} value={supplier} onChange={(e) => setSupplier(e.target.value)} placeholder="Metro" /></label>
          <label>TVA à ajouter (%)<input inputMode="decimal" value={vat} onChange={(e) => setVat(e.target.value)} /></label>
        </div>
        <Suggest value={q} onChange={setQ} label="Ajouter un produit" placeholder="Ajouter un produit : code ou nom"
          options={find((catalog.data?.products ?? []).filter((p) => !lines.some((l) => l.product.id === p.id)), q, (p) => norm(`${p.code} ${p.name}`))}
          keyOf={(p) => p.id} render={(p) => <><span className="ks-grow">{p.name}</span><span className="muted small">{p.stock ?? "non suivi"}</span></>}
          onPick={(p) => { setLines([...lines, { product: p, quantity: "", total: "" }]); setQ(""); }} />
        {lines.length > 0 && (
          <div className="ks-table-box">
            <table className="ks-table">
              <thead><tr><th>Produit</th><th>Quantité</th><th>Coût total (€)</th><th /></tr></thead>
              <tbody>
                {lines.map((l, i) => (
                  <tr key={l.product.id}>
                    <td>{l.product.name}</td>
                    <td><input aria-label={`Quantité de ${l.product.name}`} autoFocus required inputMode="numeric" value={l.quantity} onChange={(e) => change(i, "quantity", e.target.value)} /></td>
                    <td><input aria-label={`Coût de ${l.product.name}`} inputMode="decimal" value={l.total} onChange={(e) => change(i, "total", e.target.value)} /></td>
                    <td><button type="button" className="ks-x" aria-label={`Retirer ${l.product.name}`} onClick={() => setLines(lines.filter((_, n) => n !== i))}>×</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <label>Dépense sans produit (€, facultatif)<input inputMode="decimal" value={expense} onChange={(e) => setExpense(e.target.value)} /></label>
        {can("treasury") && <label className="check"><input type="checkbox" checked={reprice} onChange={(e) => setReprice(e.target.checked)} />Recalculer aussi les prix de vente</label>}
        {reprice && (
          <label>Marge (%)<input inputMode="decimal" value={margin} onChange={(e) => setMargin(e.target.value)} />
            <span className="muted small">Moyenne entre le stock restant à l'ancien prix et l'arrivage au nouveau, comme sur l'ancien site.</span></label>
        )}
        <button className="btn" disabled={busy || !entity.can_write || (!lines.length && !parseAmount(expense))}>{busy ? "…" : `Enregistrer l'appro (${eur(sum)})`}</button>
      </form>}
      <h2>Derniers appros</h2>
      {past.data?.length === 0 && <Empty>Aucun appro pour l'instant.</Empty>}
      <ul className="ks-tickets">
        {past.data?.map((s) => (
          <li key={s.id}><div className="ks-grow"><b>{s.supplier || "Appro"}</b>
            <span className="ks-what">{s.lines.map((l) => `${l.label} ×${l.quantity}`).join(", ") || "Dépense sans produit"}</span>
            <span className="muted small">{fmtDay(s.date)}, {s.operator}</span></div>{s.total !== null && <span className="ks-money">{eur(s.total)}</span>}</li>
        ))}
      </ul>
    </>
  );
}
