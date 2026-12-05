import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import type { EventItem } from "../api";
import { BLOCK, DAY_END, DAY_START, eventEnd, layoutDay } from "../agenda";
import EventRow from "../components/EventRow";
import { addDays, fmtTime, isoDate, mondayOf } from "../format";
import { useApi } from "../hooks";

const DAYS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"];
const SOURCES: Record<string, string> = { kinapp: "Rez", ecole: "École" };
const HOURS = (DAY_END - DAY_START) / 60;
const LABELS = Array.from({ length: Math.ceil((DAY_END - DAY_START) / BLOCK) }, (_, i) => DAY_START + i * BLOCK);

/** Minute courante, rafraîchie chaque minute pour la ligne « maintenant ». */
function useNow() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 60_000);
    return () => clearInterval(id);
  }, []);
  return now;
}

/** « 7 – 13 déc. 2026 » ou « 30 nov. – 6 déc. 2026 ». */
function weekRange(a: Date, b: Date) {
  const end = b.toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" });
  const start = a.getMonth() === b.getMonth() ? `${a.getDate()}` : a.toLocaleDateString("fr-FR", { day: "numeric", month: "short" });
  return `${start} – ${end}`;
}

const pct = (minutes: number) => `${(minutes / (DAY_END - DAY_START)) * 100}%`;

export default function Agenda() {
  const now = useNow();
  const [monday, setMonday] = useState(() => mondayOf(new Date()));
  const [selected, setSelected] = useState<EventItem | null>(null);
  const detail = useRef<HTMLDivElement>(null);
  // Sur mobile le détail est sous la grille : on le fait apparaître.
  useEffect(() => {
    if (selected) detail.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [selected]);
  const sunday = addDays(monday, 6);
  const isThisWeek = isoDate(monday) === isoDate(mondayOf(now));
  const { data, error, loading } = useApi<EventItem[]>(`events?from=${isoDate(monday)}&to=${isoDate(sunday)}`);

  const days = useMemo(
    () =>
      Array.from({ length: 7 }, (_, i) => {
        const day = addDays(monday, i);
        const next = addDays(day, 1);
        const evs = (data ?? []).filter((e) => new Date(e.start) < next && eventEnd(e) > day);
        return { day, key: isoDate(day), slots: layoutDay(evs, day) };
      }),
    [data, monday],
  );
  const sources = new Set((data ?? []).map((e) => e.source));
  const today = isoDate(now);
  const nowMin = now.getHours() * 60 + now.getMinutes();

  const move = (n: number) => {
    setMonday(n === 0 ? mondayOf(new Date()) : addDays(monday, 7 * n));
    setSelected(null);
  };

  return (
    <div className="page agenda">
      <h1>Agenda</h1>
      <div className="week-head">
        <button className="btn ghost sm" onClick={() => move(-1)} aria-label="Semaine précédente">‹</button>
        <div className="week-title">
          <span className="month">{weekRange(monday, sunday)}</span>
          {!isThisWeek && (
            <button className="link" onClick={() => move(0)}>Revenir à cette semaine</button>
          )}
        </div>
        <button className="btn ghost sm" onClick={() => move(1)} aria-label="Semaine suivante">›</button>
      </div>
      {error && <p className="error">{error}</p>}

      <div className="wk" style={{ "--hours": HOURS } as CSSProperties} aria-busy={loading}>
        <div className="wk-corner" />
        {days.map(({ day, key }, i) => (
          <div key={key} className={`wk-day${key === today ? " today" : ""}`}>
            <span>{DAYS[i]}</span>
            <b>{day.getDate()}</b>
          </div>
        ))}

        <div className="wk-hours" aria-hidden>
          {LABELS.map((m) => (
            <span key={m} style={{ top: pct(m - DAY_START) }}>{m / 60}h</span>
          ))}
        </div>
        {days.map(({ key, slots }) => (
          <div key={key} className={`wk-col${key === today ? " today" : ""}`}>
            {slots.map((s) => {
              const end = eventEnd(s.e);
              const past = end < now;
              const cls = ["wk-ev", `src-${s.e.source}`, past && "past", s.cutTop && "cut-top", s.cutBottom && "cut-bottom",
                selected?.id === s.e.id && "sel"].filter(Boolean).join(" ");
              return (
                <button
                  key={s.e.id}
                  className={cls}
                  style={{
                    top: pct(s.top),
                    height: pct(s.len),
                    left: `${(s.lane / s.lanes) * 100}%`,
                    width: `${100 / s.lanes}%`,
                  }}
                  onClick={() => setSelected(selected?.id === s.e.id ? null : s.e)}
                  aria-label={`${s.e.title}, ${fmtTime(s.e.start)}${s.e.end ? ` à ${fmtTime(s.e.end)}` : ""}${s.e.location ? `, ${s.e.location}` : ""}`}
                >
                  <span className="wk-time">{fmtTime(s.e.start)}</span>
                  <span className="wk-title">{s.e.title}</span>
                  {s.e.location && <span className="wk-loc">{s.e.location}</span>}
                </button>
              );
            })}
            {key === today && nowMin >= DAY_START && nowMin <= DAY_END && (
              <div className="wk-now" style={{ top: pct(nowMin - DAY_START) }} aria-hidden />
            )}
          </div>
        ))}
      </div>

      {sources.size > 1 && (
        <p className="wk-legend small muted">
          {[...sources].map((s) => (
            <span key={s} className={`src-${s}`}>{SOURCES[s] ?? s}</span>
          ))}
        </p>
      )}

      {selected ? (
        <div className="card wk-detail" ref={detail}>
          <EventRow e={selected} />
          <button className="link" onClick={() => setSelected(null)}>Fermer</button>
        </div>
      ) : (
        !loading && (
          <p className="muted small">
            {data?.length ? "Touche un événement pour voir le détail." : "Rien de prévu cette semaine."}
          </p>
        )
      )}
    </div>
  );
}
