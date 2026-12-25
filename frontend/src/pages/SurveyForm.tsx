import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useMe } from "../auth";
import DateTimeInput, { maskTime } from "../components/DateTimeInput";
import PersonPicker from "../components/PersonPicker";
import SearchBox from "../components/SearchBox";
import { addDays, isoDate, toLocalInput } from "../format";
import { useApi } from "../hooks";
import { KINDS, type QuestionKind, type Survey, type SurveyChoices } from "../surveys";
import { matches } from "../text";

const ALL = "tous";
type Option = { label: string; date: string; start: string; end: string };
type Draft = { key: number; kind: QuestionKind; title: string; required: boolean; options: Option[] };
type Values = {
  title: string; description: string; questions: Draft[]; targets: string[]; anonymous: boolean; closes: string; notify: boolean;
  admins: { username: string; name: string }[];
};

let lastKey = 0;
const option = (o: Partial<Option> = {}): Option => ({ label: "", date: "", start: "", end: "", ...o });
const question = (q: Partial<Draft> = {}): Draft => ({ kind: "single", title: "", required: false, options: [option(), option()], ...q, key: ++lastKey });
const hasChoices = (k: QuestionKind) => k === "single" || k === "multiple";

const DRAFT = "kinapp.sondage.brouillon"; // un sondage est long à écrire : gardé sur l'appareil jusqu'à la publication

function start(login: string): Values {
  try {
    const saved = JSON.parse(localStorage.getItem(DRAFT) ?? "null");
    if (saved?.login === login) return { ...saved.values, questions: saved.values.questions.map((q: Draft) => question(q)) };
  } catch { /* brouillon illisible : on repart de zéro */ }
  return { title: "", description: "", questions: [question()], targets: [], anonymous: false,
    closes: `${isoDate(addDays(new Date(), 7))}T20:00`, notify: false, admins: [] };
}

const from = (s: Survey): Values => ({
  title: s.title, description: s.description, anonymous: s.anonymous, closes: toLocalInput(s.closes_at), admins: s.admins,
  targets: s.everyone ? [ALL] : s.audiences.map((a) => a.key), notify: s.notify === "asked" || s.notify === "accepted",
  questions: s.questions.map((q) => question({ ...q, options: q.options.map((o) => option(o)) })),
});

/** Créer un sondage, ou modifier le mien. */
export default function SurveyForm() {
  const { id } = useParams();
  const survey = useApi<Survey>(id ? `sondages/${id}` : null);
  const choices = useApi<SurveyChoices>("sondages/cibles");
  const error = survey.error ?? choices.error;
  if (error) return <div className="page narrow"><p className="error">{error}</p></div>;
  if (!choices.data || (id && !survey.data)) return <div className="page narrow"><p className="muted">Chargement…</p></div>;
  return <Form key={id ?? "nouveau"} survey={id ? survey.data : null} choices={choices.data} />;
}

function Form({ survey, choices }: { survey: Survey | null; choices: SurveyChoices }) {
  const me = useMe();
  const navigate = useNavigate();
  const [v, setV] = useState<Values>(() => (survey ? from(survey) : start(me.username)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const published = useRef(false);
  const set = (patch: Partial<Values>) => setV((x) => ({ ...x, ...patch }));
  useEffect(() => {
    if (!survey && !published.current) localStorage.setItem(DRAFT, JSON.stringify({ login: me.username, values: v }));
  }, [v, survey, me.username]);

  // Dès la première réponse, ce que les gens ont lu avant de répondre ne change plus.
  const locked = !!survey?.responses;
  const kept = new Set(survey?.state === "published" ? (survey.everyone ? [ALL] : survey.audiences.map((a) => a.key)) : []);
  const mode = (key: string) => (key === ALL ? choices.everyone : choices.channels.find((c) => c.key === key)?.mode);
  const proposing = v.targets.some((k) => !kept.has(k) && mode(k) === "propose");

  const setQuestion = (key: number, patch: Partial<Draft>) => set({ questions: v.questions.map((q) => (q.key === key ? { ...q, ...patch } : q)) });
  const move = (i: number, by: number) => {
    const next = [...v.questions];
    next.splice(i + by, 0, ...next.splice(i, 1));
    set({ questions: next });
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    if (!v.targets.length && !locked) return setError("Choisis à qui s'adresse le sondage.");
    setBusy(true);
    setError(null);
    const json = {
      title: v.title, description: v.description, closes_at: new Date(v.closes).toISOString(), admins: v.admins.map((a) => a.username),
      ...(!survey?.notified && { notify: v.notify }),
      ...(!locked && {
        audiences: v.targets, anonymous: v.anonymous,
        questions: v.questions.map(({ kind, title, required, options }) => ({
          kind, title, required,
          options: hasChoices(kind) ? options.filter((o) => o.label.trim()) : kind === "date" ? options.filter((o) => o.date || o.start) : [],
        })),
      }),
    };
    try {
      const saved = await api<Survey>(survey ? `sondages/${survey.id}` : "sondages", { method: survey ? "PATCH" : "POST", json });
      if (!survey) {
        published.current = true;
        localStorage.removeItem(DRAFT);
      }
      navigate(`/sondages/${saved.id}`, { replace: true });
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <form className="page narrow no-swipe sd-edit" onSubmit={submit}>
      <Link to={survey ? `/sondages/${survey.id}` : "/sondages"} className="lien small">‹ {survey ? "Retour au sondage" : "Tous les sondages"}</Link>
      <h1>{survey ? "Modifier le sondage" : "Nouveau sondage"}</h1>
      <label>Titre
        <input value={v.title} maxLength={177} required placeholder="Qui vient au week-end ski ?" onChange={(e) => set({ title: e.target.value })} />
      </label>
      <label>Présentation (facultatif)
        <textarea rows={3} maxLength={4000} value={v.description} onChange={(e) => set({ description: e.target.value })} />
      </label>

      {locked ? <p className="sd-privacy small">Des PG ont déjà répondu : les questions, l'anonymat et les destinataires ne changent plus.</p> : (
        <>
          <h2>Questions</h2>
          {v.questions.map((q, i) => (
            <QuestionEditor key={q.key} q={q} n={i + 1} onChange={(patch) => setQuestion(q.key, patch)}
              onMove={(by) => move(i, by)} first={i === 0} last={i === v.questions.length - 1}
              onRemove={v.questions.length > 1 ? () => set({ questions: v.questions.filter((x) => x.key !== q.key) }) : undefined} />
          ))}
          <button type="button" className="ad-new vt-add" onClick={() => set({ questions: [...v.questions, question()] })}>Ajouter une question</button>

          <Targets choices={choices} value={v.targets} onChange={(targets) => set({ targets })} />

          <h2>Réponses</h2>
          <div className="seg">
            <button type="button" className={v.anonymous ? "" : "on"} aria-pressed={!v.anonymous} onClick={() => set({ anonymous: false })}>Avec les noms</button>
            <button type="button" className={v.anonymous ? "on" : ""} aria-pressed={v.anonymous} onClick={() => set({ anonymous: true })}>Anonymes</button>
          </div>
          <p className="muted small">{v.anonymous ? "Tu verras les réponses, jamais de qui elles viennent." : "Tu verras qui a répondu quoi. Chacun en est prévenu avant de répondre."}</p>
        </>
      )}

      <label>Clôture, réponses modifiables jusque-là
        <DateTimeInput value={v.closes} onChange={(closes) => set({ closes })} required />
      </label>

      <h2>Admins du sondage</h2>
      <p className="muted small">Toi, et ceux que tu ajoutes ici : vous seuls voyez les résultats.</p>
      {v.admins.length > 0 && (
        <div className="ad-chips">
          {v.admins.map((a) => (
            <span key={a.username} className="ad-chip">{a.name}
              <button type="button" aria-label={`Retirer ${a.name}`} onClick={() => set({ admins: v.admins.filter((x) => x.username !== a.username) })}>×</button>
            </span>
          ))}
        </div>
      )}
      <PersonPicker label="Ajouter un PG" from="sondages/pg" onPick={(p) => {
        if (p.username !== me.username && !v.admins.some((a) => a.username === p.username)) set({ admins: [...v.admins, { username: p.username, name: p.name }] });
      }} />

      <h2>Notification</h2>
      {survey?.notified ? <p className="muted small">Déjà envoyée.</p> : (
        <Check checked={v.notify} onChange={(notify) => set({ notify })} title="Prévenir par une notification">
          {choices.com_int ? "Elle part à la mise en ligne." : "Com int doit l'accepter avant l'envoi. Sans notification, le sondage reste visible sur l'accueil."}
        </Check>
      )}

      <div className="sd-send">
        {error && <p className="error small" role="alert">{error}</p>}
        {proposing && <p className="small">Il sera en ligne une fois accepté par Com int, ou par le Zident de la boquette visée.</p>}
        <button className="btn" disabled={busy}>{busy ? "Envoi…" : proposing ? "Proposer le sondage" : survey ? "Enregistrer" : "Publier le sondage"}</button>
      </div>
    </form>
  );
}

function Check({ checked, onChange, title, children }: { checked: boolean; onChange: (v: boolean) => void; title: string; children?: ReactNode }) {
  return (
    <label className="ad-perm">
      <span>{title}{children && <span className="muted small vt-hint">{children}</span>}</span>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
    </label>
  );
}

function QuestionEditor({ q, n, onChange, onMove, onRemove, first, last }: {
  q: Draft; n: number; onChange: (patch: Partial<Draft>) => void; onMove: (by: number) => void; onRemove?: () => void; first: boolean; last: boolean;
}) {
  const setOption = (i: number, patch: Partial<Option>) => onChange({ options: q.options.map((o, j) => (j === i ? { ...o, ...patch } : o)) });
  const drop = (i: number) => onChange({ options: q.options.filter((_, j) => j !== i) });
  const changeKind = (kind: QuestionKind) =>
    // Les choix écrits suivent entre « unique » et « multiples » ; ailleurs on repart à vide.
    onChange({ kind, options: hasChoices(kind) ? (hasChoices(q.kind) ? q.options : [option(), option()]) : [] });
  return (
    <section className="card sd-q" role="group" aria-label={`Question ${n}`}>
      <label>Question {n}
        <input value={q.title} maxLength={277} required onChange={(e) => onChange({ title: e.target.value })} />
      </label>
      <label>Type de réponse
        <select value={q.kind} onChange={(e) => changeKind(e.target.value as QuestionKind)}>
          {KINDS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </select>
      </label>
      {hasChoices(q.kind) && (
        <>
          {q.options.map((o, i) => (
            <div key={i} className="sd-row">
              <input value={o.label} maxLength={177} aria-label={`Choix ${i + 1}`} placeholder={`Choix ${i + 1}`} onChange={(e) => setOption(i, { label: e.target.value })} />
              {q.options.length > 2 && <button type="button" className="sd-x" aria-label={`Retirer le choix ${i + 1}`} onClick={() => drop(i)}>×</button>}
            </div>
          ))}
          <button type="button" className="btn ghost sm" onClick={() => onChange({ options: [...q.options, option()] })}>Ajouter un choix</button>
        </>
      )}
      {q.kind === "date" && (
        <>
          {q.options.map((o, i) => (
            <div key={i} className="sd-row sd-slot">
              <input type="date" value={o.date} aria-label={`Date du créneau ${i + 1}`} onChange={(e) => setOption(i, { date: e.target.value })} />
              <input inputMode="numeric" value={o.start} maxLength={5} placeholder="Début" aria-label="Heure de début, facultative" onChange={(e) => setOption(i, { start: maskTime(e.target.value) })} />
              <input inputMode="numeric" value={o.end} maxLength={5} placeholder="Fin" aria-label="Heure de fin, facultative" onChange={(e) => setOption(i, { end: maskTime(e.target.value) })} />
              <button type="button" className="sd-x" aria-label={`Retirer le créneau ${i + 1}`} onClick={() => drop(i)}>×</button>
            </div>
          ))}
          <button type="button" className="btn ghost sm" onClick={() => onChange({ options: [...q.options, option({ ...q.options[q.options.length - 1] })] })}>Ajouter un créneau</button>
          <p className="muted small">{q.options.length ? "Chacun coche tous les créneaux qui lui vont. Les heures sont facultatives." : "Sans créneau, chacun donne la date de son choix."}</p>
        </>
      )}
      <label className="check"><input type="checkbox" checked={q.required} onChange={(e) => onChange({ required: e.target.checked })} /> Réponse obligatoire</label>
      <div className="sd-tools">
        {!first && <button type="button" className="link" onClick={() => onMove(-1)}>Monter</button>}
        {!last && <button type="button" className="link" onClick={() => onMove(1)}>Descendre</button>}
        {onRemove && <button type="button" className="link danger" onClick={onRemove}>Retirer la question</button>}
      </div>
    </section>
  );
}

/** Toute la rez, des prom's (deux cochées = une biprom's) ou des boquettes, comme « Publier pour ». */
function Targets({ choices, value, onChange }: { choices: SurveyChoices; value: string[]; onChange: (v: string[]) => void }) {
  const [q, setQ] = useState("");
  const kind = (k: string) => choices.channels.find((c) => c.key === k)?.kind ?? k;
  const toggle = (k: string) => onChange(value.includes(k) ? value.filter((x) => x !== k) : [...value.filter((x) => kind(x) === kind(k)), k]);
  const row = (key: string, label: string, mode?: string) => (
    <label key={key} className="check aud-row">
      <input type="checkbox" checked={value.includes(key)} onChange={() => toggle(key)} /><span>{label}</span>
      {mode === "propose" && <span className="aud-tag">à valider</span>}
    </label>
  );
  const group = (title: string, k: "proms" | "group") => {
    const found = choices.channels.filter((c) => c.kind === k && (matches(q, c.label) || value.includes(c.key)));
    found.sort((a, b) => Number(b.mine) - Number(a.mine));
    return found.length > 0 && <><p className="aud-h">{title}</p>{found.map((c) => row(c.key, c.label, c.mode))}</>;
  };
  return (
    <>
      <h2>Pour qui</h2>
      <SearchBox value={q} onChange={setQ} placeholder="Chercher une prom's ou une boquette" />
      <div className="aud-list card">
        {row(ALL, "Toute la rez", choices.everyone)}
        {group("Prom'ss", "proms")}
        {group("Boquettes", "group")}
      </div>
    </>
  );
}
