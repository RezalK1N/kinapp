import { useState } from "react";
import { api, type News } from "../api";
import { useMe } from "../auth";
import { fmtAgo, fmtDay, fmtTime } from "../format";
import Icon from "./Icon";
import PhotoCarousel from "./PhotoCarousel";

/** Ligne d'auteur façon WhatsApp : Prénom Nom "Bucque Fams". */
export const authorLine = (n: News) => n.author?.line ?? "";

/** « Pour : Prom's 225, Cercle » quand l'info ne va pas à tout le monde. */
export function AudienceLine({ n }: { n: News }) {
  if (n.only_author) return <p className="info-for muted small">Visible par toi seul</p>;
  if (!n.audiences?.length) return null;
  return <p className="info-for muted small">Pour : {n.audiences.map((a) => a.label).join(", ")}</p>;
}

function Body({ n }: { n: News }) {
  return (
    <>
      <PhotoCarousel photos={n.images ?? []} />
      {n.body && <p className="news-body">{n.body}</p>}
      {n.pinned && n.pinned_until && (
        <p className="muted small">Épinglée à l'accueil jusqu'au {fmtDay(n.pinned_until)} {fmtTime(n.pinned_until)}</p>
      )}
    </>
  );
}

/** « Retirer » pour un valideur (Com int) ou un admin, sur l'info d'un autre. L'auteur gère
 *  les siennes depuis la page Publication. */
function Moderate({ n, onRemoved }: { n: News; onRemoved?: () => void }) {
  const me = useMe();
  const [busy, setBusy] = useState(false);
  if (!onRemoved || !n.can_edit || n.author?.username === me.username) return null;
  async function remove() {
    if (!window.confirm(`Retirer l'info « ${n.title} » pour tout le monde ?`)) return;
    setBusy(true);
    try {
      await api(`news/${n.id}`, { method: "DELETE" });
      onRemoved?.();
    } finally {
      setBusy(false);
    }
  }
  return <button className="link danger small info-mod" disabled={busy} onClick={remove}>Retirer</button>;
}

/** Une information : auteur, [Objet], message. */
export default function InfoCard({ n, onRemoved }: { n: News; onRemoved?: () => void }) {
  return (
    <article id={`info-${n.id}`} className={`card news info${n.pinned ? " pinned" : ""}`}>
      <p className="info-who">
        {n.pinned && <span className="pin" title="Épinglée"><Icon name="pin" size={15} /></span>}
        <span>{authorLine(n)}</span>
        <time className="muted small" dateTime={n.created_at}>{fmtAgo(n.created_at)}</time>
      </p>
      <h3 className="info-obj">[{n.title}]</h3>
      <AudienceLine n={n} />
      <Body n={n} />
      <Moderate n={n} onRemoved={onRemoved} />
    </article>
  );
}

/** Info épinglée en haut du fil : objet et auteur seulement, se déroule au clic. */
export function FoldedInfo({ n, open, onRemoved }: { n: News; open?: boolean; onRemoved?: () => void }) {
  return (
    <details id={`info-${n.id}`} className="card news info pinned folded" open={open}>
      <summary>
        <span className="pin" title="Épinglée"><Icon name="pin" size={15} /></span>
        <span className="info-fold-txt">
          <strong>[{n.title}]</strong>
          <span className="muted small">{authorLine(n)} · {fmtAgo(n.created_at)}</span>
        </span>
      </summary>
      <AudienceLine n={n} />
      <Body n={n} />
      <Moderate n={n} onRemoved={onRemoved} />
    </details>
  );
}
