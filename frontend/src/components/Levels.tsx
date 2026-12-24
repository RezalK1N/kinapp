import type { AdminLevel } from "../api";

const LEVELS = ["Rien", "Proposer", "Publier", "Valider"] as const;

/** Rien · Proposer · Publier · Valider. */
export default function Levels({ name, caption, value, max = 3, disabled, onSet }: {
  name: string; caption?: string; value: number; max?: number; disabled?: boolean; onSet: (v: AdminLevel) => void;
}) {
  return (
    <div className="ad-level-line">
      {caption && <span className="muted small">{caption}</span>}
      <div className="ad-level" role="group" aria-label={name}>
        {LEVELS.slice(0, max + 1).map((l, i) => (
          <button key={l} type="button" data-level={i} aria-pressed={value === i} disabled={disabled} onClick={() => onSet(i as AdminLevel)}>{l}</button>
        ))}
      </div>
    </div>
  );
}
