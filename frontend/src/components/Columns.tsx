import { useState } from "react";

const W = 340, H = 170, LEFT = 38, TOP = 8, BASE = 148;

/** Pas de graduation rond (1, 2, 5 × 10ⁿ) pour 3 ou 4 traits. */
function step(max: number): number {
  const raw = max / 3;
  const p = 10 ** Math.floor(Math.log10(raw));
  return Math.max(1, ([1, 2, 5, 10].find((k) => k * p >= raw) ?? 10) * p);
}

/** Histogramme (mois, jours, heures) : graduations à gauche, moyenne en pointillés si demandée.
 *  Toucher ou survoler une colonne écrit sa valeur dessous. */
export default function Columns({ values, labels, describe, unit = "", average, label }: {
  values: number[]; labels: string[]; describe: (i: number) => string; unit?: string; average?: string; label: string;
}) {
  const [picked, setPicked] = useState<number | null>(null);
  const max = Math.max(...values, 0);
  if (!max) return <p className="muted small">Rien sur la période.</p>;
  const tick = step(max);
  const top = Math.ceil(max / tick) * tick;
  const y = (v: number) => BASE - (v / top) * (BASE - TOP);
  const slot = (W - LEFT) / values.length;
  const bar = slot > 14 ? slot - 7 : Math.max(2, slot - 2);
  const mean = values.reduce((a, b) => a + b, 0) / values.length;
  const r = Math.min(4, bar / 2);

  return (
    <>
      <svg className="mois" viewBox={`0 0 ${W} ${H}`} role="group" aria-label={label} onMouseLeave={() => setPicked(null)}>
        {Array.from({ length: Math.round(top / tick) + 1 }, (_, i) => i * tick).map((v) => (
          <g key={v} aria-hidden="true">
            <line x1={LEFT} x2={W} y1={y(v)} y2={y(v)} stroke="var(--line)" />
            <text x={LEFT - 6} y={y(v) + 4} textAnchor="end">{v.toLocaleString("fr-FR")}{unit}</text>
          </g>
        ))}
        {values.map((v, i) => {
          const x = LEFT + i * slot + (slot - bar) / 2, h = Math.max(BASE - y(v), v ? 2 : 0), c = Math.min(r, h);
          return (
            <g key={i}>
              {h > 0 && <path fill="var(--acc)" opacity={picked === null || picked === i ? 1 : 0.45}
                d={`M${x} ${BASE}v${-(h - c)}q0 ${-c} ${c} ${-c}h${bar - 2 * c}q${c} 0 ${c} ${c}v${h - c}z`} />}
              {labels[i] && <text x={LEFT + (i + 0.5) * slot} y={H - 6} textAnchor="middle" aria-hidden="true">{labels[i]}</text>}
              <rect className="bar-hit" x={LEFT + i * slot} y={0} width={slot} height={H} role="img" aria-label={describe(i)}
                onMouseEnter={() => setPicked(i)} onClick={() => setPicked(i)} />
            </g>
          );
        })}
        {average && <line x1={LEFT} x2={W} y1={y(mean)} y2={y(mean)} stroke="var(--warn)" strokeWidth="1.5" strokeDasharray="5 4" pointerEvents="none" />}
      </svg>
      <p className="mois-note" role="status">
        {picked !== null ? <b>{describe(picked)}</b> : average ? <span className="muted"><i />{average}</span> : <span className="muted">Touche une colonne pour voir sa valeur.</span>}
      </p>
    </>
  );
}
