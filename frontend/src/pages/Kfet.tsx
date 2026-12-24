import { useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, type KfetClaim, type KfetFiche, type KfetItem, type KfetMe, type KfetPersonalStats, type KfetPg, type KfetPgPage, type KfetStats } from "../api";
import { useMe } from "../auth";
import Avatar from "../components/Avatar";
import Columns from "../components/Columns";
import Pie from "../components/Pie";
import { RechargeBubble } from "../components/Recharge";
import SearchBox from "../components/SearchBox";
import { useApi } from "../hooks";
import { matches } from "../text";

const euros = (v: string) =>
  Number(v).toLocaleString("fr-FR", { style: "currency", currency: "EUR" });
const when = (ts: number) =>
  new Date(ts * 1000).toLocaleString("fr-FR", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Paris" });

const name = (p: { bucque: string; name?: string }, fallback = "") => p.bucque || p.name || fallback;

/** Titre et boutons « Mon compte » / « Stats K'fet ». */
function Head({ on }: { on?: "me" | "stats" }) {
  return (
    <div className="kf-head">
      <h1>K'fet</h1>
      <nav className="kf-tabs" aria-label="K'fet">
        <Link to="/kfet" aria-current={on === "me" ? "page" : undefined}>Mon compte</Link>
        <Link to="/kfet/stats" aria-current={on === "stats" ? "page" : undefined}>Stats K'fet</Link>
      </nav>
    </div>
  );
}

/** Mon compte : recherche de PG, solde, stats ; l'historique a sa page. */
export default function Kfet() {
  const user = useMe();
  const me = useApi<KfetMe>("kfet/me");
  const linked = me.data?.linked ? me.data : null;
  return (
    <div className="page narrow">
      <Head on="me" />
      {(!me.data || !linked || linked.can_see_others) && <TopSearch myId={linked?.id} />}
      {me.data?.can_validate && <Claims />}
      {me.loading && <p className="muted">Chargement…</p>}
      {me.error && <p className="error">{me.error}</p>}
      {me.data && !me.data.linked && <ClaimFiche pending={me.data.pending} onDone={me.reload} />}
      {linked && (
        <>
          <Who avatar={<Avatar who={user} />} title={name(linked, user.display_name)} fams={linked.fams} proms={linked.proms} />
          <Balance value={linked.balance} history="/kfet/historique" />
          <PersonalStats s={linked.stats} />
        </>
      )}
    </div>
  );
}

/** Page de consos d'un autre PG, ouverte depuis la recherche. */
export function KfetPgView() {
  const { id } = useParams();
  const { data, error, loading } = useApi<KfetPgPage>(`kfet/pg/${id}`);
  return (
    <div className="page narrow">
      <Head />
      <TopSearch />
      {loading && <p className="muted">Chargement…</p>}
      {error && <p className="error">{error}</p>}
      {data && (
        <>
          <Who avatar={<Avatar who={{ first_name: name(data), last_name: "", avatar: null }} />} title={name(data)}
            sub={data.bucque && data.name} fams={data.fams} proms={data.proms} />
          <Balance value={data.balance} history={`/kfet/pg/${data.id}/historique`} target={data} />
          <PersonalStats s={data.stats} />
        </>
      )}
    </div>
  );
}

/** L'historique, le mien ou celui d'un autre PG. */
export function KfetHistory() {
  const { id } = useParams();
  const pg = useApi<KfetPgPage>(id ? `kfet/pg/${id}` : null);
  return (
    <div className="page narrow">
      <Link to={id ? `/kfet/pg/${id}` : "/kfet"} className="more lien">← Retour</Link>
      <h1>Historique{pg.data ? ` de ${name(pg.data)}` : ""}</h1>
      <History base={id ? `kfet/pg/${id}` : "kfet/me"} />
    </div>
  );
}

export function KfetGeneralStats() {
  const me = useApi<KfetMe>("kfet/me?light=1").data;
  return (
    <div className="page narrow">
      <Head on="stats" />
      {me && (!me.linked || me.can_see_others) && <TopSearch myId={me.linked ? me.id : undefined} />}
      <GeneralStats />
    </div>
  );
}

function TopSearch({ myId }: { myId?: number }) {
  const navigate = useNavigate();
  return (
    <SearchPg
      onPick={(p) => navigate(p.id === myId ? "/kfet" : `/kfet/pg/${p.id}`)}
      placeholder="Chercher un PG (bucque, nom, fam's)"
    />
  );
}

function Who({ avatar, title, sub, fams, proms }: { avatar: ReactNode; title: string; sub?: string; fams: string; proms: string }) {
  return (
    <div className="qui">
      {avatar}
      <div>
        <b>{title}</b>
        <div className="small muted">{[sub, fams && `Fam's ${fams}`, proms && `KIN ${proms}`].filter(Boolean).join(" · ")}</div>
      </div>
    </div>
  );
}

/** Solde, bouton Recharger (ce compte est déjà choisi) et accès à l'historique. */
function Balance({ value, history, target }: { value: string | null; history: string; target?: KfetPgPage }) {
  const negative = value !== null && Number(value) < 0;
  const [charging, setCharging] = useState(false);
  return (
    <section className="card solde">
      <div>
        <span className="small">{value === null ? "Solde masqué" : "Solde"}</span>
        {value !== null && <span className={`montant-val ${negative ? "neg" : "pos"}`}>{euros(value)}</span>}
        {negative && <span className="small neg">En negat's.</span>}
      </div>
      <div>
        <button type="button" className="rech" onClick={() => setCharging(true)}>+ Recharger</button>
        <Link to={history} className="lien">Voir l'historique ›</Link>
      </div>
      {charging && <RechargeBubble target={target} onClose={() => setCharging(false)} />}
    </section>
  );
}

function PersonalStats({ s }: { s: KfetPersonalStats }) {
  const month = (m: string, o: "narrow" | "long") => new Date(`${m}-01T00:00`).toLocaleDateString("fr-FR", { month: o, ...(o === "long" && { year: "numeric" }) });
  const last = s.per_month[s.per_month.length - 1];
  const mean = s.per_month.reduce((t, m) => t + Number(m.amount), 0) / Math.max(1, s.per_month.length);
  return (
    <div className="card kf-big">
      <section className="kf-totals">
        <div><span className="small">Total dépensé</span><b>{euros(s.total_year)}</b><span className="small muted">12 derniers mois · {s.count_year} consos</span></div>
        {last && <div><span className="small">Ce mois-ci</span><b>{euros(last.amount)}</b></div>}
      </section>
      <Pie title="Répartition par entité" slices={s.pie_entities} />
      <Pie title="Répartition par produit" slices={s.pie_products} />
      <Pie title="Répartition par catégorie" slices={s.pie_categories} />
      {s.top_products.length > 0 && (
        <section>
          <h3>Les classiques</h3>
          <Bars rows={s.top_products.map((p) => ({ label: p.name, value: p.quantity, text: `×${p.quantity}` }))} />
        </section>
      )}
      <section>
        <h3>12 derniers mois</h3>
        <Columns unit=" €" label="Dépenses par mois" average={`Moyenne : ${euros(String(mean))} par mois`}
          values={s.per_month.map((m) => Number(m.amount))}
          labels={s.per_month.map((m) => month(m.month, "narrow"))}
          describe={(i) => `${month(s.per_month[i].month, "long")} : ${euros(s.per_month[i].amount)}`} />
      </section>
    </div>
  );
}

/** Couleur du trait d'une ligne d'historique : d'où vient la conso. */
function originColor(i: KfetItem): string {
  if (i.kind === "recharge") return "#4be39a";
  if (/guinche/i.test(i.entity)) return "#a982ff";
  if (/^c'?vis/i.test(i.entity)) return "#ff6b6b";
  return /^k'?fet/i.test(i.entity) ? "#ffcc33" : "#6cc4ff";
}

function History({ base }: { base: string }) {
  const [items, setItems] = useState<KfetItem[]>([]);
  const [q, setQ] = useState("");
  const [more, setMore] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async (before?: number) => {
    setBusy(true);
    setError(null);
    try {
      const page = await api<KfetItem[]>(`${base}/history${before ? `?before=${before}` : ""}`);
      if (!Array.isArray(page)) return; // compte pas encore relié à une fiche
      setItems((prev) => (before ? [...prev, ...page] : page));
      setMore(page.length >= 46);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    setItems([]);
    load();
  }, [base]);

  const shown = items.filter((i) => matches(q, i.label, i.entity, i.for));
  return (
    <>
      <SearchBox value={q} onChange={setQ} placeholder="Chercher un produit, un lieu" />
      <ul className="hist origine">
        {shown.map((i) => (
          <li key={i.id} style={{ borderLeftColor: originColor(i) }}>
            <div>
              <div>{i.quantity > 1 && `${i.quantity} × `}{i.label}</div>
              <div className="muted small">
                {when(i.date)}{i.entity && ` · ${i.entity}`}{i.for && ` · pour ${i.for}`}
              </div>
            </div>
            <span className={Number(i.amount) >= 0 ? "plus" : "minus"}>{Number(i.amount) > 0 && "+"}{euros(i.amount)}</span>
          </li>
        ))}
      </ul>
      {error && <p className="error">{error}</p>}
      {items.length === 0 && !error && <p className="muted">{busy ? "Chargement…" : "Rien pour l'instant."}</p>}
      {q.trim() && items.length > 0 && !shown.length && <p className="muted">Rien à ce nom dans les consos déjà chargées.</p>}
      {more && items.length > 0 && (
        <button className="btn ghost" disabled={busy} onClick={() => load(items[items.length - 1].date)}>
          {busy ? "Chargement…" : "Plus ancien"}
        </button>
      )}
    </>
  );
}

/** Barres horizontales simples, sans librairie. */
function Bars({ rows }: { rows: { label: string; value: number; text: string }[] }) {
  const max = Math.max(...rows.map((r) => r.value), 0) || 1;
  return (
    <div className="bars">
      {rows.map((r) => (
        <div key={r.label} className="bar-row">
          <span className="bar-label">{r.label}</span>
          <span className="bar-track"><span className="bar" style={{ width: `${(r.value / max) * 100}%` }} /></span>
          <span className="bar-value">{r.text}</span>
        </div>
      ))}
    </div>
  );
}

function GeneralStats() {
  const { data, error, loading } = useApi<KfetStats>("kfet/stats");
  if (loading) return <p className="muted">Chargement…</p>;
  if (error) return <p className="error">{error}</p>;
  if (!data) return null;
  const day = (d: string) => new Date(`${d}T00:00`).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
  return (
    <>
      <div className="card kf-big">
        <section className="kf-totals">
          <div><span className="small">Total des consos</span><b>{euros(data.total)}</b><span className="small muted">{data.days} derniers jours</span></div>
          <div><span className="small">Débucquages</span><b>{data.count.toLocaleString("fr-FR")}</b></div>
        </section>
        <Pie title="Répartition par entité" slices={data.per_entity.map((e) => ({ label: e.entity, amount: e.amount }))} />
        <section>
          <h3>Top produits</h3>
          <Bars rows={data.top_products.map((p) => ({ label: p.name, value: p.quantity, text: `×${p.quantity}` }))} />
        </section>
        <section>
          <h3>{data.days} derniers jours</h3>
          <Columns unit=" €" label="Consos par jour" values={data.per_day.map((d) => Number(d.amount))}
            labels={data.per_day.map((d, i) => (i % 7 === 0 ? String(Number(d.day.slice(8))) : ""))}
            describe={(i) => `${day(data.per_day[i].day)} : ${euros(data.per_day[i].amount)}`} />
        </section>
        <section>
          <h3>Heures de pointe</h3>
          <Columns label="Débucquages par heure" values={data.per_hour.map((h) => h.count)}
            labels={data.per_hour.map((h) => (h.hour % 6 === 0 ? `${h.hour}h` : ""))}
            describe={(i) => `${data.per_hour[i].hour}h : ${data.per_hour[i].count.toLocaleString("fr-FR")} débucquages`} />
        </section>
      </div>
      <p className="muted small">Mis à jour {new Date(data.computed_at).toLocaleString("fr-FR", { timeZone: "Europe/Paris" })}.</p>
    </>
  );
}

/** Pas de fiche trouvée automatiquement : le PG choisit la sienne, un ZiKfet valide. */
function ClaimFiche({ pending, onDone }: { pending: KfetFiche | null; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  if (pending) {
    return (
      <section className="card">
        <h2 className="h-small">Demande envoyée</h2>
        <p>Tu as indiqué que ta fiche Kfet est <b>{pending.bucque || pending.name}</b> ({pending.name}, prom's {pending.proms || "?"}).</p>
        <p className="muted small">Un ZiKfet ou un admin doit valider avant que tu voies ton solde.</p>
      </section>
    );
  }
  const choose = async (p: KfetPg) => {
    if (!window.confirm(`Relier ton compte à la fiche Kfet « ${p.bucque || p.name} » ?`)) return;
    try {
      await api("kfet/me/claim", { method: "POST", json: { kfet_user_id: p.id } });
      onDone();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <>
      <section className="card">
        <h2 className="h-small">Retrouve ta fiche Kfet</h2>
        <p className="small">On n'a pas pu relier ton compte niki à ta fiche Kfet tout seuls. Cherche-toi et appuie sur « C'est moi » : un ZiKfet validera.</p>
      </section>
      {error && <p className="error">{error}</p>}
      <SearchPg action={{ label: "C'est moi", run: choose }} hideBalance />
    </>
  );
}

function Claims() {
  const { data, error, loading, reload } = useApi<KfetClaim[]>("kfet/claims");
  const [busy, setBusy] = useState<number | null>(null);
  const decide = async (id: number, decision: "approve" | "reject") => {
    setBusy(id);
    try {
      await api(`kfet/claims/${id}/${decision}`, { method: "POST" });
    } catch (e) {
      window.alert((e as Error).message);
    } finally {
      setBusy(null);
      reload();
    }
  };
  if (loading || error || !data?.length) return null;
  return (
    <>
    <h2 className="h-small">Demandes de lien à valider ({data.length})</h2>
    <ul className="card hist">
      {data.map((c) => (
        <li key={c.id} className="claim">
          <div>
            <div><b>{c.account.name || c.account.username}</b> <span className="muted small">({c.account.username})</span></div>
            <div className="small">dit être → <b>{c.fiche?.bucque || c.fiche?.name || "fiche introuvable"}</b>
              {c.fiche && <span className="muted"> · {c.fiche.name} · Fam's {c.fiche.fams || "?"} · Prom's {c.fiche.proms || "?"}</span>}
            </div>
            {c.already_linked_to.length > 0 && (
              <div className="small error">Fiche déjà reliée à : {c.already_linked_to.join(", ")}</div>
            )}
          </div>
          <div className="mine-actions">
            <button className="link" disabled={busy === c.id} onClick={() => decide(c.id, "approve")}>valider</button>
            <button className="link danger" disabled={busy === c.id} onClick={() => decide(c.id, "reject")}>refuser</button>
          </div>
        </li>
      ))}
    </ul>
    </>
  );
}

export function SearchPg({ action, hideBalance, onPick, placeholder }: {
  action?: { label: string; run: (p: KfetPg) => void };
  hideBalance?: boolean;
  onPick?: (p: KfetPg) => void;
  placeholder?: string;
} = {}) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<KfetPg[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (q.trim().length < 2) {
      setResults(null);
      return;
    }
    const t = setTimeout(() => {
      api<KfetPg[]>(`kfet/search?q=${encodeURIComponent(q.trim())}`)
        .then((r) => { setResults(r); setError(null); })
        .catch((e: Error) => setError(e.message));
    }, 246);
    return () => clearTimeout(t);
  }, [q]);

  return (
    <>
      <input className="search" type="search" placeholder={placeholder ?? "Bucque, nom, fam's, prom's…"} value={q}
        onChange={(e) => setQ(e.target.value)} aria-label="Chercher un PG à la Kfet" />
      {error && <p className="error">{error}</p>}
      {results?.length === 0 && <p className="muted">Personne.</p>}
      <ul className="dir">
        {results?.map((p) => (
          <li key={p.id} className={`dir-row${onPick ? " pickable" : ""}`} onClick={onPick ? () => onPick(p) : undefined}
            role={onPick ? "button" : undefined} tabIndex={onPick ? 0 : undefined}
            onKeyDown={onPick ? (e) => e.key === "Enter" && onPick(p) : undefined}>
            <div>
              <div className="dir-name">{p.bucque || p.name}</div>
              <div className="muted small">
                {[p.fams && `Fam's ${p.fams}`, p.proms && `Prom's ${p.proms}`, p.bucque && p.name].filter(Boolean).join(" · ")}
              </div>
            </div>
            {action ? (
              <button className="btn sm" onClick={() => action.run(p)}>{action.label}</button>
            ) : (
              !hideBalance && p.balance !== null && (
                <span className={Number(p.balance) < 0 ? "minus" : ""}>{euros(p.balance)}</span>
              )
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
