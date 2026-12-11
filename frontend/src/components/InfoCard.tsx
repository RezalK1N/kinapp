import type { News } from "../api";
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

/** Une information : auteur, [Objet], message. */
export default function InfoCard({ n }: { n: News }) {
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
    </article>
  );
}

/** Info épinglée en haut du fil : objet et auteur seulement, se déroule au clic. */
export function FoldedInfo({ n, open }: { n: News; open?: boolean }) {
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
    </details>
  );
}
