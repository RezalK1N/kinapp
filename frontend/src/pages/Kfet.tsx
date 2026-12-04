import { useEffect, useState } from "react";
import { api, type KfetItem, type KfetMe, type KfetPg, type KfetStats } from "../api";
import { useApi } from "../hooks";

type Tab = "compte" | "stats" | "chercher";

const euros = (v: string) =>
  Number(v).toLocaleString("fr-FR", { style: "currency", currency: "EUR" });
const when = (ts: number) =>
  new Date(ts * 1000).toLocaleString("fr-FR", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Paris" });

export default function Kfet() {
  const [tab, setTab] = useState<Tab>("compte");
  return (
    <div className="page narrow">
      <h1>Kfet</h1>
      <div className="seg three" role="tablist">
        {([["compte", "Mon compte"], ["stats", "Stats"], ["chercher", "Chercher"]] as [Tab, string][]).map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>
            {label}
          </button>
        ))}
      </div>
      {tab === "compte" && <MyAccount />}
      {tab === "stats" && <GeneralStats />}
      {tab === "chercher" && <SearchPg />}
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

function MyAccount() {
  const { data, error, loading } = useApi<KfetMe>("kfet/me");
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
  if (!data.linked) return <p className="card muted">{data.detail}</p>;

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
              <div className="muted small">{when(i.date)}{i.entity && ` · ${i.entity}`}</div>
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

function SearchPg() {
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
            {p.balance !== null && (
              <span className={Number(p.balance) < 0 ? "minus" : ""}>{euros(p.balance)}</span>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
