import type { EventItem } from "./api";
import { isoDate } from "./format";

/** Plage affichée par la vue semaine, en minutes depuis minuit. */
export const DAY_START = 8 * 60;
export const DAY_END = 23 * 60;
/** Un repère tous les deux heures, comme un agenda scolaire. */
export const BLOCK = 2 * 60;
/** Durée prise pour un événement sans fin. */
const DEFAULT_LEN = 60;
/** Hauteur minimale d'un créneau, pour que le titre reste lisible. */
const MIN_LEN = 30;

export type Slot = {
  e: EventItem;
  top: number; // minutes depuis DAY_START
  len: number; // minutes
  lane: number;
  lanes: number;
  cutTop: boolean; // commence avant le créneau visible
  cutBottom: boolean; // finit après
};

const at = (day: Date, minutes: number) =>
  new Date(day.getFullYear(), day.getMonth(), day.getDate(), 0, minutes);

const sameDay = (a: Date, b: Date) =>
  a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

export const eventEnd = (e: EventItem) =>
  e.end ? new Date(e.end) : new Date(new Date(e.start).getTime() + DEFAULT_LEN * 60_000);

/**
 * « Journée entière » ce jour-là : l'événement couvre toute la plage visible (8h-23h),
 * comme des vacances Lise ou un week-end d'inté. Il s'affiche alors en pastille en haut
 * de la journée au lieu de remplir la colonne.
 */
export function isAllDay(e: EventItem, day: Date): boolean {
  return new Date(e.start).getTime() <= at(day, DAY_START).getTime() && eventEnd(e).getTime() >= at(day, DAY_END).getTime();
}

/**
 * Place les événements d'un jour dans la grille : on coupe à 8h et 23h, un
 * événement entièrement hors plage reste visible au bord le jour où il commence,
 * et les événements qui se chevauchent se partagent la largeur de la colonne.
 */
export function layoutDay(events: EventItem[], day: Date): Slot[] {
  const lo = at(day, DAY_START).getTime();
  const hi = at(day, DAY_END).getTime();
  const slots: Slot[] = [];

  for (const e of events) {
    const s = new Date(e.start).getTime();
    const en = eventEnd(e).getTime();
    let top = (Math.max(s, lo) - lo) / 60_000;
    let bottom = (Math.min(en, hi) - lo) / 60_000;
    if (bottom <= top) {
      // Rien dans la plage visible : on ne le montre que le jour où il commence.
      if (!sameDay(new Date(e.start), day)) continue;
      top = s < lo ? 0 : DAY_END - DAY_START - MIN_LEN;
      bottom = top + MIN_LEN;
    }
    if (bottom - top < MIN_LEN) {
      bottom = top + MIN_LEN;
      if (bottom > DAY_END - DAY_START) {
        bottom = DAY_END - DAY_START;
        top = bottom - MIN_LEN;
      }
    }
    slots.push({ e, top, len: bottom - top, lane: 0, lanes: 1, cutTop: s < lo, cutBottom: en > hi });
  }

  // Colonnes côte à côte pour les chevauchements, groupe par groupe.
  slots.sort((a, b) => a.top - b.top || b.len - a.len);
  let group: Slot[] = [];
  let laneEnds: number[] = [];
  let groupEnd = -1;
  const flush = () => {
    for (const sl of group) sl.lanes = laneEnds.length;
    group = [];
    laneEnds = [];
  };
  for (const sl of slots) {
    if (sl.top >= groupEnd) flush();
    let lane = laneEnds.findIndex((end) => end <= sl.top);
    if (lane === -1) lane = laneEnds.push(0) - 1;
    laneEnds[lane] = sl.top + sl.len;
    sl.lane = lane;
    group.push(sl);
    groupEnd = Math.max(groupEnd, sl.top + sl.len);
  }
  flush();
  return slots;
}

/** Classes de couleur d'un événement (`wk-ev`, `wk-pill`) : la rez, ou le type de cours. */
export const eventClass = (e: EventItem, base: string) =>
  [base, `src-${e.source}`, e.kind_class && `kind-${e.kind_class}`].filter(Boolean).join(" ");

/** Ouvre l'agenda à la bonne semaine, sur la fiche de cet événement. */
export const eventLink = (e: EventItem, day = isoDate(new Date(e.start))) => `/agenda?d=${day}&e=${encodeURIComponent(e.id)}`;

/** Familles de la légende, chacune avec sa couleur : la rez, puis les cours par type. */
export const LEGEND: [string, string][] = [
  ["kinapp", "Événement rez"], ["cm", "CM"], ["ed", "ED"], ["tp", "TP"], ["exam", "Merdoy'ss"], ["autre", "Autres cours"],
];
export const COURSES = LEGEND.map(([k]) => k).slice(1);
export const legendKey = (e: EventItem) =>
  e.source !== "ecole" ? "kinapp" : e.kind_class && COURSES.includes(e.kind_class) ? e.kind_class : "autre";
