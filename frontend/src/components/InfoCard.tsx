import { useLayoutEffect, useRef, useState } from "react";
import { api, type News } from "../api";
import { useMe } from "../auth";
import { fmtAgo, fmtDay, fmtTime } from "../format";
import Avatar from "./Avatar";
import { CertBadge, RolePill } from "./Cert";
import DocLink from "./DocLink";
import Icon from "./Icon";
import { Status } from "./MyEvents";
import PhotoCarousel from "./PhotoCarousel";
import { TagChip } from "./Tags";

/** « Surnom Nom fam'ss » (calculé par le serveur, comme dans les notifications). */
export const authorLine = (n: News) => n.author?.line ?? "";

/** « Pour : Prom's 225, Cercle » quand l'info ne va pas à tout le monde. */
export function AudienceLine({ n }: { n: News }) {
  if (n.only_author) return <p className="info-for muted small">Visible par toi seul</p>;
  if (!n.audiences?.length) return null;
  return <p className="info-for muted small">Pour : {n.audiences.map((a) => a.label).join(", ")}</p>;
}

/** Le message : ses premières lignes seulement s'il est long, et tout si on le touche. */
function Body({ n, open: first }: { n: News; open: boolean }) {
  const [open, setOpen] = useState(first);
  const [long, setLong] = useState(false);
  const text = useRef<HTMLParagraphElement>(null);
  useLayoutEffect(() => {
    const p = text.current;
    if (!p || open) return;
    const measure = () => setLong(p.scrollHeight > p.clientHeight + 1);
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [open, n.body]);
  return (
    <>
      {n.body && (
        <p ref={text} className={`news-body${open ? "" : " court"}${long && !open ? " suite" : ""}`} onClick={long && !open ? () => setOpen(true) : undefined}>
          {n.body}
        </p>
      )}
      {long && <button type="button" className="link" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Réduire" : "Lire la suite"}</button>}
      <PhotoCarousel photos={n.images ?? []} />
      {n.documents?.map((d) => <DocLink key={d.id} d={d} />)}
      {n.pinned && n.pinned_until && (
        <p className="muted small">Épinglée à l'accueil jusqu'au {fmtDay(n.pinned_until)} {fmtTime(n.pinned_until)}</p>
      )}
    </>
  );
}

/** « Supprimer » sur mes infos ; « Retirer » pour un valideur (Com int) ou un admin sur celle d'un autre. */
function Moderate({ n, onRemoved }: { n: News; onRemoved?: () => void }) {
  const me = useMe();
  const [busy, setBusy] = useState(false);
  const mine = n.author?.username === me.username;
  if (!onRemoved || !n.can_edit) return null;
  async function remove() {
    if (!window.confirm(`${mine ? "Supprimer" : "Retirer"} l'infal'ss « ${n.title} » pour tout le monde ?`)) return;
    setBusy(true);
    try {
      await api(`news/${n.id}`, { method: "DELETE" });
      onRemoved?.();
    } finally {
      setBusy(false);
    }
  }
  return <button className="link danger" disabled={busy} onClick={remove}>{mine ? "Supprimer" : "Retirer"}</button>;
}

/** « J'aime » : bascule tout de suite, puis prend le total du serveur. */
function Like({ n }: { n: News }) {
  const [state, setState] = useState({ likes: n.likes, liked: n.liked });
  const [busy, setBusy] = useState(false);
  if (n.status !== "published") return null;
  async function toggle() {
    const before = state;
    setBusy(true);
    setState({ liked: !before.liked, likes: before.likes + (before.liked ? -1 : 1) });
    try {
      setState(await api<{ likes: number; liked: boolean }>(`news/${n.id}/like`, { method: before.liked ? "DELETE" : "POST" }));
    } catch {
      setState(before);
    } finally {
      setBusy(false);
    }
  }
  return (
    <button className={`like${state.liked ? " on" : ""}`} aria-pressed={state.liked} aria-label="J'aime" disabled={busy} onClick={toggle}>
      <Icon name="heart" size={20} />{state.likes > 0 && state.likes}
    </button>
  );
}

/** Une infal'ss dans le fil : photo, qui (avec sa certification), objet, message, photos, PDF, tags, j'aime. */
export default function InfoCard({ n, target, onRemoved, onEdit, onTag }: {
  n: News; target?: boolean; onRemoved?: () => void;
  /** « Modifier » et « Supprimer », sur mes infos. */
  onEdit?: (id: number) => void;
  /** Toucher un tag : ne montrer que lui. */
  onTag?: (key: string) => void;
}) {
  const mine = n.author?.username === useMe().username;
  return (
    <article id={`info-${n.id}`} className={`post${target ? " target" : ""}`}>
      {n.pinned && <p className="post-pin"><Icon name="pin" size={14} /> Épinglée</p>}
      <Avatar who={n.author} />
      <div className="post-body">
        <p className="post-who">
          <b>{authorLine(n) || "Ancien PG"}</b>
          {n.boolss && <><CertBadge color={n.boolss.color} /><RolePill b={n.boolss} /></>}
          <time className="muted small" dateTime={n.created_at}>· {fmtAgo(n.created_at)}</time>
          {n.author?.proms && <span className="post-proms">KIN {n.author.proms}</span>}
        </p>
        <h3>{n.title}</h3>
        <AudienceLine n={n} />
        <Status p={n} />
        <Body n={n} open={!!target} />
        {n.tags?.length > 0 && <div className="tags">{n.tags.map((t) => <TagChip key={t.key} tag={t} onClick={onTag && (() => onTag(t.key))} />)}</div>}
        <div className="post-foot">
          <Like n={n} />
          {mine && n.can_edit && onEdit && <button type="button" className="link" onClick={() => onEdit(n.id)}>Modifier</button>}
          <Moderate n={n} onRemoved={onRemoved} />
        </div>
      </div>
    </article>
  );
}
