import { useMemo, useState } from "react";
import type { DirectoryEntry } from "../api";
import Icon from "../components/Icon";
import { useApi } from "../hooks";

const LIMIT = 177; // ~1000 PGs : on n'affiche que le début tant qu'on ne filtre pas

// Sans accents ni majuscules, pour que « lea » trouve « Léa ».
const norm = (s: string) => s.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
const num = (s: string) => (/^\d+$/.test(s) ? Number(s) : NaN);

type Sort = "name" | "proms" | "fams";

export default function Annuaire() {
  const { data, error, loading } = useApi<DirectoryEntry[]>("annuaire");
  const [q, setQ] = useState("");
  const [proms, setProms] = useState(""); // "" = toutes, "225" = une prom's, "225/226" = une biprom's
  const [sort, setSort] = useState<Sort>("name");

  const index = useMemo(
    () => (data ?? []).map((e) => ({
      e,
      text: norm([e.name, e.bucque, e.fams, e.proms, e.first_name, e.last_name, e.chambre, e.username, `${e.fams}${e.proms}`].join(" ")),
    })),
    [data],
  );

  // Prom's présentes (numériques, plus récentes d'abord) et biprom's = deux prom's consécutives.
  const promsList = useMemo(() => {
    const set = new Set((data ?? []).map((e) => e.proms).filter((p) => !Number.isNaN(num(p))));
    return [...set].sort((a, b) => num(b) - num(a));
  }, [data]);
  const bipromsList = promsList.filter((p) => promsList.includes(String(num(p) - 1))).map((p) => `${num(p) - 1}/${p}`);

  const words = norm(q).split(/\s+/).filter(Boolean);
  const wanted = proms ? new Set(proms.split("/")) : null;
  let list = index
    .filter(({ e, text }) => (!wanted || wanted.has(e.proms)) && words.every((w) => text.includes(w)))
    .map(({ e }) => e);
  if (sort !== "name") {
    const key = (e: DirectoryEntry) => num(e[sort]);
    // Prom's : plus récente d'abord ; fam's : croissant ; sans valeur à la fin ; puis par nom.
    list = [...list].sort((a, b) => {
      const ka = key(a), kb = key(b);
      if (Number.isNaN(ka) !== Number.isNaN(kb)) return Number.isNaN(ka) ? 1 : -1;
      const d = sort === "proms" ? kb - ka : ka - kb;
      return (Number.isNaN(d) ? 0 : d) || a.name.localeCompare(b.name, "fr");
    });
  }

  return (
    <div className="page narrow">
      <h1>Annuaire</h1>
      <input className="search" type="search" placeholder="Bucque, fam's, nom, kgib's…" value={q}
        onChange={(e) => setQ(e.target.value)} aria-label="Rechercher un PG" />
      <div className="filters">
        <label>
          Prom's
          <select value={proms} onChange={(e) => setProms(e.target.value)}>
            <option value="">Toutes</option>
            <optgroup label="Biprom's">
              {bipromsList.map((p) => <option key={p} value={p}>{p}</option>)}
            </optgroup>
            <optgroup label="Prom's">
              {promsList.map((p) => <option key={p} value={p}>{p}</option>)}
            </optgroup>
          </select>
        </label>
        <label>
          Trier par
          <select value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
            <option value="name">Nom</option>
            <option value="proms">Prom's</option>
            <option value="fams">Fam's</option>
          </select>
        </label>
      </div>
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
