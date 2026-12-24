import { useMemo, useState } from "react";
import { api, type EventItem, type Reviewable } from "../api";
import { eventEnd } from "../agenda";
import { fmtDay, fmtTime } from "../format";

/** Mes événements, à venir ou passés, à modifier ou supprimer. */
export default function MyEvents({ events, onEdit, onRemoved }: { events: EventItem[]; onEdit: (id: number) => void; onRemoved: () => void }) {
  const [when, setWhen] = useState<"next" | "past">("next");
  const mine = useMemo(() => {
    const now = Date.now();
    const past = (e: EventItem) => eventEnd(e).getTime() < now;
    return {
      next: events.filter((e) => !past(e)).sort((a, b) => a.start.localeCompare(b.start)),
      past: events.filter(past).sort((a, b) => b.start.localeCompare(a.start)),
    };
  }, [events]);
  const remove = async (e: EventItem) => {
    if (!window.confirm(`Supprimer « ${e.title} » ?`)) return;
    await api(`events/${e.id}`, { method: "DELETE" });
    onRemoved();
  };
  return (
    <>
      <div className="seg mine-when" role="tablist">
        <button role="tab" aria-selected={when === "next"} className={when === "next" ? "on" : ""} onClick={() => setWhen("next")}>À venir ({mine.next.length})</button>
        <button role="tab" aria-selected={when === "past"} className={when === "past" ? "on" : ""} onClick={() => setWhen("past")}>Passés ({mine.past.length})</button>
      </div>
      {mine[when].map((e) => (
        <div key={e.id} className="mine">
          <div>
            <b>{e.title}</b> <span className="muted small">{fmtDay(e.start)} {fmtTime(e.start)}</span>
            <span className="muted small">{e.only_author ? " · toi seul" : e.audiences?.length ? ` · pour ${e.audiences.map((a) => a.label).join(", ")}` : ""}</span>
            <Status p={e} />
          </div>
          <div className="mine-actions">
            <button className="link" onClick={() => onEdit(e.id as number)}>Modifier</button>
            <button className="link danger" onClick={() => remove(e)}>Supprimer</button>
          </div>
        </div>
      ))}
      {!mine[when].length && <p className="muted">{when === "next" ? "Aucun événement à venir." : "Aucun événement passé."}</p>}
    </>
  );
}

/** Où en est ma proposition. */
export function Status({ p }: { p: Reviewable }) {
  if (p.status === "pending") return <p className="pub-status pending">En attente de validation{p.pending_for?.length ? ` (${p.pending_for.join(", ")})` : ""}</p>;
  if (p.status === "refused") return <p className="pub-status refused">Refusée{p.review_note ? ` : « ${p.review_note} »` : ""}. Modifie-la pour la proposer de nouveau.</p>;
  return null;
}
