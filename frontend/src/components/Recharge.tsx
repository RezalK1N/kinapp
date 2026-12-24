import { useEffect, useId, useState, type FormEvent } from "react";
import { api, type KfetPg, type RechargeAccount, type RechargeConfig } from "../api";
import { useApi, useDebounced } from "../hooks";
import Bubble from "./Bubble";
import Icon from "./Icon";

export const euros = (v: string | number) => Number(v).toLocaleString("fr-FR", { style: "currency", currency: "EUR" });
export const who = (a: RechargeAccount) =>
  [a.bucque || a.name, [a.fams, a.proms].filter(Boolean).join("-")].filter(Boolean).join(" ");
const site = (url: string) => url.replace(/^https?:\/\//, "");

/** Bulle « + Recharger » de l'accueil et de la K'fet. `target` : le PG dont on regarde le compte,
 *  sinon c'est le mien. */
export function RechargeBubble({ target, onClose }: { target?: RechargeAccount; onClose: () => void }) {
  const { data: cfg, error } = useApi<RechargeConfig>("recharge");
  return (
    <Bubble label="Recharger" onClose={onClose}>
      <h2 className="bulle-titre">Recharger</h2>
      {error && <p className="error">{error}</p>}
      {!cfg && !error && <p className="muted">Chargement…</p>}
      {cfg && <RechargeForm cfg={cfg} first={target} onCancel={onClose} />}
    </Bubble>
  );
}

/** Qui recharger, combien, puis le paiement sur HelloAsso. */
export function RechargeForm({ cfg, first, onCancel }: { cfg: RechargeConfig; first?: RechargeAccount; onCancel?: () => void }) {
  const [target, setTarget] = useState<RechargeAccount | null>(first ?? cfg.me);
  const [amount, setAmount] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const value = Number(amount.replace(",", "."));
  const okAmount = amount !== "" && value >= Number(cfg.min) && value <= Number(cfg.max);
  const isMe = !!target && target.id === cfg.me?.id;
  const { payer } = cfg;

  const help = <p className="muted small">Ça coince ? <a href={cfg.fallback_url} target="_blank" rel="noreferrer">{site(cfg.fallback_url)}</a></p>;
  if (!cfg.enabled) {
    return (
      <>
        <p>La recharge depuis Kinapp n'est pas encore branchée.</p>
        <div className="compose-foot">
          {onCancel && <button type="button" className="link" onClick={onCancel}>Annuler</button>}
          <a className="btn rond" href={cfg.fallback_url} target="_blank" rel="noreferrer">Recharger sur {site(cfg.fallback_url)}</a>
        </div>
      </>
    );
  }

  async function pay(e: FormEvent) {
    e.preventDefault();
    if (!target || !okAmount) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ id: string; redirect_url: string }>("recharge", { method: "POST", json: { kfet_user_id: target.id, amount } });
      window.location.assign(r.redirect_url);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <form className="compose" onSubmit={pay}>
      <div className="rc-qui">
        {cfg.me && (
          <button type="button" className="rc-preset" aria-pressed={isMe} onClick={() => setTarget(cfg.me)}>Mon compte</button>
        )}
        <PgField key={isMe ? "me" : "other"} value={isMe ? null : target} onPick={setTarget} />
      </div>
      {target
        ? <p className="small">Compte crédité : <b>{who(target)}</b>{isMe ? " (toi)" : target.bucque && target.name ? ` (${target.name})` : ""}</p>
        : <p className="muted small">Cherche le PG à recharger.</p>}

      <h3>Combien ?</h3>
      <div className="rc-presets">
        {cfg.presets.map((p) => (
          <button key={p} type="button" className="rc-preset" aria-pressed={amount === p} onClick={() => setAmount(p)}>{Number(p)} €</button>
        ))}
      </div>
      <label>Autre montant (€)
        <input inputMode="decimal" placeholder={`Entre ${Number(cfg.min)} et ${Number(cfg.max)} €`} value={amount}
          onChange={(e) => setAmount(e.target.value.replace(/[^\d.,]/g, ""))} />
      </label>

      <p className="small muted">
        Carte bancaire ou Apple Pay, via HelloAsso. Le payeur, c'est toi : {[payer.firstName, payer.lastName].filter(Boolean).join(" ") || "nom inconnu"}
        {payer.email ? `, ${payer.email}` : ", mail à saisir sur HelloAsso"}
        {payer.address ? `, ${[payer.address, payer.zipCode, payer.city].filter(Boolean).join(" ")}` : ""}.
      </p>
      <div className="rc-note">
        <strong>Contribution HelloAsso : tu peux mettre 0 €</strong>
        <p>HelloAsso ajoute une contribution volontaire (environ 20 % proposés). Elle va à HelloAsso, pas à la K'fet : mets 0 € sur la page de paiement si tu ne veux rien laisser.</p>
      </div>
      {error && <p className="error small" role="alert">{error}</p>}
      <div className="compose-foot">
        {onCancel && <button type="button" className="link" onClick={onCancel}>Annuler</button>}
        <button className="btn rond" disabled={!target || !okAmount || busy}>
          {busy ? "Ouverture…" : okAmount ? `Payer ${euros(value)} sur HelloAsso` : "Payer sur HelloAsso"}
        </button>
      </div>
      {help}
    </form>
  );
}

/** « Autre PG » : recherche K'fet, avec les propositions sous le champ. */
function PgField({ value, onPick }: { value: RechargeAccount | null; onPick: (p: RechargeAccount | null) => void }) {
  const [q, setQ] = useState(value ? who(value) : "");
  const [found, setFound] = useState<KfetPg[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const typed = useDebounced(value ? "" : q.trim());
  const id = useId();
  useEffect(() => {
    setFound(null);
    if (typed.length < 2) return;
    let alive = true;
    api<KfetPg[]>(`kfet/search?q=${encodeURIComponent(typed)}`)
      .then((r) => alive && (setFound(r), setError(null)))
      .catch((e: Error) => alive && setError(e.message));
    return () => { alive = false; };
  }, [typed]);
  return (
    <div className="sugg">
      <div className="cherche">
        <Icon name="search" size={18} />
        <input type="search" value={q} placeholder="Autre PG" aria-label="Recharger un autre PG" autoComplete="off" aria-controls={id}
          onChange={(e) => { setQ(e.target.value); if (value) onPick(null); }} />
      </div>
      {!value && found && (
        <ul className="sugg-list" id={id}>
          {found.map((p) => (
            <li key={p.id}>
              <button type="button" onClick={() => { onPick(p); setQ(who(p)); }}>
                <b>{who(p)}</b>{p.bucque && <span className="muted small"> {p.name}</span>}
              </button>
            </li>
          ))}
          {!found.length && <li className="muted small">Personne à ce nom.</li>}
        </ul>
      )}
      {error && <p className="error small">{error}</p>}
    </div>
  );
}
