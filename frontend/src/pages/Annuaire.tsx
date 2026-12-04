import { useMemo, useState } from "react";
import type { DirectoryEntry } from "../api";
import Icon from "../components/Icon";
import { useApi } from "../hooks";

const LIMIT = 177; // ~1000 PGs : on n'affiche que le début tant qu'on ne cherche pas

// Sans accents ni majuscules, pour que « lea » trouve « Léa ».
const norm = (s: string) => s.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

export default function Annuaire() {
  const { data, error, loading } = useApi<DirectoryEntry[]>("annuaire");
  const [q, setQ] = useState("");

  const index = useMemo(
    () => (data ?? []).map((e) => ({
      e,
      text: norm([e.bucque, e.fams, e.proms, e.first_name, e.last_name, e.chambre, e.username, `${e.fams}${e.proms}`].join(" ")),
    })),
    [data],
  );
  const words = norm(q).split(/\s+/).filter(Boolean);
  const list = words.length ? index.filter(({ text }) => words.every((w) => text.includes(w))).map(({ e }) => e) : data ?? [];

  return (
    <div className="page narrow">
      <h1>Annuaire</h1>
      <input className="search" type="search" placeholder="Bucque, fam's, nom, chambre…" value={q}
        onChange={(e) => setQ(e.target.value)} autoFocus aria-label="Rechercher un PG" />
      {error && <p className="error">{error}</p>}
      {!loading && !error && <p className="muted small">{list.length} PG{list.length > 1 ? "s" : ""}</p>}
      <ul className="dir">
        {list.slice(0, LIMIT).map((e) => (
          <li key={e.username} className="dir-row">
            <div>
              <div className="dir-name">{e.name}</div>
              <div className="muted small">
                {[
                  e.fams && `Fam's ${e.fams}`,
                  e.proms && `Prom's ${e.proms}`,
                  e.bucque && `${e.first_name} ${e.last_name}`.trim(),
                ].filter(Boolean).join(" · ")}
              </div>
            </div>
            <div className="dir-side">
              {e.chambre && <span className="chip">ch. {e.chambre}</span>}
              {e.phone && (
                <a className="dir-phone" href={`tel:${e.phone.replace(/\s/g, "")}`} aria-label={`Appeler ${e.name}`}>
                  <Icon name="phone" size={18} /> {e.phone}
                </a>
              )}
            </div>
          </li>
        ))}
      </ul>
      {list.length > LIMIT && <p className="muted small">… et {list.length - LIMIT} autres : affine ta recherche.</p>}
    </div>
  );
}
