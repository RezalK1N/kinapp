import type { Bool } from "../api";

/** Une boquette très foncée (D'ko, en noir) prend un contour clair pour rester visible. */
export const isDark = (color: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16));
  return 0.3 * r + 0.59 * g + 0.11 * b < 90;
};

/** Certification d'un bool'ss validé, à la couleur de la boquette. */
export function CertBadge({ color, size = 16 }: { color: string; size?: number }) {
  const dark = isDark(color);
  return (
    <svg className="cert" width={size} height={size} viewBox="-1 -1 26 26" fill="none" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path fill={color} stroke={dark ? "#fff" : "none"} strokeWidth="1.4"
        d="M12 1l2.6 2.3 3.4-.3.9 3.3 3 1.8-1.4 3.2 1.4 3.2-3 1.8-.9 3.3-3.4-.3L12 23l-2.6-2.3-3.4.3-.9-3.3-3-1.8 1.4-3.2-1.4-3.2 3-1.8.9-3.3 3.4.3z" />
      <path d="M7.5 12l3 3 6-6" stroke={dark ? "#fff" : "#081426"} strokeWidth="2.4" />
    </svg>
  );
}

/** « Trez · Elec », en pastille cerclée de la couleur de la boquette (blanc si elle est noire). */
export function RolePill({ b }: { b: Bool }) {
  return <span className="role-pill" style={{ borderColor: isDark(b.color) ? "#fff" : b.color }}>{b.name} · {b.boquette}</span>;
}
