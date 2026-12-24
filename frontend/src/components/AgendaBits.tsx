import { useState } from "react";
import type { EventItem } from "../api";
import { COURSES, LEGEND, legendKey } from "../agenda";
import { fmtTime } from "../format";

const HIDDEN_KEY = "kinapp.agenda.masques"; // familles décochées, retenues sur l'appareil
const OLD_KEY = "kinapp.agenda.cours"; // ancienne case unique : « 0 » = cours masqués

/** Familles d'événements masquées dans l'agenda et sur l'accueil. */
export function useHiddenKinds() {
  const [hidden, setHidden] = useState<string[]>(() => {
    const saved = localStorage.getItem(HIDDEN_KEY);
    if (saved !== null) return saved.split(",").filter(Boolean);
    return localStorage.getItem(OLD_KEY) === "0" ? COURSES : [];
  });
  const save = (keys: string[]) => {
    setHidden(keys);
    localStorage.setItem(HIDDEN_KEY, keys.join(","));
  };
  return {
    hidden,
    toggle: (key: string) => save(hidden.includes(key) ? hidden.filter((k) => k !== key) : [...hidden, key]),
    /** « Afficher mes cours (Lise) » : toutes les familles de cours d'un coup. */
    showCourses: (on: boolean) => save([...hidden.filter((k) => !COURSES.includes(k)), ...(on ? [] : COURSES)]),
    visible: (e: EventItem) => !hidden.includes(legendKey(e)),
  };
}

/** La légende des couleurs ; décocher une famille la masque. */
export function Legend({ kinds, courses }: { kinds: ReturnType<typeof useHiddenKinds>; courses: boolean }) {
  return (
    <div className="legende" role="group" aria-label="Afficher">
      {LEGEND.filter(([k]) => courses || !COURSES.includes(k)).map(([k, label]) => (
        <label key={k} className={`check wl-${k}`}>
          <input type="checkbox" checked={!kinds.hidden.includes(k)} onChange={() => kinds.toggle(k)} />{label}
        </label>
      ))}
    </div>
  );
}

/** Texte d'un créneau. La rez : heure, lieu, titre. Un cours : heure et type, matière, salle. */
export function SlotText({ e, end }: { e: EventItem; end?: boolean }) {
  const rez = e.source !== "ecole";
  return (
    <>
      <span className="wk-l1">
        <span className="wk-time">{fmtTime(e.start)}{end && e.end ? ` – ${fmtTime(e.end)}` : ""}</span>
        {(rez ? e.location : e.kind) && <span className="wk-lieu">{rez ? e.location : e.kind}</span>}
      </span>
      <span className="wk-title">{e.title}</span>
      {e.details && <span className="wk-loc wk-details">{e.details.split("\n")[0]}</span>}
      {!rez && e.location && <span className="wk-loc">{e.location}</span>}
    </>
  );
}
