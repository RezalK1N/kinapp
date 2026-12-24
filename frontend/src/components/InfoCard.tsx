import { useState } from "react";
import { Link } from "react-router-dom";
import { api, type News } from "../api";
import { useMe } from "../auth";
import { fmtAgo, fmtDay, fmtTime } from "../format";
import Avatar from "./Avatar";
import { CertBadge, RolePill } from "./Cert";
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
      {n.body && <p className="news-body">{n.body}</p>}
      <PhotoCarousel photos={n.images ?? []} />
      {n.pinned && n.pinned_until && (
        <p className="muted small">Épinglée à l'accueil jusqu'au {fmtDay(n.pinned_until)} {fmtTime(n.pinned_until)}</p>
      )}
    </>
  );
}

/** « Retirer » pour un valideur (Com int) ou un admin, sur l'info d'un autre. L'auteur gère
 *  les siennes avec « Modifier » (page Publier). */
function Moderate({ n, onRemoved }: { n: News; onRemoved?: () => void }) {
  const me = useMe();
  const [busy, setBusy] = useState(false);
  if (!onRemoved || !n.can_edit || n.author?.username === me.username) return null;
  async function remove() {
    if (!window.confirm(`Retirer l'infal'ss « ${n.title} » pour tout le monde ?`)) return;
    setBusy(true);
    try {
      await api(`news/${n.id}`, { method: "DELETE" });
      onRemoved?.();
    } finally {
      setBusy(false);
    }
  }
  return <button className="link danger" disabled={busy} onClick={remove}>Retirer</button>;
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

/** Où en est ma proposition (onglet Mes publications). */
function Status({ n }: { n: News }) {
  if (n.status === "pending") return <p className="pub-status pending">En attente de validation{n.pending_for?.length ? ` (${n.pending_for.join(", ")})` : ""}</p>;
  if (n.status === "refused") return <p className="pub-status refused">Refusée{n.review_note ? ` : « ${n.review_note} »` : ""}</p>;
  return null;
}

/** Une infal'ss dans le fil : photo, qui (avec sa certification), objet, message, photos, j'aime. */
export default function InfoCard({ n, target, onRemoved }: { n: News; target?: boolean; onRemoved?: () => void }) {
  const me = useMe();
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
        <Status n={n} />
        <Body n={n} />
        <div className="post-foot">
          <Like n={n} />
          {n.can_edit && n.author?.username === me.username && <Link className="link" to={`/publier?info=${n.id}`}>Modifier</Link>}
          <Moderate n={n} onRemoved={onRemoved} />
        </div>
      </div>
    </article>
  );
}
