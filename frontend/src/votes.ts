import { useCallback, useEffect, useRef, useState } from "react";
import { api, type AdminPerson } from "./api";

export type MeetingState = "draft" | "live" | "ended";
export type Meeting = {
  id: number; title: string; state: MeetingState;
  /** Seuls les PG marqués présents votent. */
  secured: boolean;
  /** Un organisateur valide chaque arrivée, en plus du code. */
  door_check: boolean;
  doors_open: boolean; at: string;
};
export type MeetingList = { can_manage: boolean; meetings: (Meeting & { polls: number })[] };

export type OptionKind = "person" | "team" | "against";
export type VoteOption = { id: number; kind: OptionKind; label: string; details: string; votes?: number };
export type VotePoll = {
  id: number; title: string; association: string; state: "draft" | "open" | "review" | "closed" | "cancelled";
  max_choices: number; minutes: number; closes_at: string | null; published: boolean;
  /** Vide = tous les présents. */
  electorate: { key: string; label: string }[];
  options: VoteOption[];
  /** `electors` null : vote à distance ouvert à tous. */
  result: { electors: number | null; voters: number; ballots: number; blank: number; removed: number } | null;
};
/** Ce que voit un électeur. */
export type Room = Meeting & {
  now: string; entry: "none" | "waiting" | "in" | null; present: number; by_hand: number;
  /** `unlocked` : le code de ce vote a été tapé (toujours vrai à distance). */
  polls: (VotePoll & { voted: boolean; unlocked: boolean; why_not: string })[];
};
/** Ce que voit un organisateur. */
export type ManagedPoll = VotePoll & {
  /** Pendant le vote et jusqu'au dépouillement. null : nombre inconnu (vote à distance). */
  electors?: number | null;
  /** Qui a voté, jamais pour qui. `present` false : retiré des présents depuis. */
  voters: (AdminPerson & { present: boolean })[]; removed: number;
};
export type Attendee = AdminPerson & { present: boolean; by_hand: boolean; added_by: string; at: string };
export type Management = Meeting & {
  now: string; polls: ManagedPoll[]; attendances: Attendee[];
  channels: { key: string; label: string; kind: "proms" | "group" }[];
};
export type RoomCodes = {
  title: string; present: number; waiting: number; next_in: number;
  codes: { kind: "entry" | "vote"; title: string; code: string; voters: number | null }[];
};

/** Recharge une ressource toutes les `ms`, seulement quand la page est à l'écran. */
export function useLive<T>(path: string, ms: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const last = useRef(0); // une réponse en retard ne remplace pas une plus récente
  const reload = useCallback(async () => {
    const n = ++last.current;
    try {
      const d = await api<T>(path);
      if (n === last.current) { setData(d); setError(null); }
    } catch (e) {
      if (n === last.current) setError((e as Error).message);
    }
  }, [path]);
  useEffect(() => {
    reload();
    const tick = () => { if (document.visibilityState === "visible") reload(); };
    // Décalage au hasard : 200 téléphones ne demandent pas tous à la même seconde.
    const t = setInterval(tick, ms + Math.random() * ms * 0.2);
    document.addEventListener("visibilitychange", tick);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", tick); last.current++; };
  }, [reload, ms]);
  return { data, error, reload };
}

/** Secondes restantes, à l'heure du serveur (l'horloge du téléphone peut être fausse). */
export function useCountdown(closesAt: string | null, serverNow: string): number {
  const offset = useRef(0);
  const [, tick] = useState(0);
  useEffect(() => { offset.current = new Date(serverNow).getTime() - Date.now(); tick((n) => n + 1); }, [serverNow]);
  useEffect(() => {
    const t = setInterval(() => tick((n) => n + 1), 500);
    return () => clearInterval(t);
  }, []);
  if (!closesAt) return 0;
  return Math.max(0, Math.ceil((new Date(closesAt).getTime() - Date.now() - offset.current) / 1000));
}

export function fmtLeft(s: number): string {
  if (s >= 86400) return `${Math.floor(s / 86400)} j ${Math.floor((s % 86400) / 3600)} h`;
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h ? `${h} h ${String(m).padStart(2, "0")}` : `${m}:${String(s % 60).padStart(2, "0")}`;
}
export const fmtMinutes = (m: number) =>
  m % 1440 === 0 ? `${m / 1440} jour${m > 1440 ? "s" : ""}` : m % 60 === 0 ? `${m / 60} h` : `${m} min`;
export const plural = (n: number, word: string) => `${n} ${word}${n > 1 ? "s" : ""}`;
