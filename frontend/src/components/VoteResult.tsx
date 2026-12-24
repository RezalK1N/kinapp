import type { VotePoll } from "../votes";
import { plural } from "../votes";

/** Résultat d'un vote dépouillé : une barre par choix, du plus au moins de voix. */
export default function VoteResult({ poll }: { poll: VotePoll }) {
  const r = poll.result;
  if (!r) return null;
  const rows = [...poll.options].sort((a, b) => (b.votes ?? 0) - (a.votes ?? 0));
  const cast = r.ballots - r.blank; // bulletins exprimés
  const top = rows[0]?.votes ?? 0;
  const tie = poll.max_choices === 1 && top > 0 && rows.filter((o) => o.votes === top).length > 1;
  return (
    <div className="vt-result">
      {rows.map((o) => {
        const pct = cast ? Math.round(((o.votes ?? 0) / cast) * 1000) / 10 : 0;
        const first = poll.max_choices === 1 && !tie && top > 0 && o.votes === top;
        return (
          <div key={o.id} className={`vt-bar${first ? " first" : ""}`}>
            <div className="vt-bar-head"><b>{o.label}</b><span>{o.votes ?? 0} voix · {pct.toLocaleString("fr-FR")} %</span></div>
            <div className="vt-track"><span style={{ width: `${pct}%` }} /></div>
          </div>
        );
      })}
      {tie && <p className="vt-tie">Égalité en tête.</p>}
      <p className="muted small">
        {r.electors !== null && `${plural(r.electors, "inscrit")}, `}{plural(r.voters, "votant")}
        {r.electors ? ` (${Math.round((r.voters / r.electors) * 100)} %)` : ""}, {r.blank} {r.blank > 1 ? "blancs" : "blanc"}.
        {r.removed > 0 && ` ${plural(r.removed, "vote")} ${r.removed > 1 ? "retirés" : "retiré"} pour absence avant le dépouillement.`}
        {" "}Pourcentages sur les votes exprimés, sans les blancs.
      </p>
      {r.ballots !== r.voters && <p className="error small">Anomalie : {r.voters} votants mais {r.ballots} bulletins. Préviens le Rézal avant d'annoncer ce résultat.</p>}
    </div>
  );
}
