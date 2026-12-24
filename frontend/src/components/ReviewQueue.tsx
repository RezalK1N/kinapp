import { useState } from "react";
import { api, type EventItem, type News } from "../api";
import { fmtDay, fmtTime } from "../format";
import { useApi } from "../hooks";
import DocLink from "./DocLink";

/** Propositions à valider (droit « valider » sur leurs canaux : Com int, admins, Zident pour son association). */
export default function ReviewQueue({ onChange, folded }: {
  onChange: () => void;
  /** En tête de la bulle de publication : repliée, et absente s'il n'y a rien à valider. */
  folded?: { open: boolean };
}) {
  const news = useApi<News[]>("news?review=1");
  const events = useApi<EventItem[]>("events?review=1");
  const items = [
    ...(news.data ?? []).map((n) => ({ kind: "news" as const, item: n as News | EventItem })),
    ...(events.data ?? []).map((e) => ({ kind: "events" as const, item: e as News | EventItem })),
  ];
  if (!news.data && !events.data) return null;
  const decided = () => { news.reload(); events.reload(); onChange(); };
  if (folded) {
    if (!items.length) return null;
    return (
      <details id="a-valider" className="a-valider" open={folded.open || undefined}>
        <summary>À valider <span className="count">{items.length}</span></summary>
        {items.map(({ kind, item }) => <ReviewItem key={`${kind}${item.id}`} kind={kind} item={item} onDone={decided} />)}
      </details>
    );
  }
  return (
    <section id="a-valider" className="card review-queue">
      <h2 className="h-small">À valider {items.length > 0 && <span className="count">{items.length}</span>}</h2>
      {items.length === 0 && <p className="muted small">Aucune proposition en attente.</p>}
      {items.map(({ kind, item }) => <ReviewItem key={`${kind}${item.id}`} kind={kind} item={item} onDone={decided} />)}
    </section>
  );
}

function ReviewItem({ kind, item, onDone }: { kind: "news" | "events"; item: News | EventItem; onDone: () => void }) {
  const [refusing, setRefusing] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const text = "body" in item ? item.body : item.description;

  async function decide(decision: "accept" | "refuse") {
    setBusy(true);
    setError(null);
    try {
      await api(`${kind}/${item.id}/review`, { method: "POST", json: { decision, note } });
      onDone();
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <article className="review-item">
      <p className="review-who">
        <b>{item.requested_by || item.author?.line || "Quelqu'un"}</b> propose {kind === "news" ? "une info" : "un événement"}
        {item.pending_for?.length ? ` pour ${item.pending_for.join(", ")}` : ""}
      </p>
      {item.requested_by && item.author?.line && <p className="small muted">{item.author.line}</p>}
      <h3 className="info-obj">[{item.title}]</h3>
      {"start" in item && <p className="small">{fmtDay(item.start)} {fmtTime(item.start)}{item.location ? ` · ${item.location}` : ""}</p>}
      {text && <p className="review-text">{text}</p>}
      {"images" in item && item.images?.length > 0 && <p className="muted small">{item.images.length} photo{item.images.length > 1 ? "s" : ""}</p>}
      {"documents" in item && item.documents.map((d) => <DocLink key={d.id} d={d} />)}
      {refusing && (
        <label>Motif (envoyé à l'auteur, optionnel)
          <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={377} placeholder="Trop long, mauvaise prom's…" />
        </label>
      )}
      {error && <p className="error small">{error}</p>}
      <div className="row">
        {!refusing && <button className="btn sm" disabled={busy} onClick={() => decide("accept")}>Accepter</button>}
        {refusing
          ? <>
              <button className="btn sm danger" disabled={busy} onClick={() => decide("refuse")}>Refuser</button>
              <button className="btn sm ghost" disabled={busy} onClick={() => setRefusing(false)}>Annuler</button>
            </>
          : <button className="btn sm ghost" disabled={busy} onClick={() => setRefusing(true)}>Refuser…</button>}
      </div>
    </article>
  );
}
