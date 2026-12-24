import { useState } from "react";
import type { PieSlice } from "../api";

const euros = (v: string | number) => Number(v).toLocaleString("fr-FR", { style: "currency", currency: "EUR" });
// Couleurs de la charte. Un lieu garde toujours la sienne ; « Autres » est gris.
const PLACES: [RegExp, string][] = [[/^k'?fet/i, "#ffcc33"], [/^c'?vis/i, "#ff6b6b"], [/cercle/i, "#6cc4ff"], [/guinche/i, "#a982ff"]];
const PALETTE = ["#ffcc33", "#6cc4ff", "#ff6b6b", "#4be39a", "#a982ff", "#ff9d5c"];
const OTHER = "#8fa3bd";

function colors(slices: PieSlice[]): string[] {
  const fixed = slices.map((s) => (s.label === "Autres" ? OTHER : PLACES.find(([re]) => re.test(s.label))?.[1]));
  const free = PALETTE.filter((c) => !fixed.includes(c));
  return fixed.map((c) => c ?? free.shift() ?? OTHER);
}

/** Au plus sept parts : les plus petites se regroupent dans « Autres ». */
function fold(slices: PieSlice[]): PieSlice[] {
  if (slices.length <= 7) return slices;
  const sorted = [...slices].sort((a, b) => Number(b.amount) - Number(a.amount));
  const rest = sorted.slice(6).reduce((t, s) => t + Number(s.amount), 0);
  return [...sorted.slice(0, 6).filter((s) => s.label !== "Autres"), { label: "Autres", amount: String(rest) }];
}

const at = (turn: number, r: number) => `${50 + r * Math.sin(turn * 2 * Math.PI)} ${50 - r * Math.cos(turn * 2 * Math.PI)}`;

/** Camembert : toucher une part (ou sa ligne) affiche son montant (Rézal, 2026-12-24). */
export default function Pie({ title, slices: all }: { title: string; slices: PieSlice[] }) {
  const slices = fold(all);
  const [picked, setPicked] = useState<number | null>(null);
  const total = slices.reduce((t, s) => t + Number(s.amount), 0);
  if (!total) return null;
  const color = colors(slices);
  const share = slices.map((s) => Number(s.amount) / total);
  const starts = share.map((_, i) => share.slice(0, i).reduce((a, b) => a + b, 0));
  const percent = (i: number) => `${Math.round(share[i] * 100)} %`;
  const pick = (i: number) => setPicked(picked === i ? null : i);
  const chosen = picked === null ? null : slices[picked];

  return (
    <section>
      <h3>{title}</h3>
      <div className="camembert">
        <svg viewBox="0 0 100 100" role="group" aria-label={title}>
          {slices.map((s, i) => {
            const common = {
              fill: color[i], stroke: "var(--card)", strokeWidth: 2.6, className: picked !== null && picked !== i ? "off" : undefined,
              onClick: () => pick(i), "aria-hidden": true,
            };
            return share[i] > 0.9995
              ? <circle key={s.label} cx="50" cy="50" r="50" {...common} />
              : <path key={s.label} d={`M50 50L${at(starts[i], 50)}A50 50 0 ${share[i] > 0.5 ? 1 : 0} 1 ${at(starts[i] + share[i], 50)}z`} {...common} />;
          })}
          {slices.map((s, i) => {
            if (share[i] < 0.08) return null;
            const [x, y] = share[i] > 0.9995 ? ["50", "50"] : at(starts[i] + share[i] / 2, 32).split(" ");
            return <text key={s.label} x={x} y={y} textAnchor="middle" dominantBaseline="central" aria-hidden="true">{percent(i)}</text>;
          })}
        </svg>
        <ul className="cam-legend">
          {slices.map((s, i) => (
            <li key={s.label}>
              <button type="button" aria-pressed={picked === i} onClick={() => pick(i)}>
                <span className="dot" style={{ background: color[i] }} />
                <span className="pie-label">{s.label}</span>
                <span className="muted">{percent(i)}</span>
              </button>
            </li>
          ))}
        </ul>
        {chosen
          ? <p className="cam-note" role="status" style={{ borderColor: color[picked!] }}><b>{chosen.label} : {euros(chosen.amount)}</b> <span className="muted">sur {euros(total)}</span></p>
          : <p className="small muted" style={{ flexBasis: "100%", margin: 0 }}>Touche une part pour voir le montant.</p>}
      </div>
    </section>
  );
}
