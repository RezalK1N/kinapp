import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, Navigate, NavLink, Route, Routes, useNavigate } from "react-router-dom";
import Icon from "../components/Icon";
import { fmtAgo } from "../format";
import "./caisse.css";
import Admin from "./Admin";
import Group from "./Group";
import Kitchen from "./Kitchen";
import { CaisseContext, eur, errorText, find, norm, pgText, post, useKeys, usePoll, type Catalog, type Entity, type Perm, type Pg, type Product, type Session } from "./lib";
import Market, { Projector } from "./Market";
import Meals, { MealPage } from "./Meals";
import PgList, { PgPage } from "./Pgs";
import Products from "./Products";
import Stats from "./Stats";
import Story from "./Story";
import Supplies from "./Supplies";
import Till from "./Till";
import Treasury from "./Treasury";
import { Modal, PgLine, Suggest } from "./ui";

const TABS: { to: string; label: string; icon: string; perms?: Perm[]; key?: string }[] = [
  { to: "", label: "Caisse", icon: "kfet", key: "1" },
  { to: "repas", label: "Repas", icon: "agenda", perms: ["debit", "treasury"], key: "r" },
  { to: "pg", label: "PG", icon: "user", key: "2" },
  { to: "produits", label: "Produits", icon: "cvis", key: "3" },
  { to: "appros", label: "Appros", icon: "download", perms: ["products", "treasury"], key: "4" },
  { to: "admin", label: "Administration", icon: "pin", perms: ["admin"], key: "5" },
  { to: "stats", label: "Stats", icon: "sheet", perms: ["stats"], key: "6" },
  { to: "tresorerie", label: "Trésorerie", icon: "sheet", perms: ["treasury"], key: "t" },
  { to: "biffute", label: "À servir", icon: "bell", perms: ["debit"], key: "7" },
  { to: "groupe", label: "Groupé", icon: "folder", perms: ["debit"], key: "8" },
  { to: "bourse", label: "Bourse", icon: "plex", key: "9" },
  { to: "histoire", label: "Histoire", icon: "book", key: "0" },
];

const STORE = "kinapp-caisse-lieu";

export default function Caisse() {
  const session = usePoll<Session>("session");
  const pgs = usePoll<Pg[]>("pg", 60_000);
  const [fresh, setFresh] = useState<Record<number, Pg>>({});
  const [chosen, setChosen] = useState(() => Number(localStorage.getItem(STORE)) || 0);
  const [toast, setToast] = useState<{ text: string; bad: boolean; n: number } | null>(null);
  const timer = useRef(0);

  const say = useCallback((text: string, bad = false) => {
    clearTimeout(timer.current);
    setToast((t) => ({ text, bad, n: (t?.n ?? 0) + 1 }));
    timer.current = window.setTimeout(() => setToast(null), bad ? 7000 : 4000);
  }, []);
  // La liste rechargée remplace les fiches mises à jour une par une.
  useEffect(() => setFresh({}), [pgs.data]);
  const all = useMemo(() => {
    const list = pgs.data ?? [];
    const known = new Set(list.map((p) => p.id));
    return [...list.map((p) => fresh[p.id] ?? p), ...Object.values(fresh).filter((p) => !known.has(p.id))].filter((p) => !p.archived);
  }, [pgs.data, fresh]);
  const updatePg = useCallback((pg: Pg) => setFresh((f) => ({ ...f, [pg.id]: pg })), []);

  if (!session.data) {
    return (
      <div className="ks-wait">
        {session.error ? <><p className="error">{session.error}</p><Link to="/services">Retour à Kinapp</Link></> : "Chargement…"}
      </div>
    );
  }
  const s = session.data;
  // Sur un PC de caisse déclaré, on ouvre le lieu de ce PC ; sinon le dernier choisi.
  const entity = s.entities.find((e) => e.id === chosen) ?? s.entities.find((e) => e.here) ?? s.entities[0];
  if (!entity) return <FirstCopy session={s} done={() => { session.reload(); pgs.reload(); }} />;

  return (
    <CaisseContext.Provider value={{
      session: s, entity, pgs: all, reloadSession: session.reload, reloadPgs: pgs.reload, updatePg, say,
      can: (p) => entity.perms.includes(p),
    }}>
      <Routes>
        <Route path="bourse/ecran" element={<Projector />} />
        <Route path="*" element={<Frame session={s} entity={entity} choose={(id) => { localStorage.setItem(STORE, String(id)); setChosen(id); }} />} />
      </Routes>
      <div className="ks-toast-box" role="status">{toast && <div key={toast.n} className={`ks-toast${toast.bad ? " bad" : ""}`}>{toast.text}</div>}</div>
    </CaisseContext.Provider>
  );
}

function FirstCopy({ session, done }: { session: Session; done: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <div className="ks-wait">
      <h1>Nouveau site Kfet</h1>
      {session.is_admin ? (
        <>
          <p>La base est vide. Copie les PG, les soldes et les produits de l'ancienne Kfet pour commencer. L'ancienne Kfet n'est que lue.</p>
          <button className="btn" disabled={busy} onClick={() => {
            setBusy(true);
            setError("");
            post("copie").then(done).catch((e) => setError(errorText(e))).finally(() => setBusy(false));
          }}>{busy ? "Copie en cours…" : "Copier l'ancienne Kfet"}</button>
        </>
      ) : <p>Aucun point de vente ne t'est ouvert.</p>}
      {error && <p className="error">{error}</p>}
      <Link to="/services">Retour à Kinapp</Link>
    </div>
  );
}

function Frame({ session, entity, choose }: { session: Session; entity: Entity; choose: (id: number) => void }) {
  const navigate = useNavigate();
  const [palette, setPalette] = useState(false);
  const tabs = TABS.filter((t) => !t.perms || t.perms.some((p) => (p === "admin" ? session.is_admin : entity.perms.includes(p))));
  const select = useRef<HTMLSelectElement>(null);
  useKeys({
    ...Object.fromEntries(tabs.map((t) => [`alt+${t.key}`, () => navigate(`/caisse/${t.to}`)])),
    "ctrl+k": () => setPalette(true),
    "alt+p": () => setPalette(true),
    "alt+a": () => select.current?.focus(),
    "alt+shift+n": () => navigate("/caisse/pg?ajouter=1"),
    "alt+shift+p": () => navigate("/caisse/produits?ajouter=1"),
    "alt+shift+c": () => navigate("/caisse/produits?categorie=1"),
  });
  return (
    <div className="ks">
      <nav className="ks-nav" aria-label="Site Kfet">
        <Link to="/services" className="ks-back">‹ Kinapp</Link>
        {tabs.map((t) => (
          <NavLink key={t.to} to={`/caisse/${t.to}`.replace(/\/$/, "")} end={!t.to} className="ks-tab" title={`Alt+${t.key?.toUpperCase()}`}>
            <Icon name={t.icon} size={19} /><span>{t.label}</span><kbd>{t.key?.toUpperCase()}</kbd>
          </NavLink>
        ))}
        {entity.can_write && entity.perms.includes("debit") && (
          // Page à part, sans React (public/comptoir) : pour les postes fixes, au clavier.
          <a className="ks-tab" href="/comptoir/"><Icon name="kfet" size={19} /><span>Caisse légère</span></a>
        )}
        {session.database_url && (
          <a className="ks-tab" href={session.database_url} target="_blank" rel="noopener"><Icon name="grid" size={19} /><span>Base de données</span></a>
        )}
      </nav>
      <div className="ks-body">
        <header className="ks-head">
          <button type="button" className="ks-search" onClick={() => setPalette(true)}>
            <Icon name="search" size={17} /><span>PG, produit ou action</span><kbd>Ctrl K</kbd>
          </button>
          <select ref={select} aria-label="Point de vente (Alt+A)" value={entity.id} onChange={(e) => choose(Number(e.target.value))}>
            {session.entities.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
          </select>
          <span className="ks-who small muted">{session.operator}</span>
        </header>
        {session.test_mode && (
          <p className="ks-test">Site en test. Les soldes sont une copie{session.imported_at && ` faite ${fmtAgo(session.imported_at)}`} : rien ici ne touche à l'ancienne Kfet ni à l'argent réel.</p>
        )}
        {!entity.perms.some((p) => p !== "stats" && p !== "treasury")
          ? <p className="ks-test">{entity.perms.includes("treasury") ? "Accès trésorier : tu consultes tout, et tu gères les repas et la trésorerie." : "Tu as un accès en lecture seule : tu peux tout consulter, rien modifier."}</p>
          : !entity.can_write && <p className="ks-test">Ce poste n'est pas une caisse déclarée pour {entity.name} : tu peux consulter, pas débucquer.</p>}
        <main className="ks-main" key={entity.id}>
          <Routes>
            <Route index element={<Till />} />
            <Route path="pg" element={<PgList />} />
            <Route path="pg/:id" element={<PgPage />} />
            <Route path="produits" element={<Products />} />
            <Route path="appros" element={<Supplies />} />
            <Route path="repas" element={<Meals />} />
            <Route path="repas/:id" element={<MealPage />} />
            <Route path="tresorerie" element={<Treasury />} />
            <Route path="biffute" element={<Kitchen />} />
            <Route path="groupe" element={<Group />} />
            <Route path="bourse" element={<Market />} />
            <Route path="stats" element={<Stats />} />
            <Route path="admin" element={<Admin />} />
            <Route path="histoire" element={<Story />} />
            <Route path="*" element={<Navigate to="/caisse" replace />} />
          </Routes>
        </main>
      </div>
      {palette && <Palette tabs={tabs} entityId={entity.id} close={() => setPalette(false)} />}
    </div>
  );
}

type Hit = { id: string; pg?: Pg; product?: Product; label?: string; to: string };

function Palette({ tabs, entityId, close }: { tabs: typeof TABS; entityId: number; close: () => void }) {
  return (
    <CaisseContext.Consumer>
      {(shared) => <PaletteBody pgs={shared!.pgs} canAdd={shared!.can("accounts")} tabs={tabs} entityId={entityId} close={close} />}
    </CaisseContext.Consumer>
  );
}

function PaletteBody({ pgs, canAdd, tabs, entityId, close }: { pgs: Pg[]; canAdd: boolean; tabs: typeof TABS; entityId: number; close: () => void }) {
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const products = usePoll<Catalog>(`produits?entity=${entityId}`).data?.products ?? [];
  const actions: Hit[] = [
    ...tabs.map((t) => ({ id: `t${t.to}`, label: t.label, to: `/caisse/${t.to}` })),
    ...(canAdd ? [{ id: "add", label: "Ajouter un PG", to: "/caisse/pg?ajouter=1" }] : []),
    { id: "neg", label: "PG en négat's", to: "/caisse/pg?filtre=negats" },
  ];
  const hits: Hit[] = [
    ...find(pgs, q, pgText, 6).map((p) => ({ id: `p${p.id}`, pg: p, to: `/caisse?pg=${p.id}` })),
    ...find(products, q, (p) => norm(`${p.code} ${p.name}`), 4).map((p) => ({ id: `d${p.id}`, product: p, to: `/caisse/produits?q=${encodeURIComponent(p.name)}` })),
    ...find(actions, q, (a) => norm(a.label ?? ""), 4),
  ];
  return (
    <Modal title="Rechercher" onClose={close}>
      <Suggest value={q} onChange={setQ} options={hits} keyOf={(h) => h.id} label="PG, produit ou action" placeholder="PG, produit ou action" autoFocus
        onPick={(h) => { close(); navigate(h.to); }}
        render={(h) => h.pg ? <PgLine pg={h.pg} /> : h.product
          ? <><span className="ks-grow">{h.product.name} <span className="muted small">{h.product.category_name}</span></span><span className="ks-money">{eur(h.product.price)}</span></>
          : <span className="ks-grow">{h.label}</span>} />
    </Modal>
  );
}
