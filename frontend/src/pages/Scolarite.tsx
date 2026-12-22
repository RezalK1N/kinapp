import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError, type LiseAbsences, type LiseNotes, type LiseState } from "../api";
import { formatLiseId } from "./Profile";

/** Onglets Notes et Absences : lus dans Lise avec le compte du PG. La dernière copie
 *  s'affiche tout de suite, puis Lise est relue si elle date. */

const day = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" });
const when = (iso: string) =>
  new Date(iso).toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const hours = (min: number) => min > 0 && min < 60 ? `${min} min` : `${Math.floor(min / 60)} h${min % 60 ? ` ${String(min % 60).padStart(2, "0")}` : ""}`;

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
      await api("lise/connect", { method: "POST", json: { lise_id: id, password, remember } });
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
    </form>
  );
}

function LiseTab<P extends LiseNotes | LiseAbsences>({ kind, title, children }: {
  kind: "notes" | "absences"; title: string; children: (page: P) => ReactNode;
}) {
  const [state, setState] = useState<LiseState<P> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      setState(await api<LiseState<P>>(`lise/${kind}`, { method: "POST" }));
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
      {busy && !page && <p className="muted">Lecture de Lise, quelques secondes…</p>}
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

function NotesList({ page }: { page: LiseNotes }) {
  const semesters = [...new Set(page.items.map((n) => n.semester).filter(Boolean))]
    .sort((a, b) => Number(b.slice(1)) - Number(a.slice(1)));
  const [semester, setSemester] = useState("");
  if (page.items.length === 0) return <p className="muted">Aucune note sur Lise pour l'instant.</p>;
  const shown = page.items.filter((n) => !semester || n.semester === semester);
  return (
    <>
      {semesters.length > 1 && (
        <div className="sc-sem" role="group" aria-label="Semestre">
          {["", ...semesters].map((s) => (
            <button key={s} type="button" className={`btn sm${s === semester ? "" : " ghost"}`}
              aria-pressed={s === semester} onClick={() => setSemester(s)}>{s || "Toutes"}</button>
          ))}
        </div>
      )}
      <ul className="sc-list">
        {shown.map((n, i) => (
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
    </>
  );
}

export function Absences() {
  return (
    <LiseTab<LiseAbsences> kind="absences" title="Absences">
      {(page) =>
        page.items.length === 0 ? (
          <p className="muted">Aucune absence sur Lise.</p>
        ) : (
          <>
            <div className="card sc-totals">
              <div><b>{hours(page.minutes)}</b><span className="muted small">au total</span></div>
              <div><b>{hours(page.minutes_unexcused)}</b><span className="muted small">non excusées</span></div>
            </div>
            <ul className="sc-list">
              {page.items.map((a, i) => (
                <li key={`${a.date}-${a.time}-${i}`} className="card sc-row">
                  <div className="sc-main">
                    <div className="dir-name">{a.subject || a.course}</div>
                    <div className="muted small">{[day(a.date), a.time, a.teachers].filter(Boolean).join(" · ")}</div>
                    <div className={`small${a.excused ? "" : " sc-bad"}`}>{a.reason || "Sans motif"}</div>
                  </div>
                  <div className="sc-note">{a.minutes ? hours(a.minutes) : a.duration}</div>
                </li>
              ))}
            </ul>
          </>
        )
      }
    </LiseTab>
  );
}
