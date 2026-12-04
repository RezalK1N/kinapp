import { useEffect } from "react";
import type { Machine, MachinesStatus } from "../api";
import { useApi } from "../hooks";
import Icon from "../components/Icon";

// Le serveur ne relit la page des machines qu'une fois par minute : inutile d'aller plus vite.
const REFRESH_MS = 60_000;
const hhmm = (iso: string) => new Date(iso).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
const hour = (end: string) => end.replace(":", "h").replace(/^0(\d)/, "$1");

function StateLine({ m }: { m: Machine }) {
  if (m.state === "available") return <span className="mc-state ok">Disponible</span>;
  if (m.state === "running") {
    return (
      <>
        <span className="mc-state busy">En cours</span>
        {m.end && (
          <span className="muted small">
            {m.end_passed ? `devait finir vers ${hour(m.end)}, sans doute terminée` : `fin vers ${hour(m.end)}`}
          </span>
        )}
      </>
    );
  }
  return <span className="mc-state">Inconnu</span>;
}

export default function Machines() {
  const { data, error, reload } = useApi<MachinesStatus>("machines");

  useEffect(() => {
    const id = setInterval(() => document.visibilityState === "visible" && reload(), REFRESH_MS);
    return () => clearInterval(id);
  }, [reload]);

  return (
    <div className="page narrow">
      <h1>Machines</h1>
      <p className="muted small">L'état des machines à laver de la rez, repris du site des machines.</p>
      {error && <p className="error">{error}</p>}
      {data && !data.available && (
        <p className="cv-note small">
          {data.reason === "not_configured"
            ? "L'onglet Machines n'est pas encore branché."
            : "Le site des machines ne répond pas pour l'instant. Nouvel essai dans une minute."}
        </p>
      )}
      {data && data.machines.length > 0 && (
        <ul className="mc-grid">
          {data.machines.map((m) => (
            <li key={m.id} className={`card mc mc-${m.state}`}>
              <Icon name="machines" size={28} />
              <div className="mc-body">
                <div className="dir-name">{m.name}</div>
                <StateLine m={m} />
              </div>
            </li>
          ))}
        </ul>
      )}
      {data && <p className="muted small">Mis à jour à {hhmm(data.checked_at)}. Heures de fin approximatives.</p>}
    </div>
  );
}
