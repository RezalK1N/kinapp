import { useEffect, useRef, type ReactNode } from "react";

/** Bulle posée sur la page (recharger, publier, choisir des tags). `onClose` : Échap, « Annuler » ou un
 *  toucher à côté. `keep` renvoie vrai quand il reste une saisie à ne pas perdre : on demande d'abord. */
export default function Bubble({ label, onClose, keep, children }: {
  label: string; onClose: () => void; keep?: () => boolean; children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (d && !d.open) {
      d.showModal();
      d.focus(); // sinon le premier champ prend le focus et ouvre le clavier du téléphone
    }
    const before = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = before;
      d?.close();
    };
  }, []);
  const ask = () => {
    if (!keep?.() || window.confirm("Fermer et perdre ce que tu as écrit ?")) onClose();
  };
  return (
    <dialog ref={ref} className="bulle" tabIndex={-1} aria-label={label}
      onCancel={(e) => { if (e.target === e.currentTarget) { e.preventDefault(); ask(); } }}
      onPointerDown={(e) => e.target === e.currentTarget && ask()}>
      <div className="bulle-in">{children}</div>
    </dialog>
  );
}
