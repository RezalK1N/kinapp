import { useState, type CSSProperties, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type AdminLevel, type Boquette, type BoquetteHead, type BoquetteMember, type EventItem, type News } from "../api";
import { useMe } from "../auth";
import Avatar from "../components/Avatar";
import { isDark } from "../components/Cert";
import Icon from "../components/Icon";
import InfoCard from "../components/InfoCard";
import Levels from "../components/Levels";
import NextEvent from "../components/NextEvent";
import SearchBox from "../components/SearchBox";
import { useApi } from "../hooks";
import { matches } from "../text";

const color = (b: BoquetteHead) => ({ "--boq": isDark(b.color) ? "#fff" : b.color }) as CSSProperties;

function Emblem({ b, size }: { b: BoquetteHead; size: number }) {
  const style = { width: size, height: size };
  return b.logo ? <img className="boq-logo" src={b.logo} alt="" style={style} />
    : <span className="boq-logo" style={{ ...style, fontSize: size * 0.4 }} aria-hidden="true">{b.label.slice(0, 1).toUpperCase()}</span>;
}

/** Toutes les boquettes et institutions, les miennes d'abord. */
export default function Boquettes() {
  const { data, error } = useApi<BoquetteHead[]>("boquettes");
  const [q, setQ] = useState("");
  const found = (data ?? []).filter((b) => matches(q, b.label, b.tagline));
  const list = (title: string, rows: BoquetteHead[]) => rows.length > 0 && (
    <section>
      <h2 className="titre">{title}</h2>
      <div className="boq-grid">
        {rows.map((b) => (
          <Link key={b.key} to={`/boquettes/${b.key}`} className="boq-tile" style={color(b)}>
            <Emblem b={b} size={46} />
            <span><b>{b.label}</b><span className="small muted">{b.tagline || (b.can_manage && !b.published ? "Page à écrire" : "Page à venir")}</span></span>
          </Link>
        ))}
      </div>
    </section>
  );
  return (
    <div className="page">
      <h1>Boquettes</h1>
      <SearchBox value={q} onChange={setQ} placeholder="Chercher une boquette" />
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Chargement…</p>}
      {list("Les miennes", found.filter((b) => b.role))}
      {list(found.some((b) => b.role) ? "Toutes les autres" : "Boquettes et institutions", found.filter((b) => !b.role))}
      {data && !found.length && <p className="muted">Aucune boquette à ce nom.</p>}
    </div>
  );
}

/** La page d'une boquette : ce qu'elle fait, ses membres, ses dernières publications. */
export function BoquettePage() {
  const { key = "" } = useParams();
  const me = useMe();
  const { data: loaded, error } = useApi<Boquette>(`boquettes/${key}`);
  const [fresh, setFresh] = useState<Boquette | null>(null);
  const [editing, setEditing] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const b = fresh?.key === key ? fresh : loaded?.key === key ? loaded : null;
  const news = useApi<News[]>(`news?limit=5&tag=asso-${key}`);
  const events = useApi<EventItem[]>(`events?tag=asso-${key}`);
  if (error) return <div className="page narrow"><p className="error">{error}</p><Link to="/boquettes" className="lien">‹ Toutes les boquettes</Link></div>;
  if (!b) return <p className="muted">Chargement…</p>;

  const patch = async (path: string, json: object) => {
    setFailed(null);
    try {
      setFresh(await api<Boquette>(`boquettes/${key}${path}`, { method: "PATCH", json }));
    } catch (e) {
      setFailed((e as Error).message);
    }
  };
  const member = b.role !== null;
  const members = b.members.filter((m) => m.listed !== false && !m.hidden);
  const fact = (title: string, text: string) => text && <div><h3>{title}</h3><p>{text}</p></div>;

  return (
    <div className="page narrow boq" style={color(b)}>
      <Link to="/boquettes" className="small lien">‹ Toutes les boquettes</Link>
      {b.cover && <img className="boq-cover" src={b.cover} alt="" />}
      <header className="boq-head">
        <Emblem b={b} size={72} />
        <div><h1>{b.label}</h1>{b.tagline && <p>{b.tagline}</p>}{b.role && <span className="small muted">Tu es {b.role === "Zident" ? "Zident" : "membre"}</span>}</div>
      </header>

      {b.can_manage && (
        <div className="boq-gerer">
          {!b.published && <p className="small">Cette page n'est pas encore publiée : seuls ceux qui la gèrent la voient.</p>}
          <button type="button" className="btn sm" onClick={() => setEditing(!editing)}>{editing ? "Voir la page" : "Modifier la page et les membres"}</button>
          <Link to="/gestion" className="lien small">Bool'ss et propositions à valider{me.boolss_to_review ? ` (${me.boolss_to_review})` : ""} ›</Link>
        </div>
      )}
      {failed && <p className="error" role="alert">{failed}</p>}

      {editing && b.can_manage ? (
        <>
          <PageForm key={b.key} b={b} onSaved={setFresh} />
          <Moderation b={b} onChange={patch} onLevel={(rows) => setFresh({ ...b, members: rows })} />
        </>
      ) : (
        <>
          {!b.published && !b.can_manage && <p className="muted">La page de {b.label} n'est pas encore écrite. C'est à son Zident de la remplir.</p>}
          {b.about && <p className="boq-about">{b.about}</p>}
          {(b.when || b.join) && <div className="boq-faits">{fact("Quand et où", b.when)}{fact("Venir", b.join)}</div>}
          {members.length > 0 && (
            <section>
              <h2 className="titre">Membres ({members.length})</h2>
              <ul className="boq-membres">
                {members.map((m) => (
                  <li key={m.username}>
                    <Face m={m} />
                    <span>
                      <b>{m.name}</b>
                      <span className="small muted">{[m.full_name !== m.name && m.full_name, m.fams, m.proms].filter(Boolean).join(" · ")}</span>
                      {(m.zident || m.title) && <span className="small boq-role">{m.title || "Zident"}</span>}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {member && (b.published || b.can_manage) && (
            <button type="button" className="link small" onClick={() => patch(`/membres/${encodeURIComponent(me.username)}`, { hidden: !b.me_hidden })}>
              {b.me_hidden ? "Me montrer de nouveau parmi les membres" : "Ne plus m'afficher parmi les membres"}
            </button>
          )}
          {!!events.data?.length && (
            <section>
              <h2 className="titre">À venir</h2>
              <div className="boq-suite">{events.data.slice(0, 5).map((e) => <NextEvent key={e.id} e={e} />)}</div>
            </section>
          )}
          {!!news.data?.length && (
            <section>
              <h2 className="titre">Dernières infal'ss</h2>
              {news.data.map((n) => <InfoCard key={n.id} n={n} />)}
            </section>
          )}
        </>
      )}
    </div>
  );
}

const Face = ({ m }: { m: BoquetteMember }) => {
  const [first = "", ...rest] = (m.full_name || m.name).split(" ");
  return <Avatar who={{ first_name: first, last_name: rest.join(" "), avatar: m.avatar }} />;
};

/** Présentation de la boquette, écrite par son Zident. */
function PageForm({ b, onSaved }: { b: Boquette; onSaved: (b: Boquette) => void }) {
  const [text, setText] = useState({ tagline: b.tagline, about: b.about, when: b.when, join: b.join });
  const [published, setPublished] = useState(b.published);
  const [pics, setPics] = useState<{ logo?: File | null; cover?: File | null }>({}); // null : à retirer
  const [state, setState] = useState<"idle" | "busy" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);
  const edit = (patch: Partial<typeof text>) => { setText({ ...text, ...patch }); setState("idle"); };

  async function submit(e: FormEvent) {
    e.preventDefault();
    setState("busy");
    setError(null);
    const fd = new FormData();
    Object.entries(text).forEach(([k, v]) => fd.append(k, v));
    fd.append("published", String(published));
    (["logo", "cover"] as const).forEach((k) => {
      const f = pics[k];
      if (f) fd.append(k, f);
      else if (f === null) fd.append(`remove_${k}`, "true");
    });
    try {
      onSaved(await api<Boquette>(`boquettes/${b.key}`, { method: "PATCH", body: fd }));
      setPics({});
      setState("saved");
    } catch (err) {
      setError((err as Error).message);
      setState("idle");
    }
  }
  const pic = (k: "logo" | "cover", label: string) => (
    <div className="boq-pic">
      <label className="btn ghost sm"><Icon name="photo" size={18} /> {label}
        <input type="file" accept="image/*" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) { setPics({ ...pics, [k]: f }); setState("idle"); } }} />
      </label>
      <span className="small muted">{pics[k]?.name ?? (b[k] && pics[k] !== null ? "déjà choisi" : "aucun")}</span>
      {(pics[k] || (b[k] && pics[k] !== null)) && <button type="button" className="link small" onClick={() => { setPics({ ...pics, [k]: b[k] ? null : undefined }); setState("idle"); }}>Retirer</button>}
    </div>
  );
  return (
    <form className="form card" onSubmit={submit}>
      <h2 className="h-small">La page</h2>
      <label>En une phrase<input value={text.tagline} maxLength={120} onChange={(e) => edit({ tagline: e.target.value })} placeholder="On répare, on soude, on programme" /></label>
      <label>Ce que fait {b.label}<textarea rows={7} value={text.about} maxLength={4000} onChange={(e) => edit({ about: e.target.value })} /></label>
      <label>Quand et où<input value={text.when} maxLength={277} onChange={(e) => edit({ when: e.target.value })} placeholder="Le mardi à 20 h, au local" /></label>
      <label>Venir<input value={text.join} maxLength={277} onChange={(e) => edit({ join: e.target.value })} placeholder="Passe au local ou écris au Zident" /></label>
      {pic("logo", "Logo")}
      {pic("cover", "Phot'ss du haut")}
      <label className="check"><input type="checkbox" checked={published} onChange={(e) => { setPublished(e.target.checked); setState("idle"); }} /> Page publiée : tous les PG connectés la voient</label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row" style={{ alignItems: "center" }}>
        <button className="btn" disabled={state === "busy"}>{state === "busy" ? "Envoi…" : "Enregistrer"}</button>
        {state === "saved" && <span className="muted small">Enregistré.</span>}
      </div>
    </form>
  );
}

/** Les membres vus par le Zident : ce qu'ils font, s'ils sont affichés, ce qu'ils peuvent publier. */
function Moderation({ b, onChange, onLevel }: {
  b: Boquette; onChange: (path: string, json: object) => Promise<void>; onLevel: (rows: BoquetteMember[]) => void;
}) {
  const [q, setQ] = useState("");
  const [error, setError] = useState<string | null>(null);
  const setLevel = async (username: string, level: AdminLevel) => {
    setError(null);
    try {
      await api(`administration/associations/${b.key}`, { method: "PATCH", json: { username, level } });
      onLevel(b.members.map((m) => (m.username === username ? { ...m, level } : m)));
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const found = b.members.filter((m) => matches(q, m.name, m.full_name, m.fams, m.proms, m.title));
  return (
    <section className="card boq-mod">
      <h2 className="h-small">Les membres</h2>
      <p className="muted small">
        La liste vient du groupe {b.group}, géré dans niki : c'est là qu'on ajoute ou retire quelqu'un. Ici tu choisis ce qui
        s'affiche et qui publie pour {b.label}. Un membre qui propose attend ta validation.
      </p>
      {b.members.length > 8 && <SearchBox value={q} onChange={setQ} placeholder="Chercher un membre" />}
      {error && <p className="error" role="alert">{error}</p>}
      {found.map((m) => (
        <div key={m.username} className="ad-row">
          <div className="ad-row-label"><b>{m.name}</b><span className="muted small">{[m.fams, m.proms, m.listed === false && "hors annuaire, pas affiché"].filter(Boolean).join(" · ")}</span></div>
          <div className="boq-regl">
            <TitleField key={m.custom_title} m={m} onSave={(title) => onChange(`/membres/${encodeURIComponent(m.username)}`, { title })} />
            {m.listed !== false && (
              <label className="check small"><input type="checkbox" checked={!m.hidden} onChange={(e) => onChange(`/membres/${encodeURIComponent(m.username)}`, { hidden: !e.target.checked })} /> Affiché</label>
            )}
          </div>
          {m.zident ? <span className="ad-zident">Zident</span> : <Levels name={m.name} value={m.level ?? 0} max={2} onSet={(v) => setLevel(m.username, v)} />}
        </div>
      ))}
      {!found.length && <p className="muted small">Personne.</p>}
    </section>
  );
}

function TitleField({ m, onSave }: { m: BoquetteMember; onSave: (title: string) => void }) {
  const [v, setV] = useState(m.custom_title ?? "");
  const save = () => v.trim() !== (m.custom_title ?? "") && onSave(v.trim());
  return (
    <input value={v} maxLength={46} placeholder={m.title || "Rôle : Trez, Com…"} aria-label={`Rôle de ${m.name}`} onChange={(e) => setV(e.target.value)} onBlur={save}
      onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />
  );
}
