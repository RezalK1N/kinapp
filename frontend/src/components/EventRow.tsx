import type { EventItem } from "../api";
import { fmtDay, fmtTime } from "../format";

export default function EventRow({ e }: { e: EventItem }) {
  return (
    <div className="ev">
      <b>{fmtTime(e.start)}</b>
      <div>
        <div className="ev-title">{e.title}</div>
        <div className="muted small">
          {fmtDay(e.start)}
          {e.end && ` · jusqu'à ${fmtTime(e.end)}`}
          {e.location && ` · ${e.location}`}
        </div>
        {e.description && <p className="ev-desc">{e.description}</p>}
        {e.only_author && <p className="info-for muted small">Visible par toi seul</p>}
        {!!e.audiences?.length && <p className="info-for muted small">Pour : {e.audiences.map((a) => a.label).join(", ")}</p>}
      </div>
    </div>
  );
}
