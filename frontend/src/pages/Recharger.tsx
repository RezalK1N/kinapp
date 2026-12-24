import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type RechargeConfig, type RechargeItem } from "../api";
import { euros, RechargeForm } from "../components/Recharge";
import { useApi } from "../hooks";

/** La recharge en page entière (retour d'un paiement, ancien lien) : la même que la bulle, plus mes demandes. */
export default function Recharger() {
  const { data: cfg, error } = useApi<RechargeConfig>("recharge");
  return (
    <div className="page narrow">
      <h1>Recharger</h1>
      {error && <p className="error">{error}</p>}
      {!cfg && !error && <p className="muted">Chargement…</p>}
      {cfg && <section className="card"><RechargeForm cfg={cfg} /></section>}
      {cfg && cfg.recent.length > 0 && (
        <section className="rc-recent">
          <h2 className="rc-h">Mes dernières demandes</h2>
          <ul className="dir">
            {cfg.recent.map((r) => (
              <li key={r.id} className="dir-row">
                <div>
                  <div>{euros(r.amount)} · {r.label}</div>
                  <div className="muted small">{new Date(r.created_at).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}</div>
                </div>
                <StatusChip s={r.status} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function StatusChip({ s }: { s: RechargeItem["status"] }) {
  const text = { created: "Créée", redirected: "Pas encore créditée", failed: "Échec", credited: "Créditée" }[s];
  return <span className={`chip rc-${s}`}>{text}</span>;
}

// Délai max d'attente du crédit sur la page de retour : le webhook HelloAsso arrive en
// général en quelques secondes ; au-delà on laisse le PG revenir plus tard.
const POLL_MS = 4000;
const POLL_MAX = 30;

/** Retour depuis HelloAsso : /recharger/retour|annule|erreur/:id */
export function RechargeReturn({ kind }: { kind: "retour" | "annule" | "erreur" }) {
  const { id } = useParams();
  const [r, setR] = useState<RechargeItem | null>(null);
  const [tries, setTries] = useState(0);
  const [error, setError] = useState<string | null>(null);
  // HelloAsso ajoute ?code=succeeded|refused|… au retour : seul le crédit vu dans la Kfet fait foi.
  const code = new URLSearchParams(window.location.search).get("code");
  const refused = kind !== "retour" || (code !== null && code !== "succeeded");

  useEffect(() => {
    if (!id) return;
    let stop = false;
    let t: ReturnType<typeof setTimeout>;
    let n = 0;
    const tick = () => {
      api<RechargeItem>(`recharge/${id}`)
        .then((x) => {
          if (stop) return;
          setR(x);
          setTries(++n);
          if (x.status !== "credited" && !refused && n < POLL_MAX) t = setTimeout(tick, POLL_MS);
        })
        .catch((e: Error) => !stop && setError(e.message));
    };
    tick();
    return () => { stop = true; clearTimeout(t); };
  }, [id, refused]);

  return (
    <div className="page narrow">
      <h1>Recharger</h1>
      {error && <p className="error">{error}</p>}
      {r && (
        <div className="card rc-result">
          <div className="dir-name">{euros(r.amount)} pour {r.label}</div>
          {r.status === "credited" ? (
            <p className="rc-ok">C'est crédité sur le compte Kfet{r.balance != null && <> : nouveau solde {euros(r.balance)}</>}.</p>
          ) : kind === "annule" ? (
            <p>Paiement annulé : rien n'a été débité ni crédité.</p>
          ) : refused ? (
            <p className="error">Le paiement n'est pas passé. Rien n'a été crédité.</p>
          ) : tries < POLL_MAX ? (
            <p>Paiement reçu par HelloAsso. On attend que la Kfet le crédite… <span className="muted small">(quelques secondes en général)</span></p>
          ) : (
            <p>
              Le crédit n'apparaît pas encore dans la Kfet. Pas de panique : il peut arriver plus tard. Regarde ton
              solde dans l'onglet <Link to="/kfet">Kfet</Link> d'ici quelques minutes, et si rien n'arrive, montre
              le reçu HelloAsso (envoyé par mail) à un ZiKfet.
            </p>
          )}
        </div>
      )}
      <p><Link to="/recharger" className="more">Nouvelle recharge</Link> · <Link to="/kfet" className="more">Mon compte Kfet</Link></p>
    </div>
  );
}
