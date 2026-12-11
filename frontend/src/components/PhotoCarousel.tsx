import { useRef, useState } from "react";
import type { NewsPhoto } from "../api";

/** Photos d'une info, façon Instagram : on balaie de côté (défilement aimanté natif),
 *  des points disent où on en est ; flèches au survol sur ordi. Toucher une photo l'ouvre en grand. */
export default function PhotoCarousel({ photos }: { photos: NewsPhoto[] }) {
  const track = useRef<HTMLDivElement>(null);
  const [index, setIndex] = useState(0);
  if (!photos.length) return null;

  const onScroll = () => {
    const el = track.current;
    if (el) setIndex(Math.round(el.scrollLeft / Math.max(1, el.clientWidth)));
  };
  const go = (i: number) => {
    const el = track.current;
    if (el) el.scrollTo({ left: i * el.clientWidth, behavior: "smooth" });
  };

  return (
    <div className="info-pics">
      <div className="info-pics-track" ref={track} onScroll={onScroll}>
        {photos.map((p, i) => (
          <a key={p.id} href={p.url} target="_blank" rel="noopener" className="info-pic">
            <img src={p.url} alt={`Photo ${i + 1} sur ${photos.length}`} loading="lazy"
              width={p.width || undefined} height={p.height || undefined} draggable={false} />
          </a>
        ))}
      </div>
      {photos.length > 1 && (
        <>
          <span className="info-pics-count">{index + 1}/{photos.length}</span>
          {index > 0 && <button type="button" className="info-pics-nav prev" aria-label="Photo précédente" onClick={() => go(index - 1)}>‹</button>}
          {index < photos.length - 1 && <button type="button" className="info-pics-nav next" aria-label="Photo suivante" onClick={() => go(index + 1)}>›</button>}
          <div className="info-pics-dots" aria-hidden>
            {photos.map((p, i) => <span key={p.id} className={i === index ? "on" : ""} />)}
          </div>
        </>
      )}
    </div>
  );
}
