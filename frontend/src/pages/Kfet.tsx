import { useEffect, useState } from "react";
import { api, type KfetClaim, type KfetFiche, type KfetItem, type KfetMe, type KfetPg, type KfetStats } from "../api";
import { useApi } from "../hooks";

type Tab = "compte" | "stats" | "chercher" | "demandes";

const euros = (v: string) =>
  Number(v).toLocaleString("fr-FR", { style: "currency", currency: "EUR" });
const when = (ts: number) =>
  new Date(ts * 1000).toLocaleString("fr-FR", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Paris" });

export default function Kfet() {
  const [tab, setTab] = useState<Tab>("compte");
  const me = useApi<KfetMe>("kfet/me");
  const tabs: [Tab, string][] = [["compte", "Mon compte"], ["stats", "Stats"], ["chercher", "Chercher"]];
  if (me.data?.can_validate) tabs.push(["demandes", "Demandes"]);
  return (
    <div className="page narrow">
      <h1>Kfet</h1>
      <div className={`seg ${tabs.length === 4 ? "four" : "three"}`} role="tablist">
        {tabs.map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>
            {label}
          </button>
        ))}
      </div>
      {tab === "compte" && <MyAccount state={me} />}
      {tab === "stats" && <GeneralStats />}
      {tab === "chercher" && <SearchPg />}
      {tab === "demandes" && <Claims />}
    </div>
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

/** Colonnes verticales (par jour, par mois, par heure). */
function Columns({ values, labels, title }: { values: number[]; labels: string[]; title: (i: number) => string }) {
  const max = Math.max(...values, 0) || 1;
  return (
    <div className="cols-chart" role="img" aria-label="Histogramme">
      {values.map((v, i) => (
        <div key={i} className="col" title={title(i)}>
          <span className="col-bar" style={{ height: `${(v / max) * 100}%` }} />
          <span className="col-label">{labels[i]}</span>
        </div>
      ))}
    </div>
  );
}

function MyAccount({ state }: { state: ReturnType<typeof useApi<KfetMe>> }) {
  const { data, error, loading, reload } = state;
  const [items, setItems] = useState<KfetItem[]>([]);
  const [more, setMore] = useState(true);
  const [busy, setBusy] = useState(false);

  const load = async (before?: number) => {
    setBusy(true);
    try {
      const page = await api<KfetItem[]>(`kfet/me/history${before ? `?before=${before}` : ""}`);
      setItems((prev) => (before ? [...prev, ...page] : page));
      setMore(page.length >= 46);
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    if (data?.linked) load();
  }, [data]);

  if (loading) return <p className="muted">Chargement…</p>;
  if (error) return <p className="error">{error}</p>;
  if (!data) return null;
  if (!data.linked) return <ClaimFiche pending={data.pending} onDone={reload} />;

  const negative = Number(data.balance) < 0;
  const s = data.stats;
  return (
    <>
      <section className={`card balance${negative ? " negats" : ""}`}>
        <div className="muted small">Mon solde</div>
        <div className="balance-value">{euros(data.balance)}</div>
        {negative && <div className="small">Tu es en negat's.</div>}
      </section>

      <section className="card">
        <h2 className="h-small">Mes 12 derniers mois</h2>
        <p className="small muted">{euros(s.total_year)} dépensés · {s.count_year} consos</p>
        <Columns
          values={s.per_month.map((m) => Number(m.amount))}
          labels={s.per_month.map((m) => new Date(`${m.month}-01`).toLocaleDateString("fr-FR", { month: "narrow" }))}
          title={(i) => `${s.per_month[i].month} : ${euros(s.per_month[i].amount)}`}
        />
        {s.top_products.length > 0 && (
          <>
            <h3 className="small">Mes classiques</h3>
            <Bars rows={s.top_products.map((p) => ({ label: p.name, value: p.quantity, text: `×${p.quantity}` }))} />
          </>
        )}
      </section>

      <h2>Historique</h2>
      <ul className="card hist">
        {items.map((i) => (
          <li key={i.id}>
            <div>
              <div>{i.quantity > 1 && `${i.quantity} × `}{i.label}</div>
              <div className="muted small">
                {when(i.date)}{i.entity && ` · ${i.entity}`}{i.for && ` · pour ${i.for}`}
              </div>
            </div>
            <span className={Number(i.amount) >= 0 ? "plus" : "minus"}>{Number(i.amount) > 0 && "+"}{euros(i.amount)}</span>
          </li>
        ))}
        {items.length === 0 && !busy && <li className="muted">Rien pour l'instant.</li>}
      </ul>
      {more && items.length > 0 && (
        <button className="btn ghost" disabled={busy} onClick={() => load(items[items.length - 1].date)}>
          {busy ? "Chargement…" : "Plus ancien"}
        </button>
      )}
    </>
  );
}

function GeneralStats() {
  const { data, error, loading } = useApi<KfetStats>("kfet/stats");
  if (loading) return <p className="muted">Chargement…</p>;
  if (error) return <p className="error">{error}</p>;
  if (!data) return null;
  return (
    <>
      <section className="card">
        <h2 className="h-small">{data.days} derniers jours</h2>
        <p className="kpis">
          <span><b>{euros(data.total)}</b> de consos</span>
          <span><b>{data.count.toLocaleString("fr-FR")}</b> débucquages</span>
        </p>
        <Columns
          values={data.per_day.map((d) => Number(d.amount))}
          labels={data.per_day.map((d, i) => (i % 7 === 0 ? String(Number(d.day.slice(8))) : ""))}
          title={(i) => `${data.per_day[i].day} : ${euros(data.per_day[i].amount)}`}
        />
      </section>
      <section className="card">
        <h2 className="h-small">Par lieu</h2>
        <Bars rows={data.per_entity.map((e) => ({ label: e.entity, value: Number(e.amount), text: euros(e.amount) }))} />
      </section>
      <section className="card">
        <h2 className="h-small">Top produits</h2>
        <Bars rows={data.top_products.map((p) => ({ label: p.name, value: p.quantity, text: `×${p.quantity}` }))} />
      </section>
      <section className="card">
        <h2 className="h-small">Heures de pointe</h2>
        <Columns
          values={data.per_hour.map((h) => h.count)}
          labels={data.per_hour.map((h) => (h.hour % 6 === 0 ? `${h.hour}h` : ""))}
          title={(i) => `${i}h : ${data.per_hour[i].count}`}
        />
      </section>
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
  if (loading) return <p className="muted">Chargement…</p>;
  if (error) return <p className="error">{error}</p>;
  if (!data?.length) return <p className="card muted">Aucune demande en attente.</p>;
  return (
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
  );
}

function SearchPg({ action, hideBalance }: { action?: { label: string; run: (p: KfetPg) => void }; hideBalance?: boolean } = {}) {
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
      <input className="search" type="search" placeholder="Bucque, nom, fam's, prom's…" value={q}
        onChange={(e) => setQ(e.target.value)} aria-label="Chercher un PG à la Kfet" />
      {error && <p className="error">{error}</p>}
      {results?.length === 0 && <p className="muted">Personne.</p>}
      <ul className="dir">
        {results?.map((p) => (
          <li key={p.id} className="dir-row">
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
