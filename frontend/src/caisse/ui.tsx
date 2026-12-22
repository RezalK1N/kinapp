import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { errorText, eur, find, pgSub, pgText, useCaisse, type Pg } from "./lib";

/** Fenêtre avec formulaire. Entrée valide, Échap ferme. L'erreur du serveur s'affiche dedans. */
export function Modal({ title, onClose, onSubmit, action, danger, disabled, wide, children }: {
  title: string; onClose: () => void; onSubmit?: () => Promise<unknown>; action?: string; danger?: boolean; disabled?: boolean;
  wide?: boolean; children?: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const id = useId();
  useEffect(() => {
    const d = ref.current!;
    if (!d.open) d.showModal();
  }, []);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!onSubmit || busy) return;
    setBusy(true);
    setError("");
    try {
      await onSubmit();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <dialog ref={ref} className={`ks-modal no-swipe${wide ? " wide" : ""}`} aria-labelledby={id} onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}>
      <form onSubmit={submit} className="form">
        <h2 id={id}>{title}</h2>
        {children}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="ks-modal-foot">
          <button type="button" className="btn ghost" onClick={onClose}>{onSubmit ? "Annuler" : "Fermer"}</button>
          {onSubmit && <button className={`btn${danger ? " ks-danger" : ""}`} disabled={busy || disabled}>{busy ? "…" : action}</button>}
        </div>
      </form>
    </dialog>
  );
}

/** Liste de propositions au clavier : flèches, Entrée. */
export function Suggest<T>({ value, onChange, options, render, keyOf, onPick, onEnter, placeholder, label, autoFocus, inputRef }: {
  value: string; onChange: (v: string) => void; options: T[]; render: (x: T) => ReactNode; keyOf: (x: T) => string | number;
  onPick: (x: T) => void; onEnter?: () => void; placeholder: string; label: string; autoFocus?: boolean;
  inputRef?: React.RefObject<HTMLInputElement | null>;
}) {
  const [at, setAt] = useState(0);
  const id = useId();
  const i = Math.min(at, options.length - 1);
  return (
    <div className="ks-suggest">
      <input ref={inputRef} className="ks-input" type="text" role="combobox" aria-expanded={options.length > 0} aria-controls={id}
        aria-activedescendant={options.length ? `${id}-${i}` : undefined} aria-label={label} placeholder={placeholder} value={value}
        autoFocus={autoFocus} autoComplete="off" autoCorrect="off" spellCheck={false} enterKeyHint="done"
        onChange={(e) => { onChange(e.target.value); setAt(0); }}
        onKeyDown={(e) => {
          if (e.altKey || e.ctrlKey || e.metaKey) return;
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            if (options.length) setAt((i + (e.key === "ArrowDown" ? 1 : options.length - 1)) % options.length);
          } else if (e.key === "Enter") {
            if (options.length) {
              e.preventDefault();
              onPick(options[i]);
            } else if (onEnter) {
              e.preventDefault();
              onEnter();
            }
          }
        }} />
      {options.length > 0 && (
        <ul id={id} role="listbox" className="ks-options">
          {options.map((o, n) => (
            <li key={keyOf(o)} id={`${id}-${n}`} role="option" aria-selected={n === i}
              onMouseDown={(e) => { e.preventDefault(); onPick(o); }} onMouseMove={() => n !== i && setAt(n)}>
              {render(o)}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export const PgLine = ({ pg }: { pg: Pg }) => (
  <>
    <span className="ks-grow"><b>{pg.name}</b> <span className="muted small">{pgSub(pg)}</span></span>
    {!pg.debitable && <span className="ks-tag bad">bloqué</span>}
    <Money value={pg.balance} />
  </>
);

export function PgSearch({ onPick, placeholder = "Bucque, fam's, nom…", label = "Chercher un PG", autoFocus, inputRef, skip = [] }: {
  onPick: (pg: Pg) => void; placeholder?: string; label?: string; autoFocus?: boolean; skip?: number[];
  inputRef?: React.RefObject<HTMLInputElement | null>;
}) {
  const { pgs } = useCaisse();
  const [q, setQ] = useState("");
  const options = find(pgs, q, pgText).filter((p) => !skip.includes(p.id));
  return (
    <Suggest value={q} onChange={setQ} options={options} keyOf={(p) => p.id} render={(p) => <PgLine pg={p} />}
      onPick={(p) => { setQ(""); onPick(p); }} placeholder={placeholder} label={label} autoFocus={autoFocus} inputRef={inputRef} />
  );
}

/** Montant : rouge en dessous de zéro. */
export const Money = ({ value, plus }: { value: string; plus?: boolean }) => (
  <span className={`ks-money${Number(value) < 0 ? " neg" : plus && Number(value) > 0 ? " pos" : ""}`}>
    {plus && Number(value) > 0 ? "+" : ""}{eur(value)}
  </span>
);

/** Barres horizontales : libellé, barre, valeur. */
export function Bars({ rows, unit = eur }: { rows: { label: string; value: number; sub?: string }[]; unit?: (v: number) => string }) {
  const max = Math.max(...rows.map((r) => r.value), 0.01);
  if (!rows.length) return <p className="muted small">Rien sur cette période.</p>;
  return (
    <ul className="ks-bars">
      {rows.map((r) => (
        <li key={r.label}>
          <span className="ks-bar-label">{r.label}{r.sub && <span className="muted"> {r.sub}</span>}</span>
          <span className="ks-bar-track"><span style={{ width: `${Math.max(0, (r.value / max) * 100)}%` }} /></span>
          <span className="ks-money">{unit(r.value)}</span>
        </li>
      ))}
    </ul>
  );
}

/** Colonnes dans le temps ; la valeur s'affiche au survol et au focus. */
export function Columns({ rows, label }: { rows: { label: string; value: number }[]; label: string }) {
  const max = Math.max(...rows.map((r) => r.value), 0.01);
  const [on, setOn] = useState<number | null>(null);
  const step = Math.ceil(rows.length / 8);
  return (
    <figure className="ks-cols" aria-label={label} onMouseLeave={() => setOn(null)}>
      <figcaption className="small muted">{on === null ? `Maximum : ${eur(max < 0.02 ? 0 : max)}` : `${rows[on].label} : ${eur(rows[on].value)}`}</figcaption>
      <div className="ks-cols-plot">
        {rows.map((r, i) => (
          <button type="button" key={r.label} aria-label={`${r.label} : ${eur(r.value)}`} onMouseEnter={() => setOn(i)} onFocus={() => setOn(i)}>
            <span style={{ height: `${(r.value / max) * 100}%` }} />
          </button>
        ))}
      </div>
      <div className="ks-cols-axis small muted" aria-hidden="true">
        {rows.map((r, i) => <span key={r.label}>{i % step === 0 && r.label}</span>)}
      </div>
    </figure>
  );
}

export const Empty = ({ children }: { children: ReactNode }) => <p className="muted ks-empty">{children}</p>;
