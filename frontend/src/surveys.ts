import type { AdminPerson } from "./api";

export type QuestionKind = "single" | "multiple" | "text" | "rating" | "date";
/** Un choix, ou un créneau (`date`, et `start` / `end` au format HH:MM, vides si absents). */
export type SurveyOption = { id: number; label: string; date?: string; start?: string; end?: string };
export type SurveyQuestion = { id: number; kind: QuestionKind; title: string; required: boolean; options: SurveyOption[] };
/** Selon la question : id du choix ou note, ids des choix (créneaux : liste vide = aucun ne va), texte ou date. */
export type Answer = number | number[] | string;
export type Answers = Record<string, Answer>;

export type SurveyCard = {
  id: number; title: string; state: "published" | "pending" | "refused" | "closed"; closes_at: string; anonymous: boolean;
  author: string; everyone: boolean; audiences: { key: string; label: string; kind: "proms" | "group" }[];
  questions_count: number; answered: boolean; can_answer: boolean;
  /** « Admin du sondage » : l'auteur ou un PG qu'il a désigné. Seul à voir ce qui suit et les résultats. */
  is_manager: boolean; is_author: boolean; can_remove: boolean;
  /** Ce que je peux accepter ou refuser. */
  to_decide: ("publication" | "notification")[];
  responses: number | null; notify: "no" | "asked" | "accepted" | "refused" | null; notified: boolean | null; review_note: string;
};
export type SurveyList = { can_create: boolean; surveys: SurveyCard[] };
export type Survey = SurveyCard & {
  description: string; admins: { username: string; name: string }[]; questions: SurveyQuestion[]; answers: Answers;
};
export type SurveyChoices = {
  everyone: "publish" | "propose"; com_int: boolean;
  /** `mine` : j'en suis Zident. */
  channels: { key: string; label: string; kind: "proms" | "group"; mode: "publish" | "propose"; mine: boolean }[];
};
export type QuestionResult = {
  id: number; kind: QuestionKind; title: string; answered: number; mean: number | null;
  bars: { label: string; count: number; who: string[] }[]; texts: { text: string; who: string }[];
};
export type SurveyResults = { responses: number; questions: QuestionResult[]; who: AdminPerson[] };

export const KINDS: [QuestionKind, string][] = [
  ["single", "Choix unique"], ["multiple", "Choix multiples"], ["text", "Texte libre"], ["rating", "Note de 1 à 5"], ["date", "Date ou créneau"],
];
export const forWhom = (s: SurveyCard) => (s.everyone ? "toute la rez" : s.audiences.map((a) => a.label).join(", ") || "personne");
