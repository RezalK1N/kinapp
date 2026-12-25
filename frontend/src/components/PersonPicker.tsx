import { useEffect, useState } from "react";
import type { AdminPerson } from "../api";
import { useApi } from "../hooks";

/** Chercher et choisir un PG (rôles, canaux, présents d'un vote, admins d'un sondage). `from` : qui répond à la recherche. */
export default function PersonPicker({ label, onPick, autoFocus, from = "administration/pg" }: {
  label: string; onPick: (p: AdminPerson) => void; autoFocus?: boolean; from?: string;
}) {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setQuery(q.trim()), 200);
    return () => clearTimeout(t);
  }, [q]);
  const { data, error } = useApi<AdminPerson[]>(query ? `${from}?q=${encodeURIComponent(query)}` : null);
  return (
    <div className="ad-picker">
      <label>{label}
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Bucque, nom, fam's" autoFocus={autoFocus} autoComplete="off" />
      </label>
      {error && <p className="error small">{error}</p>}
      {query && data && (
        <div className="ad-list">
          {data.map((p) => (
            <button key={p.username} type="button" className="ad-item" onClick={() => { onPick(p); setQ(""); setQuery(""); }}>
              <span className="ad-item-main"><b>{p.name}</b><span className="muted small">{p.sub}</span></span>
            </button>
          ))}
          {!data.length && <p className="muted small">Personne à ce nom.</p>}
        </div>
      )}
    </div>
  );
}
