import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type PhotoAlbumPage, type PhotoAlbums, type PhotoFolder, type PhotoItem } from "../api";
import Icon from "../components/Icon";
import SearchBox from "../components/SearchBox";
import { useApi } from "../hooks";
import { matches } from "../text";
import { PhotoTabs } from "./PhotosMe";

// Pastels de la charte : chaque album et chaque dossier garde la sienne.
const TINTS = ["#8fc8f0", "#ffcc33", "#ff9d7a", "#4be39a", "#c3a6ff", "#6cc4ff", "#ffb3d1", "#d7e86b", "#e8d5b0"];
const tint = (id: number) => ({ "--tint": TINTS[id % TINTS.length] }) as CSSProperties;

export const fmtDate = (d: string | null) =>
  d ? new Date(d).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" }) : "";

/** Albums publiés que le PG peut voir, rangés dans les dossiers des phot'ss.
 * `/photos` = racine, `/photos/dossier/:fid` = un dossier. */
export default function Photos() {
  const { fid } = useParams();
  const folderId = fid ? Number(fid) : null;
  const { data, error } = useApi<PhotoAlbums>("photos/albums");
  const folders = data?.folders ?? [];
  const here = folders.find((f) => f.id === folderId) ?? null;
  const trail: PhotoFolder[] = [];
  for (let f = here; f && !trail.includes(f); f = folders.find((x) => x.id === f!.parent) ?? null) trail.unshift(f);
  // Une recherche regarde dans tous les dossiers, pas seulement celui qui est ouvert.
  const [q, setQ] = useState("");
  const all = q.trim() !== "";
  const subs = folders.filter((f) => (all ? matches(q, f.title) : f.parent === folderId));
  const albums = (data?.albums ?? []).filter((a) => all ? matches(q, a.title, fmtDate(a.date)) : (folderId === null ? a.folder === null || !folders.some((f) => f.id === a.folder) : a.folder === folderId));
  const lost = data && folderId !== null && !here;
  return (
    <div className="page">
      <div className="ph-head">
        <h1>{here ? here.title : "Phot'ss"}</h1>
        {data?.can_manage && <Link to="/photos/gestion" className="btn ghost sm">Gérer</Link>}
      </div>
      {data?.faces && folderId === null && <PhotoTabs mine={false} />}
      {folderId !== null && (
        <nav className="ph-trail small" aria-label="Dossiers">
          <Link to="/photos">Phot'ss</Link>
          {trail.slice(0, -1).map((f) => (
            <span key={f.id}> › <Link to={`/photos/dossier/${f.id}`}>{f.title}</Link></span>
          ))}
        </nav>
      )}
      {folderId === null && (
        <p className="muted small">Les albums des phot'ss, réservés aux PG connectés. Ne les republie pas ailleurs sans l'accord des personnes.</p>
      )}
      {!!data?.albums.length && <SearchBox value={q} onChange={setQ} placeholder="Chercher un album" />}
      {error && <p className="error">{error}</p>}
      {data && !data.available && <p className="cv-note small">L'onglet Photos n'est pas encore branché.</p>}
      {lost && <p className="cv-note small">Ce dossier n'existe plus ou ne contient rien pour toi. <Link to="/photos">Retour aux photos</Link></p>}
      {data && data.available && !lost && subs.length === 0 && albums.length === 0 && (
        <p className="cv-note small">{all ? "Aucun album à ce nom." : "Aucun album publié pour l'instant."}</p>
      )}
      {subs.length > 0 && (
        <ul className="ph-folders">
          {subs.map((f) => (
            <li key={f.id}>
              <Link to={`/photos/dossier/${f.id}`} className="ph-folder" style={tint(f.id)}>
                <span className="ph-folder-ico" aria-hidden="true" />
                <span className="ph-folder-title">{f.title}</span>
                <span className="muted small">{f.albums} album{f.albums > 1 ? "s" : ""}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {albums.length > 0 && (
        <ul className="ph-albums">
          {albums.map((a) => (
            <li key={a.id}>
              <Link to={`/photos/${a.id}`} className="ph-album">
                <div className="ph-cover" style={tint(a.id)}>{a.cover ? <img src={a.cover} alt="" loading="lazy" /> : <Icon name="photo" size={34} />}</div>
                <div className="ph-album-title">{a.title}</div>
                <div className="muted small">
                  {[fmtDate(a.date), `${a.count} phot'ss`].filter(Boolean).join(" · ")}
                </div>
                {a.proms && a.proms.length > 0 && <div className="ph-proms small">Visible par {a.proms.join(", ")}</div>}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Un album : grille de miniatures chargée au fil du défilement, puis vue en grand. */
export function PhotoAlbum() {
  const { id } = useParams();
  const [title, setTitle] = useState("");
  const [folder, setFolder] = useState<number | null>(null);
  const [total, setTotal] = useState<number | null>(null);
  const [photos, setPhotos] = useState<PhotoItem[]>([]);
  const [next, setNext] = useState<number | null>(0);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [originals, setOriginals] = useState(false);
  const busy = useRef(false);
  const sentinel = useRef<HTMLDivElement>(null);

  const loadMore = useCallback(() => {
    if (busy.current || next === null) return;
    busy.current = true;
    api<PhotoAlbumPage>(`photos/albums/${id}?offset=${next}`)
      .then((d) => {
        setTitle(d.album.title);
        setFolder(d.album.folder);
        setTotal(d.total);
        setPhotos((p) => [...p, ...d.photos.filter((x) => !p.some((y) => y.id === x.id))]);
        setNext(d.next);
      })
      .catch((e: Error) => (setError(e.message), setNext(null)))
      .finally(() => (busy.current = false));
  }, [id, next]);

  useEffect(() => {
    api<PhotoAlbums>("photos/albums").then((d) => setOriginals(d.originals)).catch(() => {});
  }, []);

  useEffect(() => {
    const el = sentinel.current;
    if (!el) return;
    const obs = new IntersectionObserver((e) => e[0].isIntersecting && loadMore(), { rootMargin: "800px" });
    obs.observe(el);
    return () => obs.disconnect();
  }, [loadMore]);

  const removed = (pid: number) => {
    setPhotos((p) => p.filter((x) => x.id !== pid));
    setTotal((t) => (t === null ? t : t - 1));
    setOpen(null);
  };

  return (
    <div className="page">
      <Link to={folder ? `/photos/dossier/${folder}` : "/photos"} className="muted small ph-back">← Albums</Link>
      <h1>{title || "Album"}</h1>
      {total !== null && <p className="muted small">{total} phot'ss</p>}
      {error && <p className="error">{error}</p>}
      <ul className="ph-grid">
        {photos.map((p, i) => (
          <li key={p.id}>
            <button type="button" className="ph-cell" onClick={() => setOpen(i)} aria-label={`Ouvrir ${p.name}`}>
              <img src={p.thumb} alt="" loading="lazy" width={p.w} height={p.h} />
            </button>
          </li>
        ))}
      </ul>
      <div ref={sentinel} className="ph-sentinel">{next !== null && !error && <span className="muted small">Chargement…</span>}</div>
      {open !== null && photos[open] && (
        <Viewer
          photos={photos}
          index={open}
          originals={originals}
          onIndex={(i) => {
            setOpen(i);
            if (i >= photos.length - 5) loadMore();
          }}
          onClose={() => setOpen(null)}
          onRemoved={removed}
        />
      )}
    </div>
  );
}

export function Viewer({ photos, index, originals, onIndex, onClose, onRemoved, onNotMe }: {
  photos: PhotoItem[];
  index: number;
  originals: boolean;
  onIndex: (i: number) => void;
  onClose: () => void;
  onRemoved: (id: number) => void;
  /** Dans « Mes photos » seulement. */
  onNotMe?: (id: number) => void;
}) {
  const p = photos[index];
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const touch = useRef<number | null>(null);
  const prev = () => index > 0 && onIndex(index - 1);
  const nxt = () => index < photos.length - 1 && onIndex(index + 1);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (asking) return;
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowLeft") prev();
      if (e.key === "ArrowRight") nxt();
    };
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  });

  useEffect(() => {
    // Précharge la suivante pour que le balayage soit instantané.
    const n = photos[index + 1];
    if (n) new Image().src = n.large;
    setAsking(false);
    setErr(null);
  }, [index, photos]);

  const ask = async () => {
    try {
      await api(`photos/${p.id}/retrait`, { method: "POST", json: { reason } });
      onRemoved(p.id);
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  return (
    <div className="ph-viewer" role="dialog" aria-modal="true" aria-label={p.name} data-swipe="local"
      onTouchStart={(e) => (touch.current = e.touches[0].clientX)}
      onTouchEnd={(e) => {
        if (touch.current === null) return;
        const dx = e.changedTouches[0].clientX - touch.current;
        touch.current = null;
        if (dx > 50) prev();
        if (dx < -50) nxt();
      }}>
      <div className="ph-bar">
        <span className="small">{index + 1} / {photos.length}</span>
        <button type="button" className="ph-icon" onClick={onClose} aria-label="Fermer">✕</button>
      </div>
      <div className="ph-stage" onClick={(e) => e.target === e.currentTarget && onClose()}>
        {index > 0 && <button type="button" className="ph-nav left" onClick={prev} aria-label="Précédente">‹</button>}
        <img key={p.id} src={p.large} alt="" />
        {index < photos.length - 1 && <button type="button" className="ph-nav right" onClick={nxt} aria-label="Suivante">›</button>}
      </div>
      <div className="ph-actions">
        {asking ? (
          <div className="ph-ask">
            <p className="small">La photo sera masquée tout de suite pour tout le monde, puis vérifiée par les phot'ss. Le motif est facultatif.</p>
            <textarea value={reason} maxLength={500} rows={2} placeholder="Motif (facultatif)" onChange={(e) => setReason(e.target.value)} />
            {err && <p className="error small">{err}</p>}
            <div className="ph-row">
              <button type="button" className="btn" onClick={ask}>Masquer cette photo</button>
              <button type="button" className="btn ghost" onClick={() => setAsking(false)}>Annuler</button>
            </div>
          </div>
        ) : (
          <div className="ph-row">
            {originals && <a className="btn go" href={`/api/photos/${p.id}/original`} download>Télécharger l'original</a>}
            {onNotMe && <button type="button" className="btn ghost" onClick={() => onNotMe(p.id)}>Ce n'est pas moi</button>}
            <button type="button" className="btn ghost" onClick={() => setAsking(true)}>Demander le retrait</button>
          </div>
        )}
      </div>
    </div>
  );
}
