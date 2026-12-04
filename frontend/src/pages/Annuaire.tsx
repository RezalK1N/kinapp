import { useMemo, useState } from "react";
import type { DirectoryEntry } from "../api";
import Icon from "../components/Icon";
import { useApi } from "../hooks";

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
        {list.slice(0, 177).map((e) => (
          <li key={e.username} className="dir-row">
            <div>
              <div className="dir-name">{e.bucque || e.username}</div>
              <div className="muted small">
                {[e.fams && `${e.fams}`, e.proms && `${e.proms}`].filter(Boolean).join(" · ")}
                {(e.first_name || e.last_name) && ` · ${e.first_name} ${e.last_name}`}
              </div>
            </div>
            <div className="dir-side">
              {e.chambre && <span className="chip">ch. {e.chambre}</span>}
              {e.phone && (
                <a className="dir-phone" href={`tel:${e.phone.replace(/\s/g, "")}`} aria-label={`Appeler ${e.bucque}`}>
                  <Icon name="phone" size={18} /> {e.phone}
                </a>
              )}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
