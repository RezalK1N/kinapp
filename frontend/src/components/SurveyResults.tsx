import { useApi } from "../hooks";
import type { QuestionResult, Survey, SurveyResults } from "../surveys";
import { plural } from "../votes";

/** Résultats, pour les admins du sondage : une barre par choix, les noms dessous s'il n'est pas anonyme. */
export default function Results({ survey }: { survey: Survey }) {
  const { data, error } = useApi<SurveyResults>(`sondages/${survey.id}/resultats`);
  if (!data) return error ? <p className="error">{error}</p> : <p className="muted">Chargement…</p>;
  return (
    <>
      <div className="vt-count sd-count"><b>{data.responses}</b><span>{data.responses > 1 ? "réponses" : "réponse"}. {survey.anonymous
        ? "Sondage anonyme : les noms ne sont pas gardés avec les réponses." : "Seuls les admins de ce sondage voient cette page."}</span></div>
      {data.who.length > 0 && (
        <details className="sd-who">
          <summary>Qui a répondu</summary>
          {data.who.map((p) => <div key={p.username} className="vt-person"><span><b>{p.name}</b><span className="muted small">{p.sub}</span></span></div>)}
        </details>
      )}
      {data.responses > 0 && data.questions.map((q, i) => <Result key={q.id} q={q} n={i + 1} total={data.responses} />)}
    </>
  );
}

function Result({ q, n, total }: { q: QuestionResult; n: number; total: number }) {
  const top = Math.max(...q.bars.map((b) => b.count), 0);
  return (
    <section className="card sd-q">
      <h2>{n}. {q.title}<span className="muted small sd-hint">{plural(q.answered, "réponse")}{q.answered < total && ` sur ${total}`}</span></h2>
      {q.mean !== null && <p className="sd-mean"><b>{q.mean.toLocaleString("fr-FR")}</b> de moyenne sur 5</p>}
      {q.bars.map((b) => {
        const pct = q.answered ? Math.round((b.count / q.answered) * 100) : 0;
        return (
          <div key={b.label} className={`vt-bar${q.kind !== "rating" && b.count > 0 && b.count === top ? " first" : ""}`}>
            <div className="vt-bar-head"><b>{b.label}</b><span>{b.count} · {pct} %</span></div>
            <div className="vt-track"><span style={{ width: `${pct}%` }} /></div>
            {b.who.length > 0 && <details className="sd-names"><summary className="small">Voir qui</summary><p className="small">{b.who.join(", ")}</p></details>}
          </div>
        );
      })}
      {q.texts.map((t, i) => <blockquote key={i} className="sd-text">{t.text}{t.who && <span className="muted small">{t.who}</span>}</blockquote>)}
    </section>
  );
}
