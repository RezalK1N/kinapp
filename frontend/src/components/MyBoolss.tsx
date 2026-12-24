import { useId, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { api, type MyBool } from "../api";
import { useAuth, useMe } from "../auth";
import { useApi } from "../hooks";
import { CertBadge, RolePill } from "./Cert";

// Sans accents, casse ni apostrophes : « elec » trouve « Élec », « cvis » trouve « C'vis ».
const norm = (s: string) => s.normalize("NFD").replace(/[\p{Diacritic}'’\s-]/gu, "").toLowerCase();

/** Mes bool'ss : ceux qui sont validés, ceux qui attendent, et le bouton pour en demander un. */
export default function MyBoolss() {
  const me = useMe();
  const { refresh } = useAuth();
  const dialog = useRef<HTMLDialogElement>(null);
  const [asking, setAsking] = useState(false);

  const open = () => {
    setAsking(true);
    dialog.current?.showModal();
  };
  const remove = async (b: MyBool) => {
    if (b.state === "accepted" && !window.confirm(`Retirer ton bool'ss « ${b.name} » (${b.boquette}) ?`)) return;
    await api(`boolss/${b.id}`, { method: "DELETE" });
    await refresh();
  };

  return (
    <section className="card sous-bande" id="mes-boolss">
      <h2 className="h-small">Mes bool'ss</h2>
      <ul className="boolss">
        {me.boolss.map((b) => (
          <li key={b.id}>
            <span style={{ opacity: b.state === "accepted" ? 1 : 0.4 }}><CertBadge color={b.color} size={22} /></span>
            <span className="boolss-txt">
              {b.state === "accepted" ? <><b>{b.name}</b><RolePill b={b} /></> : <><b>{b.name}</b><span className="muted">{b.boquette}</span></>}
              {b.state === "pending" && <span className="pub-status pending">en attente de validation</span>}
              {b.state === "refused" && <span className="pub-status refused">refusé{b.review_note ? ` : « ${b.review_note} »` : ""}</span>}
            </span>
            <button type="button" className="link" onClick={() => remove(b)}>{b.state === "pending" ? "Annuler" : "Retirer"}</button>
          </li>
        ))}
      </ul>
      {!me.boolss.length && <p className="muted small">Ce que tu fais dans une boquette ou une institution : Zident, Trez, Com…</p>}
      <button type="button" className="btn" onClick={open}>+ Ajouter un bool'ss</button>
      <dialog ref={dialog} className="dialogue" onClose={() => setAsking(false)} aria-label="Ajouter un bool'ss">
        {asking && <AskForm close={() => dialog.current?.close()} />}
      </dialog>
    </section>
  );
}

function AskForm({ close }: { close: () => void }) {
  const { refresh } = useAuth();
  const [name, setName] = useState("");
  const [boquette, setBoquette] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("boolss", { method: "POST", json: { name, boquette } });
      await refresh();
      close();
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }
  return (
    <form className="form" onSubmit={submit}>
      <h2>Ajouter un bool'ss</h2>
      <label>Nom du bool'ss
        <input value={name} maxLength={46} required autoFocus autoComplete="off" placeholder="Trez, Zt, Com…" onChange={(e) => setName(e.target.value)} />
      </label>
      <BoquetteField value={boquette} onChange={setBoquette} />
      <p className="muted small">
        La demande est envoyée aux administrateurs et au Zident de la boquette. La couleur de la certification dépend de la
        boquette ou de l'institution. Un bool'ss ne donne aucun droit de publication.
      </p>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row">
        <button className="btn" disabled={busy}>Envoyer la demande</button>
        <button type="button" className="btn ghost" onClick={close}>Annuler</button>
      </div>
    </form>
  );
}

/** Champ avec suggestions pendant la frappe (associations connues) ; un autre nom reste accepté. */
function BoquetteField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { data } = useApi<string[]>("boolss/boquettes");
  const [open, setOpen] = useState(false);
  const [index, setIndex] = useState(-1);
  const id = useId();
  const found = useMemo(() => {
    const q = norm(value);
    if (!q) return [];
    const all = (data ?? []).filter((b) => norm(b).includes(q));
    // Celles qui commencent par ce qu'on tape d'abord.
    return all.sort((a, b) => Number(norm(b).startsWith(q)) - Number(norm(a).startsWith(q))).slice(0, 8);
  }, [data, value]);
  const shown = open && found.length > 0 && !(found.length === 1 && found[0] === value);

  const pick = (b: string) => {
    onChange(b);
    setOpen(false);
    setIndex(-1);
  };
  const onKey = (e: KeyboardEvent) => {
    if (!shown) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setIndex((i) => (i + (e.key === "ArrowDown" ? 1 : -1) + found.length) % found.length);
    } else if (e.key === "Enter" && index >= 0) {
      e.preventDefault();
      pick(found[index]);
    } else if (e.key === "Escape") {
      e.preventDefault(); // ferme la liste, pas la fenêtre
      setOpen(false);
    }
  };

  return (
    <div className="sugg">
      <label>Boquette ou institution
        <input value={value} maxLength={77} required autoComplete="off" placeholder="Commence à taper…" role="combobox"
          aria-expanded={shown} aria-controls={id} aria-autocomplete="list" aria-activedescendant={index >= 0 ? `${id}-${index}` : undefined}
          onChange={(e) => { onChange(e.target.value); setOpen(true); setIndex(-1); }} onFocus={() => setOpen(true)}
          onBlur={() => setOpen(false)} onKeyDown={onKey} />
      </label>
      {shown && (
        <ul className="sugg-list" role="listbox" id={id}>
          {found.map((b, i) => (
            // onMouseDown sans perte du focus : sinon la liste se ferme avant le clic.
            <li key={b} id={`${id}-${i}`} role="option" aria-selected={i === index} onMouseDown={(e) => e.preventDefault()} onClick={() => pick(b)}>{b}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
