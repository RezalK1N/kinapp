import { useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import QuestionField from "../components/SurveyQuestion";
import Results from "../components/SurveyResults";
import { fmtDay, fmtTime } from "../format";
import { useApi } from "../hooks";
import { forWhom, type Answer, type Answers, type Survey, type SurveyCard, type SurveyList } from "../surveys";
import { plural } from "../votes";

const closing = (s: SurveyCard) => `${fmtDay(s.closes_at)} à ${fmtTime(s.closes_at)}`;
const STATE = { published: "En ligne", pending: "En attente de validation", refused: "Refusé", closed: "Terminé" };

/** Les sondages : à valider, à remplir, déjà remplis, et ceux dont je suis admin. */
export default function Surveys() {
  const { data, error } = useApi<SurveyList>("sondages");
  const all = data?.surveys ?? [];
  const group = (title: string, rows: SurveyCard[], note: (s: SurveyCard) => ReactNode) => rows.length > 0 && (
    <>
      <h2>{title}</h2>
      <div className="sd-list">
        {rows.map((s) => (
          <Link key={s.id} to={`/sondages/${s.id}`} className="vt-meeting">
            <span><b>{s.title}</b><span className="muted small">{note(s)}</span></span><span aria-hidden>›</span>
          </Link>
        ))}
      </div>
    </>
  );
  const open = all.filter((s) => s.can_answer);
  const until = (s: SurveyCard) => `${s.author}, pour ${forWhom(s)}. Jusqu'au ${closing(s)}`;
  return (
    <div className="page narrow">
      <h1>Sondages</h1>
      {error && <p className="error">{error}</p>}
      {data?.can_create && <Link className="btn" to="/sondages/nouveau">Créer un sondage</Link>}
      {group("À valider", all.filter((s) => s.to_decide.length > 0), (s) => `${s.author}, pour ${forWhom(s)}`)}
      {group("À remplir", open.filter((s) => !s.answered), until)}
      {group("Déjà remplis", open.filter((s) => s.answered), (s) => `Modifiable jusqu'au ${closing(s)}`)}
      {group("Mes sondages", all.filter((s) => s.is_manager), (s) => `${STATE[s.state]}, ${plural(s.responses ?? 0, "réponse")}`)}
      {data && !all.length && <p className="muted">Aucun sondage pour l'instant. Quand il y en a un pour toi, il apparaît ici et sur l'accueil.</p>}
    </div>
  );
}

/** Un sondage : y répondre et, pour ses admins, le suivre. */
export function SurveyPage() {
  const { id } = useParams();
  const { data: s, error, reload } = useApi<Survey>(`sondages/${id}`);
  const [tab, setTab] = useState<"questions" | "resultats" | null>(null);
  if (error || !s || s.id !== Number(id)) {
    return <div className="page narrow">{error ? <><p className="error">{error}</p><Link className="lien" to="/sondages">Tous les sondages ›</Link></> : <p className="muted">Chargement…</p>}</div>;
  }
  const shown = tab ?? (s.is_manager && (s.answered || !s.can_answer) && !!s.responses ? "resultats" : "questions");
  return (
    <div className="page narrow no-swipe">
      <Link to="/sondages" className="lien small">‹ Tous les sondages</Link>
      <h1 className="sd-title">{s.title}</h1>
      <p className="muted small">
        Par {s.author || "un ancien PG"}, pour {forWhom(s)}. {s.state === "closed" ? "Terminé le" : "Ouvert jusqu'au"} {closing(s)}.
      </p>
      {s.to_decide.length > 0 && <Decide s={s} />}
      {s.is_manager && <Manage s={s} onChange={reload} />}
      {!s.is_manager && s.can_remove && <Remove s={s} label="Retirer ce sondage" />}
      {s.is_manager && (
        <div className="onglets" role="tablist">
          <button type="button" role="tab" aria-selected={shown === "questions"} onClick={() => setTab("questions")}>Questions</button>
          <button type="button" role="tab" aria-selected={shown === "resultats"} onClick={() => setTab("resultats")}>Résultats ({s.responses})</button>
        </div>
      )}
      {shown === "resultats" ? <Results survey={s} /> : (
        <>
          {s.description && <p className="sd-desc">{s.description}</p>}
          <AnswerForm key={s.id} s={s} onSent={() => { setTab("questions"); reload(); }} />
        </>
      )}
    </div>
  );
}

/** Qui verra ma réponse, dit avant de répondre. */
function Privacy({ s }: { s: Survey }) {
  const names = [s.author, ...s.admins.map((a) => a.name)].filter(Boolean);
  const readers = names.length > 1 ? `${names.slice(0, -1).join(", ")} et ${names[names.length - 1]}` : names[0] ?? "Les admins du sondage";
  const verb = names.length === 1 ? "verra" : "verront";
  return (
    <p className="sd-privacy small">
      {s.anonymous
        ? <><b>Anonyme.</b> {readers} {verb} les réponses, sans savoir de qui elles viennent.</>
        : <><b>Avec ton nom.</b> {readers} {verb} ta réponse et ton nom.</>}
    </p>
  );
}

function AnswerForm({ s, onSent }: { s: Survey; onSent: () => void }) {
  const [answers, setAnswers] = useState<Answers>(s.answers);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const set = (id: number, value: Answer | null) => {
    setSent(false);
    setAnswers((a) => {
      const next = { ...a };
      if (value === null) delete next[id];
      else next[id] = value;
      return next;
    });
  };
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await api(`sondages/${s.id}/reponse`, { method: "PUT", json: { answers } });
      setSent(true);
      onSent();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const readOnly = !s.can_answer;
  return (
    <form className="sd-form" onSubmit={submit}>
      {s.state === "closed" && !s.is_manager && <p>Ce sondage est terminé, on ne peut plus y répondre.</p>}
      {!readOnly && <Privacy s={s} />}
      {(!readOnly || s.is_manager || s.to_decide.length > 0) && (
        <fieldset disabled={readOnly || busy}>
          {s.questions.map((q, i) => <QuestionField key={q.id} q={q} n={i + 1} value={answers[q.id]} onChange={(v) => set(q.id, v)} />)}
        </fieldset>
      )}
      {!readOnly && (
        <div className="sd-send">
          {error && <p className="error small" role="alert">{error}</p>}
          {sent && <p className="sd-sent" role="status">Réponse enregistrée. Tu peux la changer jusqu'au {closing(s)}.</p>}
          <button className="btn" disabled={busy}>{busy ? "Envoi…" : s.answered ? "Modifier ma réponse" : "Envoyer ma réponse"}</button>
        </div>
      )}
    </form>
  );
}

/** Com int (publication et notification) ou le Zident de la boquette visée (publication). */
function Decide({ s }: { s: Survey }) {
  const navigate = useNavigate();
  const [refusing, setRefusing] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const push = s.to_decide.includes("notification");
  const publish = s.to_decide.includes("publication");
  async function decide(decision: "accept" | "silent" | "refuse") {
    setBusy(true);
    setError(null);
    try {
      await api(`sondages/${s.id}/valider`, { method: "POST", json: { decision, note } });
      navigate("/sondages");
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <section className="card sd-decide">
      <h2>À valider</h2>
      <p>
        {publish && push ? `${s.author} veut publier ce sondage pour ${forWhom(s)} et les prévenir par une notification.`
          : publish ? `${s.author} veut publier ce sondage pour ${forWhom(s)}.`
            : `Ce sondage est déjà en ligne. ${s.author} veut envoyer une notification à ces PG : ${forWhom(s)}.`}
      </p>
      {refusing && (
        <label>Motif (envoyé à l'auteur, facultatif)
          <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={377} />
        </label>
      )}
      {error && <p className="error small" role="alert">{error}</p>}
      <div className="ad-buttons">
        {refusing ? (
          <>
            <button type="button" className="btn danger" disabled={busy} onClick={() => decide("refuse")}>{publish ? "Refuser le sondage" : "Refuser la notification"}</button>
            <button type="button" className="btn ghost" disabled={busy} onClick={() => setRefusing(false)}>Annuler</button>
          </>
        ) : (
          <>
            <button type="button" className="btn" disabled={busy} onClick={() => decide("accept")}>{push ? "Accepter et notifier" : "Accepter"}</button>
            {publish && push && <button type="button" className="btn ghost" disabled={busy} onClick={() => decide("silent")}>Accepter sans notification</button>}
            <button type="button" className="btn ghost" disabled={busy} onClick={() => setRefusing(true)}>Refuser…</button>
          </>
        )}
      </div>
    </section>
  );
}

const NOTIFY = {
  no: null,
  asked: "La notification attend l'accord de Com int.",
  accepted: "Notification acceptée, envoyée à la mise en ligne.",
  refused: "Com int n'a pas accepté la notification.",
};

function Manage({ s, onChange }: { s: Survey; onChange: () => void }) {
  const [error, setError] = useState<string | null>(null);
  async function close() {
    if (!window.confirm("Clore maintenant ? Plus personne ne pourra répondre, et c'est définitif.")) return;
    try {
      await api(`sondages/${s.id}/clore`, { method: "POST" });
      onChange();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <section className="card sd-manage">
      <p><b>{STATE[s.state]}</b>
        {s.state === "pending" && ". Personne ne le voit avant l'accord de Com int, ou du Zident de la boquette visée."}
        {s.state === "refused" && ". Modifie-le pour le proposer de nouveau."}
      </p>
      {s.review_note && <p className="small">Motif : {s.review_note}</p>}
      {s.notify && NOTIFY[s.notify] && s.state !== "closed" && <p className="small muted">{s.notified ? "Notification envoyée." : NOTIFY[s.notify]}</p>}
      {error && <p className="error small" role="alert">{error}</p>}
      <div className="ad-buttons">
        {s.is_author && s.state !== "closed" && <Link className="btn ghost" to={`/sondages/${s.id}/modifier`}>Modifier</Link>}
        {s.state === "published" && <button type="button" className="btn ghost" onClick={close}>Clore maintenant</button>}
        {!!s.responses && <a className="btn ghost" href={`/api/sondages/${s.id}/export`} download>Exporter en CSV</a>}
        {s.is_author && <Remove s={s} label="Supprimer" />}
      </div>
    </section>
  );
}

function Remove({ s, label }: { s: Survey; label: string }) {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  async function remove() {
    if (!window.confirm(`${label} ? Les réponses sont effacées aussi.`)) return;
    try {
      await api(`sondages/${s.id}`, { method: "DELETE" });
      navigate("/sondages");
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return <><button type="button" className="link danger sd-remove" onClick={remove}>{label}</button>{error && <p className="error small">{error}</p>}</>;
}
