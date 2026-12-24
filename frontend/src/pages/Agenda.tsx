import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type Edt, type EventItem } from "../api";
import { BLOCK, DAY_END, DAY_START, eventClass, eventEnd, isAllDay, layoutDay } from "../agenda";
import { useMe } from "../auth";
import { useSwipe } from "../swipe";
import EventRow from "../components/EventRow";
import { EventForm } from "./Publish";
import { addDays, fmtTime, isoDate, mondayOf } from "../format";
import { useApi } from "../hooks";

const DAYS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"];
/** Légende : la rez, puis les cours par type (une couleur par famille). */
const LEGEND: [string, string][] = [
  ["kinapp", "Rez"], ["cm", "CM"], ["ed", "ED"], ["tp", "TP"], ["exam", "Contrôles"], ["autre", "Autres cours"],
];
const KIND_COLORS = new Set(["cm", "ed", "tp", "exam"]);
const SHOW_COURSES_KEY = "kinapp.agenda.cours";
const legendKey = (e: EventItem) =>
  e.source !== "ecole" ? "kinapp" : e.kind_class && KIND_COLORS.has(e.kind_class) ? e.kind_class : "autre";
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
  // ?d=AAAA-MM-JJ&e=<id> (accueil, infal'ss) : ouvre cette semaine, sur la fiche de l'événement.
  const [params, setParams] = useSearchParams();
  const [monday, setMonday] = useState(() => {
    const d = params.get("d");
    return mondayOf(d && /^\d{4}-\d{2}-\d{2}$/.test(d) ? new Date(`${d}T00:00`) : new Date());
  });
  const [selected, setSelected] = useState<EventItem | null>(null);
  const detail = useRef<HTMLDivElement>(null);
  // Sur mobile le détail est sous la grille : on le fait apparaître.
  useEffect(() => {
    if (selected) detail.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [selected]);
  const sunday = addDays(monday, 6);
  const isThisWeek = isoDate(monday) === isoDate(mondayOf(now));
  const range = `from=${isoDate(monday)}&to=${isoDate(sunday)}`;
  const { data: rez, error, loading: rezLoading, reload } = useApi<EventItem[]>(`events?${range}`);
  // Cours Lise : seulement si le PG a saisi son identifiant (une fois, dans son profil).
  const me = useMe();
  const edt = useApi<Edt>(me.lise_id ? `edt?${range}` : null);
  const [showCourses, setShowCourses] = useState(() => localStorage.getItem(SHOW_COURSES_KEY) !== "0");
  const toggleCourses = (on: boolean) => {
    setShowCourses(on);
    localStorage.setItem(SHOW_COURSES_KEY, on ? "1" : "0");
    setSelected(null);
  };
  const loading = rezLoading || (!!me.lise_id && showCourses && edt.loading);
  // Ajout d'un événement : le mode affiche samedi et dimanche, un toucher sur la grille fixe le début.
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState<string | undefined>();
  const form = useRef<HTMLDivElement>(null);
  const closeAdd = () => { setAdding(false); setDraft(undefined); };
  const pick = (e: React.MouseEvent<HTMLDivElement>, day: Date) => {
    if (e.target !== e.currentTarget) return; // un toucher sur un événement l'ouvre, comme avant
    const r = e.currentTarget.getBoundingClientRect();
    const frac = Math.min(Math.max((e.clientY - r.top) / r.height, 0), 0.999);
    const min = Math.floor((DAY_START + frac * (DAY_END - DAY_START)) / 30) * 30;
    setDraft(`${isoDate(day)}T${String(Math.floor(min / 60)).padStart(2, "0")}:${String(min % 60).padStart(2, "0")}`);
    setSelected(null);
    form.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  };
  const data = useMemo(
    () => [...(rez ?? []), ...(me.lise_id && showCourses ? edt.data?.events ?? [] : [])],
    [rez, edt.data, me.lise_id, showCourses],
  );

  const days = useMemo(
    () =>
      Array.from({ length: 7 }, (_, i) => {
        const day = addDays(monday, i);
        const next = addDays(day, 1);
        const evs = data.filter((e) => new Date(e.start) < next && eventEnd(e) > day);
        // Journée entière (vacances…) : pastille en haut du jour, pas un bloc de 8h à 23h.
        const allDay = evs.filter((e) => isAllDay(e, day));
        const timed = evs.filter((e) => !allDay.includes(e));
        return { day, key: isoDate(day), label: DAYS[i], allDay, slots: layoutDay(timed, day) };
      })
        // Samedi et dimanche seulement s'il s'y passe quelque chose : plus de place pour la semaine.
        .filter((d, i) => i < 5 || d.slots.length > 0 || d.allDay.length > 0 || adding),
    [data, monday, adding],
  );
  const wanted = params.get("e");
  useEffect(() => {
    const found = wanted && data.find((e) => String(e.id) === wanted);
    if (!found) return;
    setSelected(found);
    setParams({}, { replace: true });
  }, [wanted, data, setParams]);
  const hasAllDay = days.some((d) => d.allDay.length > 0);
  const shown = new Set<string>(data.map(legendKey));
  const today = isoDate(now);
  const nowMin = now.getHours() * 60 + now.getMinutes();

  const [dir, setDir] = useState<"next" | "prev" | null>(null);
  const move = (n: number) => {
    const target = n === 0 ? mondayOf(new Date()) : addDays(monday, 7 * n);
    setDir(target > monday ? "next" : target < monday ? "prev" : null);
    setMonday(target);
    setSelected(null);
  };
  // Balayer change de semaine seulement sur la bande du haut (semaine affichée + ligne des
  // jours, marquées `data-swipe="local"`) ; ailleurs dans l'agenda, on change d'onglet.
  const pageRef = useRef<HTMLDivElement>(null);
  useSwipe(pageRef, (d) => move(d), false, true);

  return (
    <div className="page agenda" ref={pageRef}>
      <div className="wk-titlebar">
        <h1>Agenda</h1>
        {!adding && (
          <button className="btn sm" onClick={() => { setAdding(true); setDraft(`${isoDate(now > monday && now < addDays(monday, 7) ? now : monday)}T${String(Math.min(Math.max(now.getHours() + 1, 8), 22)).padStart(2, "0")}:00`); }}>
            + Ajouter un événement
          </button>
        )}
      </div>
      <div className="week-head" data-swipe="local">
        <button className="week-go" onClick={() => move(-1)} aria-label="Semaine précédente">‹</button>
        <div className="week-title">
          <span className="month">{weekRange(monday, sunday)}</span>
          {!isThisWeek && (
            <button className="link" onClick={() => move(0)}>Revenir à cette semaine</button>
          )}
        </div>
        <button className="week-go" onClick={() => move(1)} aria-label="Semaine suivante">›</button>
      </div>
      {error && <p className="error">{error}</p>}
      <CoursesStatus edt={me.lise_id ? edt.data : null} liseId={me.lise_id} show={showCourses} onToggle={toggleCourses} />

      <div key={isoDate(monday)} className={`wk${hasAllDay ? " has-allday" : ""}${dir ? ` wk-anim from-${dir}` : ""}`} style={{ "--hours": HOURS, "--days": days.length } as CSSProperties} aria-busy={loading}>
        <div className="wk-corner" data-swipe="local" />
        {days.map(({ day, key, label }) => (
          <div key={key} className={`wk-day${key === today ? " today" : ""}`} data-swipe="local">
            <span>{label}</span>
            <b>{day.getDate()}</b>
          </div>
        ))}

        {hasAllDay && <>
          <div className="wk-allcorner" />
          {days.map(({ key, allDay, day }) => (
            <div key={key} className={`wk-allday${key === today ? " today" : ""}`}>
              {allDay.map((e) => (
                <button
                  key={e.id}
                  className={[eventClass(e, "wk-pill"), eventEnd(e) < now && "past", selected?.id === e.id && "sel"].filter(Boolean).join(" ")}
                  onClick={() => setSelected(selected?.id === e.id ? null : e)}
                  title={e.title}
                  aria-label={`${e.title}, toute la journée du ${day.getDate()}`}
                >
                  {e.title}
                </button>
              ))}
            </div>
          ))}
        </>}

        <div className="wk-hours" aria-hidden>
          {LABELS.map((m) => (
            <span key={m} style={{ top: pct(m - DAY_START) }}>{m / 60}h</span>
          ))}
        </div>
        {days.map(({ key, slots, day }) => (
          <div key={key} className={`wk-col${key === today ? " today" : ""}${adding ? " adding" : ""}`} onClick={adding ? (e) => pick(e, day) : undefined}>
            {adding && draft?.startsWith(key) && (() => {
              const m = Number(draft.slice(11, 13)) * 60 + Number(draft.slice(14, 16));
              return <div className="wk-draft" style={{ top: pct(m - DAY_START), height: pct(60) }} aria-hidden />;
            })()}
            {slots.map((s) => {
              const end = eventEnd(s.e);
              const past = end < now;
              const cls = [eventClass(s.e, "wk-ev"), past && "past", s.cutTop && "cut-top", s.cutBottom && "cut-bottom",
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
                  <span className="wk-time">{fmtTime(s.e.start)}{s.e.kind && ` ${s.e.kind}`}</span>
                  <span className="wk-title">{s.e.title}</span>
                  {s.e.details && <span className="wk-loc wk-details">{s.e.details.split("\n")[0]}</span>}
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

      {adding && (
        <div className="card wk-add" ref={form}>
          <p className="small muted">Touche la grille à l'endroit voulu pour fixer le début, puis complète.{!me.can_publish && " Cet événement sera visible par toi seul."}</p>
          <EventForm initial={null} defaultStart={draft} everyone={me.event_everyone_mode ?? null} audiences={me.event_audiences ?? []}
            onDone={() => { closeAdd(); reload(); }} onCancel={closeAdd} />
        </div>
      )}

      {shown.size > 1 && (
        <p className="wk-legend small muted">
          {LEGEND.filter(([k]) => shown.has(k)).map(([k, label]) => (
            <span key={k} className={`wl-${k}`}>{label}</span>
          ))}
        </p>
      )}

      {selected ? (
        <div className={`card wk-detail c-${legendKey(selected)}`} ref={detail}>
          <EventRow e={selected} />
          <button className="link" onClick={() => setSelected(null)}>Fermer</button>
          {selected.can_edit && selected.source === "kinapp" && typeof selected.id === "number" && (
            <button className="link danger" onClick={async () => {
              if (!window.confirm("Supprimer cet événement ?")) return;
              await api(`events/${selected.id}`, { method: "DELETE" });
              setSelected(null);
              reload();
            }}>Supprimer</button>
          )}
        </div>
      ) : (
        !loading && (
          <p className="muted small">
            {data.length ? "Touche un événement pour voir le détail." : "Rien de prévu cette semaine."}
          </p>
        )
      )}
    </div>
  );
}

/** Ligne d'état des cours Lise, au-dessus de la grille. */
function CoursesStatus({ edt, liseId, show, onToggle }: {
  edt: Edt | null; liseId: string; show: boolean; onToggle: (on: boolean) => void;
}) {
  if (!liseId) {
    return (
      <p className="muted small wk-status">
        Tes cours de l'école peuvent s'afficher ici : ajoute ton identifiant Lise dans ton <Link to="/profil#mes-cours">compte</Link>.
      </p>
    );
  }
  const when = edt?.updated_at
    ? new Date(edt.updated_at).toLocaleString("fr-FR", { weekday: "short", hour: "2-digit", minute: "2-digit" })
    : "";
  let note: ReactNode = null;
  if (show && edt) {
    if (edt.reason === "not_configured") note = "Les cours Lise ne sont pas encore branchés sur Kinapp.";
    else if (!edt.available) note = "Lise ne répond pas : tes cours ne peuvent pas s'afficher pour le moment.";
    else if (edt.stale) note = `Lise ne répond pas : cours tels qu'ils étaient ${when}.`;
    else if (!edt.has_courses)
      note = <>Aucun cours trouvé sur Lise pour l'identifiant {liseId}. Vérifie-le dans ton <Link to="/profil#mes-cours">compte</Link>.</>;
  }
  return (
    <div className="wk-status">
      <label className="check small">
        <input type="checkbox" checked={show} onChange={(e) => onToggle(e.target.checked)} />
        Afficher mes cours (Lise)
      </label>
      {note && <p className="muted small">{note}</p>}
    </div>
  );
}
