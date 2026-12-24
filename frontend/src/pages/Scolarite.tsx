import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError, type LiseAbsence, type LiseAbsences, type LiseNote, type LiseNotes, type LiseState, type LiseUe } from "../api";
import SearchBox from "../components/SearchBox";
import { matches } from "../text";
import { formatLiseId } from "./Profile";

/** Onglets Notes et Absences : lus dans Lise avec le compte du PG. La dernière copie
 *  s'affiche tout de suite, puis Lise est relue si elle date. */

export const day = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" });
const when = (iso: string) =>
  new Date(iso).toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const hours = (min: number) => min > 0 && min < 60 ? `${min} min` : `${Math.floor(min / 60)} h${min % 60 ? ` ${String(min % 60).padStart(2, "0")}` : ""}`;

/** Appel qui lit Lise. Trop de lectures à la fois sur Kinapp : on réessaie pendant une minute. */
async function liseApi<T>(path: string, json?: unknown): Promise<T> {
  for (let i = 0; ; i++) {
    try {
      return await api<T>(path, { method: "POST", json });
    } catch (e) {
      const busy = e instanceof ApiError && (e.data as { code?: string } | null)?.code === "busy";
      if (!busy || i >= 7) throw e;
      await new Promise((r) => setTimeout(r, 8000));
    }
  }
}

function LiseLogin({ liseId, onDone }: { liseId: string; onDone: () => void }) {
  const [id, setId] = useState(liseId);
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await liseApi("lise/connect", { lise_id: id, password, remember });
      setPassword("");
      onDone();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card form" onSubmit={submit}>
      <h2 className="h-small">Connexion à Lise</h2>
      <label>
        Identifiant Lise
        <input value={id} inputMode="numeric" pattern="[0-9]{4}-[0-9]{4}" maxLength={9} autoComplete="username"
          placeholder="2024-1234" title="Format 2024-1234" required onChange={(e) => setId(formatLiseId(e.target.value))} />
      </label>
      <label>
        Mot de passe de l'école
        <input type="password" autoComplete="current-password" value={password} required
          onChange={(e) => setPassword(e.target.value)} />
      </label>
      <label className="check">
        <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
        Rester connecté sur cet appareil
      </label>
      <p className="muted small">
        {remember
          ? "Ton mot de passe est gardé chiffré, et seul cet appareil a la clé. Tu ne le retapes plus ici pendant 180 jours."
          : "Ton mot de passe sert à ouvrir Lise, puis Kinapp l'oublie. Tu devras le retaper quand Lise te déconnectera."}
      </p>
      {error && <p className="error small">{error}</p>}
      <button className="btn" disabled={busy || !password || id.length < 9}>{busy ? "Connexion…" : "Se connecter"}</button>
      {busy && <p className="muted small">Lise est lent à s'ouvrir : compte 15 à 20 secondes.</p>}
    </form>
  );
}

export function LiseTab<P extends LiseNotes | LiseAbsences>({ kind, title, children }: {
  kind: "notes" | "absences"; title: string; children: (page: P) => ReactNode;
}) {
  const [state, setState] = useState<LiseState<P> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      setState(await liseApi<LiseState<P>>(`lise/${kind}`));
    } catch (e) {
      const login = e instanceof ApiError && (e.data as { code?: string } | null)?.code === "lise_login";
      if (login) setState((s) => s && { ...s, needs_login: true });
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, [kind]);

  const load = useCallback(async () => {
    setError(null);
    try {
      const s = await api<LiseState<P>>(`lise/${kind}`);
      setState(s);
      if (s.connected && s.stale && !s.needs_login) await refresh();
    } catch (e) {
      setError((e as Error).message);
    }
  }, [kind, refresh]);
  useEffect(() => void load(), [load]);

  async function forget() {
    if (!window.confirm("Oublier ton accès à Lise sur tous tes appareils ?")) return;
    try {
      await api("lise/disconnect", { method: "POST" });
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const page = state?.page;
  return (
    <div className="page narrow">
      <h1>{title}</h1>
      {error && <p className="error">{error}</p>}
      {!state && !error && <p className="muted">Chargement…</p>}
      {state && (!state.connected || state.needs_login) && (
        <LiseLogin liseId={state.lise_id} onDone={load} />
      )}
      {busy && !page && <p className="muted">Lecture de Lise, ça peut prendre 20 secondes…</p>}
      {page && (
        <>
          <div className="sc-bar muted small">
            <span>{busy ? "Lecture de Lise…" : `Lu sur Lise le ${when(page.updated_at)}`}</span>
            {!state.needs_login && (
              <button type="button" className="link" disabled={busy} onClick={refresh}>Actualiser</button>
            )}
          </div>
          {(!page.complete || page.skipped > 0) && (
            <p className="cv-note small">Kinapp n'a pas pu lire toutes les lignes. Vérifie sur <LiseLink />.</p>
          )}
          {children(page)}
        </>
      )}
      {state?.connected && !page && !busy && !state.needs_login && (
        <button type="button" className="btn" onClick={refresh}>Réessayer</button>
      )}
      <p className="muted small sc-foot">
        Lecture seule, visible par toi seul. En cas de doute, <LiseLink /> fait foi.
        {state?.connected && (
          <>{" "}<button type="button" className="link" onClick={forget}>Oublier mon accès à Lise</button></>
        )}
      </p>
    </div>
  );
}

const LiseLink = () => <a href="https://lise.ensam.eu" target="_blank" rel="noreferrer">lise.ensam.eu</a>;

export function Notes() {
  return <LiseTab<LiseNotes> kind="notes" title="Notes">{(page) => <NotesList page={page} />}</LiseTab>;
}

/** Boutons côte à côte, un seul actif. */
export function Choice<T extends string>({ label, value, options, onChange }: {
  label: string; value: T; options: [T, string][]; onChange: (v: T) => void;
}) {
  return (
    <div className="sc-sem" role="group" aria-label={label}>
      <span className="muted small">{label}</span>
      {options.map(([v, text]) => (
        <button key={v} type="button" className={`btn sm${v === value ? "" : " ghost"}`}
          aria-pressed={v === value} onClick={() => onChange(v)}>{text}</button>
      ))}
    </div>
  );
}

type NoteSort = "date" | "ue" | "semester";
const semNumber = (s: string) => Number(s.slice(1)) || 0;

/** Notes en groupes titrés, chacun de la plus récente à la plus ancienne (ordre de l'API). */
function groupNotes(items: LiseNote[], sort: NoteSort): [string, LiseNote[]][] {
  if (sort === "date") return [["", items]];
  const groups = new Map<string, LiseNote[]>();
  for (const n of items) {
    const key = sort === "ue" ? [n.ue, n.ue_name].filter(Boolean).join(" · ") : n.semester;
    groups.set(key, [...(groups.get(key) ?? []), n]);
  }
  return [...groups]
    .sort(([a], [b]) => {
      if (!a || !b) return a ? -1 : b ? 1 : 0; // sans matière ni semestre : à la fin
      return sort === "ue" ? a.localeCompare(b, "fr") : semNumber(b) - semNumber(a);
    })
    .map(([key, notes]) => [key || (sort === "ue" ? "Matière inconnue" : "Semestre inconnu"), notes]);
}

function NotesList({ page }: { page: LiseNotes }) {
  const semesters = [...new Set(page.items.map((n) => n.semester).filter(Boolean))]
    .sort((a, b) => semNumber(b) - semNumber(a));
  const [semester, setSemester] = useState("");
  const [sort, setSort] = useState<NoteSort>("date");
  const [q, setQ] = useState("");
  if (page.items.length === 0) return <p className="muted">Aucune note sur Lise pour l'instant.</p>;
  const shown = page.items.filter((n) => (!semester || n.semester === semester) && matches(q, n.title, n.code, n.ue_name, n.teachers));
  return (
    <>
      <SearchBox value={q} onChange={setQ} placeholder="Chercher une matière" />
      <Choice label="Trier par" value={sort} onChange={setSort}
        options={[["date", "Date"], ["ue", "Matière"], ["semester", "Semestre"]]} />
      {semesters.length > 1 && (
        <Choice label="Afficher" value={semester} onChange={setSemester}
          options={["", ...semesters].map((s) => [s, s || "Toutes"])} />
      )}
      {!shown.length && <p className="muted">Aucune note à ce nom.</p>}
      {groupNotes(shown, sort).map(([title, notes]) => (
        <section key={title}>
          {title && <h2 className="h-small sc-group">{title}</h2>}
          <ul className="sc-list">
            {notes.map((n, i) => (
              <li key={`${n.code}-${n.date}-${i}`} className="card sc-row">
                <div className="sc-main">
                  <div className="dir-name">{n.title}</div>
                  <div className="muted small">{[day(n.date), n.teachers].filter(Boolean).join(" · ")}</div>
                  {n.absence && <div className="small">{n.absence}</div>}
                  {n.comment && <div className="small sc-comment">{n.comment}</div>}
                </div>
                <div className="sc-note">{n.note || <span className="muted small">Pas de note</span>}</div>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}

export function Absences() {
  return (
    <LiseTab<LiseAbsences> kind="absences" title="Absences">{(page) => <AbsencesView page={page} />}</LiseTab>
  );
}

function AbsencesView({ page }: { page: LiseAbsences }) {
  const [view, setView] = useState<"all" | "ue">("all");
  const [q, setQ] = useState("");
  if (page.items.length === 0) return <p className="muted">Aucune absence sur Lise.</p>;
  return (
    <>
      <div className="card sc-totals">
        <div className={page.minutes_unexcused ? "sc-bad" : ""}>
          <b>{hours(page.minutes_unexcused)}</b><span className="small">non justifiées</span>
        </div>
        <div><b>{hours(page.minutes - page.minutes_unexcused)}</b><span className="muted small">justifiées</span></div>
        <div><b>{hours(page.minutes)}</b><span className="muted small">au total</span></div>
      </div>
      <div className="seg">
        <button type="button" className={view === "all" ? "on" : ""} aria-pressed={view === "all"} onClick={() => setView("all")}>Vue générale</button>
        <button type="button" className={view === "ue" ? "on" : ""} aria-pressed={view === "ue"} onClick={() => setView("ue")}>Par UE</button>
      </div>
      {view === "all" && <SearchBox value={q} onChange={setQ} placeholder="Chercher un cours, un motif" />}
      {view === "all" ? <ul className="sc-list">{page.items.filter((a) => matches(q, a.ue_code, a.course, a.subject, a.reason, a.teachers)).map((a, i) => <AbsenceRow key={i} a={a} />)}</ul> : <UeList page={page} />}
    </>
  );
}

function AbsenceRow({ a }: { a: LiseAbsence }) {
  return (
    <li className="card sc-row">
      <div className="sc-main">
        <div className="dir-name">{a.ue_code || a.course || a.subject}</div>
        {a.ue_code && a.course && <div className="small">{a.course}</div>}
        <div className="muted small">{[day(a.date), a.time, a.teachers].filter(Boolean).join(" · ")}</div>
        <div className={`small${a.excused ? "" : " sc-bad"}`}>{a.reason || "Sans motif"}</div>
      </div>
      <div className="sc-note">{a.minutes ? hours(a.minutes) : a.duration || "?"}</div>
    </li>
  );
}

type UeSort = "risk" | "hours" | "name";
const UE_SORTS: Record<UeSort, (a: LiseUe, b: LiseUe) => number> = {
  // Total inconnu : après les UE dont on connaît le pourcentage.
  risk: (a, b) => (b.percent ?? -1) - (a.percent ?? -1) || b.minutes_unexcused - a.minutes_unexcused,
  hours: (a, b) => b.minutes_unexcused - a.minutes_unexcused,
  name: (a, b) => (a.code || a.name).localeCompare(b.code || b.name, "fr"),
};

function UeList({ page }: { page: LiseAbsences }) {
  const [sort, setSort] = useState<UeSort>("risk");
  return (
    <>
      <Choice label="Trier par" value={sort} onChange={setSort}
        options={[["risk", "Risque"], ["hours", "Heures"], ["name", "Nom"]]} />
      <ul className="sc-list">
        {[...page.ues].sort(UE_SORTS[sort]).map((u) => (
          <li key={u.key} className="card">
            <UeCard u={u} limit={page.limit_percent} />
            <details className="small">
              <summary>Voir les absences</summary>
              <ul className="sc-list sc-sub">
                {page.items.filter((a) => a.ue === u.key).map((a, i) => (
                  <li key={i}>
                    <span>{[day(a.date), a.time].filter(Boolean).join(" · ")}</span>
                    <span className={a.excused ? "muted" : "sc-bad"}>{a.reason || "Sans motif"}</span>
                    <span>{a.minutes ? hours(a.minutes) : a.duration || "?"}</span>
                  </li>
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ul>
      <p className="muted small">
        Règle de l'école : pas plus de {page.limit_percent} % d'absences non justifiées dans une UE. Calcul indicatif :
        une absence peut apparaître sur Lise avec du retard, et les heures par UE sont celles de better-lise.
      </p>
    </>
  );
}

function UeCard({ u, limit }: { u: LiseUe; limit: number }) {
  const over = u.percent !== null && u.percent > limit;
  return (
    <>
      <div className="sc-row-head">
        <div className="sc-main dir-name">{u.code || u.name}
          <span className="muted small"> {[u.code && u.name, u.semester].filter(Boolean).join(" · ")}</span></div>
        <div className={`sc-note${over ? " sc-bad" : ""}`}>
          {u.percent === null ? hours(u.minutes_unexcused) : `${u.percent.toLocaleString("fr-FR")} %`}
        </div>
      </div>
      {u.percent !== null && (
        // Barre à l'échelle de deux fois la limite : le trait du milieu = la limite.
        <div className="sc-bar-ue" aria-hidden="true">
          <span className={over ? "over" : ""} style={{ width: `${Math.min(100, (u.percent / limit) * 50)}%` }} />
        </div>
      )}
      <div className="small">
        {hours(u.minutes_unexcused)} non justifiées{u.total !== null && ` sur ${hours(u.total)}`}
        {u.minutes > u.minutes_unexcused && <span className="muted"> · {hours(u.minutes - u.minutes_unexcused)} justifiées</span>}
      </div>
      <div className={`small${u.left !== null && u.left < 0 ? " sc-bad" : ""}`}>
        {u.total === null
          ? <span className="muted">Nombre d'heures de l'UE pas encore renseigné.</span>
          : u.left === null
            ? <span className="muted">Heures restantes inconnues : une absence n'a pas pu être lue.</span>
            : u.left < 0
              ? `Limite de ${limit} % dépassée de ${hours(-u.left)}.`
              : <>Tu peux encore sécher <b>{hours(u.left)}</b> sans dépasser {limit} %.</>}
      </div>
    </>
  );
}
