import { useMemo, useState } from "react";
import type { EventItem } from "../api";
import EventRow from "../components/EventRow";
import { addDays, isoDate, mondayOf } from "../format";
import { useApi } from "../hooks";

const DAYS = ["L", "M", "M", "J", "V", "S", "D"];

export default function Agenda() {
  const [monday, setMonday] = useState(() => mondayOf(new Date()));
  const [selected, setSelected] = useState<string | null>(null);
  const sunday = addDays(monday, 6);
  const isThisWeek = isoDate(monday) === isoDate(mondayOf(new Date()));
  // Cette semaine : on liste aussi la suite (4 semaines) ; sinon, la semaine choisie.
  const to = isThisWeek ? addDays(monday, 34) : sunday;
  const { data, error } = useApi<EventItem[]>(`events?from=${isoDate(monday)}&to=${isoDate(to)}`);

  const daysWithEvents = useMemo(() => new Set((data ?? []).map((e) => isoDate(new Date(e.start)))), [data]);
  const list = (data ?? []).filter((e) => !selected || isoDate(new Date(e.start)) === selected);
  const month = addDays(monday, 3).toLocaleDateString("fr-FR", { month: "long", year: "numeric" });
  const today = isoDate(new Date());

  const move = (n: number) => {
    setMonday(addDays(monday, 7 * n));
    setSelected(null);
  };

  return (
    <div className="page">
      <h1>Agenda</h1>
      <div className="week-head">
        <button className="btn ghost sm" onClick={() => move(-1)} aria-label="Semaine précédente">‹</button>
        <span className="month">{month}</span>
        <button className="btn ghost sm" onClick={() => move(1)} aria-label="Semaine suivante">›</button>
      </div>
      <div className="days">
        {DAYS.map((d, i) => <span key={i} className="muted small">{d}</span>)}
        {Array.from({ length: 7 }, (_, i) => {
          const day = addDays(monday, i);
          const key = isoDate(day);
          const cls = ["day", daysWithEvents.has(key) && "has", key === today && "today", key === selected && "sel"]
            .filter(Boolean).join(" ");
          return (
            <button key={key} className={cls} onClick={() => setSelected(selected === key ? null : key)}>
              {day.getDate()}
            </button>
          );
        })}
      </div>
      {error && <p className="error">{error}</p>}
      <div className="card">
        {list.length === 0 ? <p className="muted">Aucun événement.</p> : list.map((e) => <EventRow key={e.id} e={e} />)}
      </div>
    </div>
  );
}
