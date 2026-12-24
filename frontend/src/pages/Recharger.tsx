import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { api, type KfetPg, type RechargeAccount, type RechargeConfig, type RechargeItem } from "../api";
import { useApi } from "../hooks";
import { SearchPg } from "./Kfet";

const euros = (v: string | number) => Number(v).toLocaleString("fr-FR", { style: "currency", currency: "EUR" });
const who = (a: RechargeAccount) =>
  [a.bucque || a.name, [a.fams, a.proms].filter(Boolean).join("-")].filter(Boolean).join(" ");

/** Le rappel sur la contribution HelloAsso : on ne peut pas la mettre à 0 à la place du PG. */
function ContributionNote() {
  return (
    <div className="rc-note">
      <strong>Contribution HelloAsso : tu peux mettre 0 €</strong>
      <p>
        Sur la page de paiement, HelloAsso ajoute une contribution volontaire (environ 20 % proposés) qui va à
        HelloAsso, pas à la Kfet. Elle n'est pas obligatoire : modifie son montant et choisis 0 € avant de payer
        si tu ne veux rien laisser. Ton compte Kfet est crédité du montant de la recharge seulement.
      </p>
    </div>
  );
}

function Fallback({ url }: { url: string }) {
  return (
    <p className="muted small">
      Ça coince ? Le site habituel marche toujours : <a href={url} target="_blank" rel="noreferrer">{url.replace(/^https?:\/\//, "")}</a>
    </p>
  );
}

export default function Recharger() {
  const { data: cfg, error } = useApi<RechargeConfig>("recharge");
  // Depuis une page K'fet, le compte affiché est déjà choisi (« Changer » reste possible).
  const from = useLocation().state as { target?: RechargeAccount; mine?: boolean } | null;
  const [target, setTarget] = useState<RechargeAccount | null>(from?.target ?? null);
  useEffect(() => {
    if (from?.mine && cfg?.me) setTarget(cfg.me);
  }, [cfg]); // eslint-disable-line react-hooks/exhaustive-deps
  const [amount, setAmount] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  if (error) return <div className="page narrow"><h1>Recharger</h1><p className="error">{error}</p></div>;
  if (!cfg) return <div className="page narrow"><h1>Recharger</h1><p className="muted">Chargement…</p></div>;

  const value = Number(amount.replace(",", "."));
  const okAmount = amount !== "" && value >= Number(cfg.min) && value <= Number(cfg.max);
  const isMe = target && cfg.me && target.id === cfg.me.id;
  const payerText = [cfg.payer.firstName, cfg.payer.lastName].filter(Boolean).join(" ");

  async function pay() {
    if (!target || !okAmount) return;
    setBusy(true);
    setErr(null);
    try {
      const r = await api<{ id: string; redirect_url: string }>("recharge", {
        method: "POST",
        json: { kfet_user_id: target.id, amount },
      });
      window.location.assign(r.redirect_url);
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="page narrow">
      <h1>Recharger</h1>
      <p className="muted small">Recharge un compte Kfet par carte bancaire ou Apple Pay, payé sur HelloAsso.</p>

      {!cfg.enabled ? (
        <div className="card">
          <p>La recharge depuis Kinapp n'est pas encore branchée.</p>
          <a className="btn" href={cfg.fallback_url} target="_blank" rel="noreferrer">Recharger sur {cfg.fallback_url.replace(/^https?:\/\//, "")}</a>
        </div>
      ) : (
        <>
          <section className="card">
            <h2 className="rc-h">1. Qui recharger ?</h2>
            {target ? (
              <div className="rc-target">
                <div>
                  <div className="dir-name">{who(target)}</div>
                  <div className="muted small">
                    {[target.bucque && target.name, isMe ? "ton compte" : "un autre PG"].filter(Boolean).join(" · ")}
                  </div>
                </div>
                <button className="link" onClick={() => setTarget(null)}>Changer</button>
              </div>
            ) : (
              <>
                {cfg.me ? (
                  <button type="button" className="btn rc-me" onClick={() => setTarget(cfg.me)}>
                    Mon compte ({who(cfg.me)})
                  </button>
                ) : (
                  <p className="muted small">
                    Ton compte Kinapp n'est pas encore relié à ta fiche Kfet (voir l'onglet <Link to="/kfet">Kfet</Link>).
                    Tu peux quand même recharger un compte en le cherchant.
                  </p>
                )}
                <SearchPg hideBalance placeholder="Chercher un PG : bucque, nom, fam's…"
                  onPick={(p: KfetPg) => setTarget(p)} />
              </>
            )}
          </section>

          <section className="card">
            <h2 className="rc-h">2. Combien ?</h2>
            <div className="rc-presets">
              {cfg.presets.map((p) => (
                <button key={p} type="button" className={`rc-preset${amount === p ? " on" : ""}`} onClick={() => setAmount(p)}>
                  {euros(p)}
                </button>
              ))}
            </div>
            <label>
              Autre montant (€)
              <input inputMode="decimal" placeholder={`Entre ${Number(cfg.min)} et ${Number(cfg.max)} €`} value={amount}
                onChange={(e) => setAmount(e.target.value.replace(/[^\d.,]/g, ""))} />
            </label>
          </section>

          <section className="card">
            <h2 className="rc-h">3. Paiement sur HelloAsso</h2>
            <p className="small">
              Le payeur, c'est toi. Préremplis sur la page HelloAsso : <strong>{payerText || "nom inconnu"}</strong>
              {cfg.payer.email ? <> · {cfg.payer.email}</> : <span className="muted"> · pas de mail connu, HelloAsso te le demandera</span>}
              {cfg.payer.address ? <> · {[cfg.payer.address, [cfg.payer.zipCode, cfg.payer.city].filter(Boolean).join(" ")].filter(Boolean).join(", ")}</> : null}
            </p>
          </section>

          <ContributionNote />

          {err && <p className="error">{err}</p>}
          <button className="btn rc-pay" disabled={!target || !okAmount || busy} onClick={pay}>
            {busy ? "Ouverture de HelloAsso…" : target && okAmount
              ? `Payer ${euros(value)} pour ${isMe ? "mon compte" : who(target)}`
              : "Choisis un compte et un montant"}
          </button>
        </>
      )}

      {cfg.recent.length > 0 && (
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

      <Fallback url={cfg.fallback_url} />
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
