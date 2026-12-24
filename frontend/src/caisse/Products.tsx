import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { errorText, eur, LEVELS, norm, post, useCaisse, usePoll, type Catalog, type Category, type Product } from "./lib";
import { Empty, Modal } from "./ui";

export default function Products() {
  const { entity, can, say } = useCaisse();
  const [params, setParams] = useSearchParams();
  const [all, setAll] = useState(false);
  const catalog = usePoll<Catalog>(`produits?entity=${entity.id}${all ? "&all=1" : ""}`);
  const [q, setQ] = useState(params.get("q") ?? "");
  const [category, setCategory] = useState(0);
  const [low, setLow] = useState(false);
  const [edit, setEdit] = useState<Product | null>(null);
  const [cat, setCat] = useState<Category | null>(null);
  const edits = can("products");
  const costs = can("treasury"); // revient et marge : trésoriers et admins seulement
  const products = catalog.data?.products ?? [];
  const categories = catalog.data?.categories ?? [];
  const isLow = (p: Product) => p.stock !== null && p.stock <= p.low_stock;
  const rows = products.filter((p) => norm(`${p.code} ${p.name}`).includes(norm(q)) && (!category || p.category === category) && (!low || isLow(p)));
  const close = () => { setEdit(null); setCat(null); setParams({}); };
  const saved = (what: string) => { close(); catalog.reload(); say(what); };
  return (
    <>
      <div className="ks-title">
        <h1>Produits</h1>
        {edits && <><button className="btn sm" onClick={() => setParams({ ajouter: "1" })}>Ajouter un produit</button>
          <button className="btn ghost sm" onClick={() => setParams({ categorie: "1" })}>Ajouter une catégorie</button></>}
      </div>
      <input className="ks-input" type="search" aria-label="Chercher un produit" placeholder="Code ou nom du produit" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="ks-cats" role="group" aria-label="Catégories">
        <button type="button" aria-pressed={!category} onClick={() => setCategory(0)}>Tout</button>
        {categories.map((c) => (
          <button type="button" key={c.id} aria-pressed={category === c.id} onClick={() => setCategory(c.id)}>{c.color && <i style={{ background: c.color }} />}{c.name}</button>
        ))}
      </div>
      <div className="row">
        <label className="check"><input type="checkbox" checked={low} onChange={(e) => setLow(e.target.checked)} />Stock critique ({products.filter(isLow).length})</label>
        {edits && <label className="check"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />Avec les produits retirés</label>}
        {edits && !!category && <button className="link" onClick={() => setCat(categories.find((c) => c.id === category)!)}>Modifier cette catégorie</button>}
      </div>
      {catalog.error && <p className="error">{catalog.error}</p>}
      {catalog.data && !rows.length && <Empty>Aucun produit ne correspond.</Empty>}
      {rows.length > 0 && (
        <div className="ks-table-box">
          <table className="ks-table">
            <thead><tr><th>Code</th><th>Produit</th><th className="wide-only">Catégorie</th><th className="num">Prix</th>{costs && <><th className="num wide-only">Revient</th><th className="num wide-only">Marge</th></>}<th className="num">Stock</th></tr></thead>
            <tbody>
              {rows.map((p) => {
                const price = Number(p.price);
                return (
                  <tr key={p.id} className={p.active ? "" : "off"}>
                    <td><span className="ks-code">{p.code}</span></td>
                    <td>{edits ? <button type="button" className="ks-name" onClick={() => setEdit(p)}>{p.name}</button> : p.name}
                      {p.level > 0 && <span className="ks-tag">degré {p.level}</span>}{!p.active && <span className="ks-tag">retiré</span>}</td>
                    <td className="wide-only">{p.category_name}</td>
                    <td className="num">{eur(p.price)}</td>
                    {costs && <><td className="num wide-only">{p.cost ? eur(p.cost) : ""}</td>
                      <td className="num wide-only">{p.cost && price ? `${Math.round(((price - Number(p.cost)) / price) * 100)} %` : ""}</td></>}
                    <td className={`num${isLow(p) ? " ks-bad" : ""}`}>{p.stock ?? "non suivi"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {edits && (edit || params.get("ajouter")) && categories.length > 0 && (
        <ProductForm product={edit} categories={categories} category={category} close={close} done={() => saved("Produit enregistré.")} />
      )}
      {edits && (cat || params.get("categorie")) && <CategoryForm category={cat} close={close} done={() => { setCategory(0); saved("Catégorie enregistrée."); }} />}
    </>
  );
}

function ProductForm({ product, categories, category, close, done }: {
  product: Product | null; categories: Category[]; category: number; close: () => void; done: () => void;
}) {
  const { entity, can } = useCaisse();
  const [v, setV] = useState({
    name: product?.name ?? "", code: product?.code ?? "", category: String(product?.category ?? (category || categories[0].id)),
    price: product?.price?.replace(".", ",") ?? "", cost: product?.cost?.replace(".", ",") ?? "", stock: product?.stock?.toString() ?? "",
    low_stock: String(product?.low_stock ?? 5), level: String(product?.level ?? 0), active: product?.active ?? true,
  });
  const set = (k: keyof typeof v) => (e: { target: { value: string } }) => setV({ ...v, [k]: e.target.value });
  return (
    <Modal title={product ? "Modifier le produit" : "Ajouter un produit"} action="Enregistrer" onClose={close} onSubmit={async () => {
      // Seuls les champs changés partent : le stock a pu bouger pendant qu'on modifiait le nom.
      const before = product && {
        name: product.name, code: product.code, category: String(product.category), price: product.price?.replace(".", ",") ?? "",
        cost: product.cost?.replace(".", ",") ?? "", stock: product.stock?.toString() ?? "", low_stock: String(product.low_stock),
        level: String(product.level), active: product.active,
      };
      const json = Object.fromEntries(Object.entries(v).filter(([k, x]) => (k !== "cost" || can("treasury")) && (!before || before[k as keyof typeof before] !== x)));
      if (product) await api(`caisse/produits/${product.id}`, { method: "PATCH", json });
      else await post("produits", json);
      done();
    }}>
      <label>Nom<input autoFocus required maxLength={120} value={v.name} onChange={set("name")} /></label>
      <div className="ks-two">
        <label>Code raccourci<input maxLength={12} placeholder="B16" value={v.code} onChange={set("code")} /></label>
        <label>Catégorie<select value={v.category} onChange={set("category")}>{categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        <label>Prix de vente (vide = prix libre)<input inputMode="decimal" value={v.price} onChange={set("price")} /></label>
        {can("treasury") && <label>Prix de revient<input inputMode="decimal" value={v.cost} onChange={set("cost")} /></label>}
        <label>Stock (vide = non suivi)<input inputMode="numeric" value={v.stock} onChange={set("stock")} /></label>
        <label>Stock critique<input inputMode="numeric" value={v.low_stock} onChange={set("low_stock")} /></label>
      </div>
      <label>Degré pour le vendre
        <select value={v.level} disabled={Number(product?.level ?? 0) > entity.level} onChange={set("level")}>
          {LEVELS.map((n) => <option key={n} value={n} disabled={n > entity.level}>{n === 0 ? "0, tous les débucqueurs" : `${n} et plus`}</option>)}
        </select></label>
      <label className="check"><input type="checkbox" checked={v.active} onChange={(e) => setV({ ...v, active: e.target.checked })} />À la carte</label>
    </Modal>
  );
}

function CategoryForm({ category, close, done }: { category: Category | null; close: () => void; done: () => void }) {
  const { entity, say } = useCaisse();
  const [name, setName] = useState(category?.name ?? "");
  const [color, setColor] = useState(category?.color || "#1565d8");
  const [kitchen, setKitchen] = useState(category?.kitchen ?? false);
  return (
    <Modal title={category ? "Modifier la catégorie" : "Ajouter une catégorie"} action="Enregistrer" onClose={close} onSubmit={async () => {
      const json = { entity: entity.id, name, color, kitchen };
      if (category) await api(`caisse/categories/${category.id}`, { method: "PATCH", json });
      else await post("categories", json);
      done();
    }}>
      <label>Nom<input autoFocus required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label>Couleur dans l'historique<input type="color" value={color} onChange={(e) => setColor(e.target.value)} /></label>
      <label className="check"><input type="checkbox" checked={kitchen} onChange={(e) => setKitchen(e.target.checked)} />Se prépare en biffute (part dans la file des commandes)</label>
      {category && (
        <button type="button" className="link danger" onClick={() => api(`caisse/categories/${category.id}`, { method: "DELETE" }).then(done).catch((e) => say(errorText(e), true))}>
          Supprimer cette catégorie (elle doit être vide)
        </button>
      )}
    </Modal>
  );
}

