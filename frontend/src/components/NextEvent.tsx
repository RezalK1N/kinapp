import { Link } from "react-router-dom";
import type { EventItem } from "../api";
import { eventLink } from "../agenda";
import { fmtTime } from "../format";

const part = (iso: string, o: Intl.DateTimeFormatOptions) => new Date(iso).toLocaleDateString("fr-FR", { ...o, timeZone: "Europe/Paris" });

/** Un événement à venir : date en gros, titre, heure et lieu. Mène à sa fiche dans l'agenda. */
export default function NextEvent({ e }: { e: EventItem }) {
  return (
    <Link to={eventLink(e)} className="proch">
      <span className="proch-date">
        <span>{part(e.start, { weekday: "short" })}</span>
        <b>{part(e.start, { day: "numeric" })}</b>
        <span>{part(e.start, { month: "short" })}</span>
      </span>
      <span>
        <span className="proch-t">{e.title}</span><br />
        <span className="small muted">{[fmtTime(e.start), e.location].filter(Boolean).join(" · ")}</span>
      </span>
    </Link>
  );
}
