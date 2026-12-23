import { useCallback, useEffect, useState } from "react";
import { api, type Averages, type AvgNote, type AvgSemester, type AvgUe, type LiseNotes } from "../api";
import { Choice, day, LiseTab } from "./Scolarite";

/** Moyennes par UE : notes de Lise et coefficients de l'Excel de l'école. L'Excel ne connaît pas
 *  les codes de Lise : chaque PG relie ses notes, et le choix le plus voté vaut pour tous. */

export default function Moyennes() {
  return <LiseTab<LiseNotes> kind="notes" title="Moyennes">{(page) => <AveragesView stamp={page.updated_at} />}</LiseTab>;
}

const SHEETS_KEY = "kinapp-moyennes-filieres";
const fr = (n: number) => n.toLocaleString("fr-FR", { maximumFractionDigits: 3 });

/** Filière choisie à la main, par semestre : { S7: "GIE" }. */
function savedSheets(): Record<string, string> {
  try {
    return JSON.parse(localStorage.getItem(SHEETS_KEY) ?? "{}") ?? {};
  } catch {
    return {};
  }
}

function AveragesView({ stamp }: { stamp: string }) {
  const [sheets, setSheets] = useState(savedSheets);
  const [data, setData] = useState<Averages | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const query = new URLSearchParams(sheets).toString();

  useEffect(() => {
    let current = true;
    api<Averages>(`lise/moyennes?${query}`)
      .then((d) => { if (current) { setData(d); setError(null); } })
      .catch((e: Error) => { if (current) setError(e.message); });
    return () => { current = false; };
  }, [query, stamp]);

  const vote = useCallback(async (sheet: string, code: string, evaluation: number | null) => {
    setData(await api<Averages>(`lise/moyennes/vote?${query}`, { method: "POST", json: { sheet, code, evaluation } }));
  }, [query]);

  function choose(semester: string, sheet: string) {
    const next = { ...sheets, [semester || "autre"]: sheet };
    setSheets(next);
    try {
      localStorage.setItem(SHEETS_KEY, JSON.stringify(next));
    } catch { /* navigation privée : le choix ne tient que le temps de la page */ }
  }

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Calcul…</p>;
  if (data.sheets.length === 0) return <p className="muted">Les coefficients n'ont pas encore été importés dans Kinapp.</p>;
  if (data.semesters.length === 0) return <p className="muted">Aucune note sur Lise pour l'instant.</p>;
  // Par défaut, le semestre le plus récent dont la filière est reconnue.
  const semester = data.semesters.find((s) => s.semester === picked)
    ?? data.semesters.find((s) => s.sheet) ?? data.semesters[0];
  return (
    <>
      {data.semesters.length > 1 && (
        <Choice label="Semestre" value={semester.semester} onChange={setPicked}
          options={data.semesters.map((s) => [s.semester, s.semester || "Autres"])} />
      )}
      <Choice label="Filière" value={semester.sheet} onChange={(s) => choose(semester.semester, s)}
        options={data.sheets.map((s) => [s, s])} />
      {semester.sheet
        ? <Semester key={`${semester.semester}-${semester.sheet}`} s={semester} needed={data.votes_needed} onVote={vote} />
        : <p className="muted">
            Kinapp n'a pas reconnu la filière de ce semestre. Choisis-la seulement si elle est dans la liste :
            les autres semestres n'ont pas encore leurs coefficients ici.
          </p>}
    </>
  );
}

type Vote = (sheet: string, code: string, evaluation: number | null) => Promise<void>;

function Semester({ s, needed, onVote }: { s: AvgSemester; needed: number; onVote: Vote }) {
  // Un même code peut revenir sur deux lignes de Lise : un seul choix.
  const notes = [...new Map(s.notes.map((n) => [n.key, n])).values()];
  const todo = notes.filter((n) => !n.voted);
  const done = notes.filter((n) => n.voted);
  return (
    <>
      {todo.length > 0 && (
        <section>
          <h2 className="h-small sc-group">{todo.length > 1 ? `${todo.length} notes à relier` : "1 note à relier"}</h2>
          <p className="muted small">
            Dis à quelle ligne de l'Excel correspond chaque note. Après {needed} votes, le choix le plus voté
            s'applique à tout le monde et on ne demande plus.
          </p>
          {todo.map((n) => (
            <div key={n.key} className="card mo-vote"><Pick n={n} s={s} needed={needed} onVote={onVote} /></div>
          ))}
        </section>
      )}
      {s.groups.some((g) => g.average !== null) && (
        <div className="card mo-groups">
          {s.groups.map((g) => (
            <div key={g.name}><b>{g.average === null ? "–" : fr(g.average)}</b><span className="muted small">{g.name}</span></div>
          ))}
        </div>
      )}
      <ul className="sc-list">{s.ues.map((u) => <li key={u.code} className="card"><UeAverage u={u} /></li>)}</ul>
      {done.length > 0 && (
        <details className="card">
          <summary>Notes reliées ({done.length})</summary>
          <ul className="sc-list mo-links">
            {done.map((n) => <li key={n.key}><Pick n={n} s={s} needed={needed} onVote={onVote} /></li>)}
          </ul>
        </details>
      )}
      <p className="muted small">
        Calcul indicatif : coefficients de l'Excel des PG, sur les notes déjà tombées, sans les revalid'ss.
      </p>
    </>
  );
}

/** Une note et la ligne de l'Excel choisie ; modifiable tant que le vote n'est pas terminé. */
function Pick({ n, s, needed, onVote }: { n: AvgNote; s: AvgSemester; needed: number; onVote: Vote }) {
  const saved = n.voted ? String(n.evaluation ?? "none") : "";
  const [value, setValue] = useState(saved);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // L'UE lue dans le code Lise d'abord.
  const ues = [...s.ues].sort((a, b) => Number(b.code === n.ue) - Number(a.code === n.ue));

  async function send() {
    setBusy(true);
    setError(null);
    try {
      await onVote(s.sheet, n.key, value === "none" ? null : Number(value));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const ue = s.ues.find((u) => u.evaluations.some((e) => e.id === n.evaluation));
  return (
    <>
      <div className="sc-row-head">
        <div className="sc-main">
          <div className="dir-name">{n.title}</div>
          <div className="muted small">{[day(n.date), n.key].join(" · ")}</div>
        </div>
        <div className="sc-note">{n.note || <span className="muted small">Pas de note</span>}</div>
      </div>
      {n.settled ? (
        <div className="small">
          {ue ? `${ue.code} · ${ue.evaluations.find((e) => e.id === n.evaluation)?.name}` : "Pas dans l'Excel, ne compte pas"}
        </div>
      ) : (
        <>
          <div className="mo-pick">
            <select value={value} aria-label={`Ligne de l'Excel pour ${n.title}`} onChange={(e) => setValue(e.target.value)}>
              <option value="" disabled>C'est laquelle ?</option>
              {ues.map((u) => (
                <optgroup key={u.code} label={`${u.code} · ${u.name}`}>
                  {u.evaluations.map((e) => <option key={e.id} value={e.id}>{e.name} (coef {fr(e.coef)})</option>)}
                </optgroup>
              ))}
              <optgroup label="Autre"><option value="none">Pas dans l'Excel</option></optgroup>
            </select>
            <button type="button" className="btn sm" disabled={busy || !value || value === saved} onClick={send}>
              {n.voted ? "Changer" : "Valider"}
            </button>
          </div>
          <div className="muted small">
            {n.votes < needed ? `${n.votes} vote${n.votes > 1 ? "s" : ""} sur ${needed}` : "Égalité : le prochain vote départage."}
          </div>
        </>
      )}
      {error && <p className="error small">{error}</p>}
    </>
  );
}

function UeAverage({ u }: { u: AvgUe }) {
  return (
    <>
      <div className="sc-row-head">
        <div className="sc-main dir-name">{u.name} <span className="muted small">{u.code} · coef {fr(u.coef)}</span></div>
        <div className="sc-note">{u.average === null ? <span className="muted small">Rien de relié</span> : fr(u.average)}</div>
      </div>
      {u.average !== null && (u.covered < 99 || u.provisional) && (
        <div className="muted small">
          {u.covered < 99 && `Sur ${u.covered} % de l'UE.`}
          {u.provisional && " Provisoire : le vote n'est pas terminé pour toutes ces notes."}
        </div>
      )}
      <details className="small">
        <summary>Détail</summary>
        <ul className="sc-list sc-sub">
          {u.evaluations.map((e) => (
            <li key={e.id}>
              <span className="sc-main">{e.name}</span>
              <span className="muted">coef {fr(e.coef)}</span>
              <span>{e.value === null ? "–" : fr(e.value)}</span>
            </li>
          ))}
        </ul>
      </details>
    </>
  );
}
