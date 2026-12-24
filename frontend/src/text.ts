/** Sans accents, casse, apostrophes ni tirets : « elec » trouve « Élec », « cvis » trouve « C'vis ». */
export const norm = (s: string) => s.normalize("NFD").replace(/[\p{Diacritic}'’-]/gu, "").toLowerCase();

/** Tous les mots cherchés sont quelque part dans ces textes (rien de cherché : toujours vrai). */
export function matches(q: string, ...texts: (string | null | undefined)[]): boolean {
  const hay = norm(texts.filter(Boolean).join(" "));
  return norm(q).split(/\s+/).every((w) => hay.includes(w));
}
