import { useMemo, useState } from "react";
import type { CvisCatalog, CvisProduct } from "../api";
import { useApi } from "../hooks";

// Sans accents ni majuscules, pour que « hygiene » trouve « Hygiène ».
const norm = (s: string) => s.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
const month = (iso: string) => new Date(iso).toLocaleDateString("fr-FR", { month: "short", year: "numeric" });
const euros = (v: string) => `${v.replace(".", ",")} €`;

type Show = "carte" | "dispo" | "rupture" | "tout";

function stockState(p: CvisProduct): "ok" | "low" | "out" | null {
  if (p.stock === null) return null;
  if (p.stock <= 0) return "out";
  return p.stock <= 3 ? "low" : "ok";
}

export default function Cvis() {
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const [show, setShow] = useState<Show>("carte");
  const { data, error, loading } = useApi<CvisCatalog>(show === "tout" ? "cvis/products?all=1" : "cvis/products");

  const products = data?.products ?? [];
  const cats = useMemo(
    () => [...new Set(products.filter((p) => p.active).map((p) => p.category))].sort((a, b) => a.localeCompare(b, "fr")),
    [products],
  );

  const words = norm(q).split(/\s+/).filter(Boolean);
  const list = products.filter((p) => {
    if (show !== "tout" && !p.active) return false;
    if (show === "dispo" && stockState(p) === "out") return false;
    if (show === "rupture" && stockState(p) !== "out") return false;
    if (cat && p.category !== cat) return false;
    const text = norm(`${p.name} ${p.category}`);
    return words.every((w) => text.includes(w));
  });

  // Regroupé par catégorie, dans l'ordre alphabétique.
  const groups = new Map<string, CvisProduct[]>();
  for (const p of list) groups.set(p.category, [...(groups.get(p.category) ?? []), p]);
  const outCount = products.filter((p) => p.active && stockState(p) === "out").length;

  return (
    <div className="page narrow">
      <h1>C'vis</h1>
      <p className="muted small">La carte des produits du C'vis, lue en direct dans la Kfet.</p>
      <input className="search" type="search" placeholder="Chips, savon, biaude…" value={q}
        onChange={(e) => setQ(e.target.value)} aria-label="Rechercher un produit" />
      <div className="filters">
        <label>
          Catégorie
          <select value={cat} onChange={(e) => setCat(e.target.value)}>
            <option value="">Toutes</option>
            {cats.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
        <label>
          Afficher
          <select value={show} onChange={(e) => setShow(e.target.value as Show)}>
            <option value="carte">À la carte</option>
            {data?.has_stock && <option value="dispo">En stock</option>}
            {data?.has_stock && <option value="rupture">En rupture{outCount ? ` (${outCount})` : ""}</option>}
            <option value="tout">Tout, même les anciens</option>
          </select>
        </label>
      </div>
      {error && <p className="error">{error}</p>}
      {data && !data.has_stock && (
        <p className="cv-note small">
          Le stock n'est pas encore lisible par Kinapp{data.has_price ? "" : ", les prix non plus"}. Il s'affichera
          ici dès que la Kfet aura ouvert les droits.
          {data.active_rule === "sales" && ` En attendant, « à la carte » = vendu dans les ${data.active_days} derniers jours.`}
        </p>
      )}
      {!loading && !error && <p className="muted small">{list.length} produit{list.length > 1 ? "s" : ""}</p>}
      {[...groups].map(([name, items]) => (
        <section key={name} className="cv-group">
          <h2 className="cv-cat">{name}</h2>
          <ul className="dir">
            {items.map((p) => {
              const st = stockState(p);
              return (
                <li key={p.id} className={`dir-row${st === "out" ? " cv-out" : ""}${p.active ? "" : " cv-old"}`}>
                  <div>
                    <div className="dir-name">{p.name}</div>
                    <div className="muted small">
                      {[
                        p.sold_30d > 0 && `${p.sold_30d} vendu${p.sold_30d > 1 ? "s" : ""} en 30 j`,
                        p.last_sale && p.sold_30d === 0 && `dernière vente ${month(p.last_sale)}`,
                        !p.active && "plus à la carte",
                      ].filter(Boolean).join(" · ")}
                    </div>
                  </div>
                  <div className="dir-side">
                    {p.price !== null && <span className="cv-price">{euros(p.price)}</span>}
                    {st === "out" && <span className="cv-stock out">Rupture</span>}
                    {st === "low" && <span className="cv-stock low">Plus que {p.stock}</span>}
                    {st === "ok" && <span className="cv-stock">{p.stock} en stock</span>}
                  </div>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}
