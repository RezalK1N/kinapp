import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  api,
  type ManageAlbum,
  type ManageAlbumPage,
  type ManageFolder,
  type ManagePhoto,
  type PhotosOverview,
  type RemovalItem,
} from "../api";
import { useApi } from "../hooks";
import { fmtDate } from "./Photos";

/** « Soirées › P2 » pour chaque dossier, triés dans l'ordre de l'arbre. */
function folderPaths(folders: ManageFolder[]): { id: number; label: string; depth: number }[] {
  const out: { id: number; label: string; depth: number }[] = [];
  const walk = (parent: number | null, prefix: string, depth: number, seen: Set<number>) => {
    for (const f of folders.filter((x) => x.parent === parent)) {
      if (seen.has(f.id)) continue;
      seen.add(f.id);
      const label = prefix ? `${prefix} › ${f.title}` : f.title;
      out.push({ id: f.id, label, depth });
      walk(f.id, label, depth + 1, seen);
    }
  };
  walk(null, "", 0, new Set());
  return out;
}

const fmtWhen = (d: string | null) =>
  d ? new Date(d).toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "jamais";

/** Page « Gérer » de l'onglet Photos, pour les phot'ss et les admins. */
export default function PhotosManage() {
  const { data, error, reload } = useApi<PhotosOverview>("photos/gestion");
  const [filter, setFilter] = useState<"all" | "on" | "off">("all");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [showRemovals, setShowRemovals] = useState(false);
  const paths = useMemo(() => folderPaths(data?.folders ?? []), [data]);
  const pathOf = (id: number | null) => paths.find((p) => p.id === id)?.label ?? "";

  const refresh = async () => {
    setMsg(null);
    try {
      await api("photos/gestion/actualiser", { method: "POST" });
      setMsg("Actualisation demandée : elle démarre dans la minute.");
      reload();
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  if (error) return <div className="page"><h1>Gérer les photos</h1><p className="error">{error}</p></div>;
  if (!data) return <div className="page"><h1>Gérer les photos</h1><p className="muted">Chargement…</p></div>;

  const norm = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const albums = data.albums.filter(
    (a) => (filter === "all" || (filter === "on") === a.visible) && (!q || norm(`${a.title} ${a.path}`).includes(norm(q))),
  );

  return (
    <div className="page pm">
      <Link to="/photos" className="muted small ph-back">← Photos</Link>
      <h1>Gérer les photos</h1>
      <p className="muted small">
        Réservé aux phot'ss et aux admins. Les albums sont les dossiers du Drive des phot'ss : pour ajouter des photos,
        dépose-les dans le dossier sur le Drive, elles arrivent ici à la prochaine actualisation. Kinapp ne modifie rien sur le Drive.
      </p>

      <div className="card pm-status">
        <div>
          <div className="small">Dernière actualisation : {fmtWhen(data.last_run)}</div>
          <div className="muted small">
            {data.refresh_requested ? "Actualisation demandée, en attente." : "Automatique toutes les heures."}
          </div>
        </div>
        <button type="button" className="btn sm" onClick={refresh} disabled={!data.nas}>Actualiser</button>
        {msg && <p className="small pm-msg">{msg}</p>}
      </div>

      {data.removals > 0 && !showRemovals && (
        <button type="button" className="card pm-alert" onClick={() => setShowRemovals(true)}>
          <strong>{data.removals} demande{data.removals > 1 ? "s" : ""} de retrait</strong> à traiter
          <span className="muted small"> · Voir</span>
        </button>
      )}
      {showRemovals && <Removals onChange={reload} onClose={() => setShowRemovals(false)} />}
      {data.removals === 0 && !showRemovals && (
        <p className="small"><button type="button" className="link" onClick={() => setShowRemovals(true)}>Demandes de retrait traitées</button></p>
      )}

      <Folders folders={data.folders} paths={paths} onChange={reload} />

      <h2>Albums</h2>
      <div className="seg three">
        {([["all", "Tous"], ["on", "Publiés"], ["off", "Cachés"]] as const).map(([k, label]) => (
          <button key={k} type="button" className={filter === k ? "on" : ""} onClick={() => setFilter(k)}>
            {label} ({data.albums.filter((a) => k === "all" || (k === "on") === a.visible).length})
          </button>
        ))}
      </div>
      <input type="search" placeholder="Chercher un album" value={q} onChange={(e) => setQ(e.target.value)} className="pm-search" />
      <ul className="pm-albums">
        {albums.map((a) => (
          <li key={a.id} className={`pm-album${open === a.id ? " open" : ""}`}>
            <button type="button" className="pm-album-row" onClick={() => setOpen(open === a.id ? null : a.id)}
              aria-expanded={open === a.id}>
              <span className="pm-thumb">{a.cover && <img src={a.cover} alt="" loading="lazy" />}</span>
              <span className="pm-album-main">
                <span className="pm-album-title">{a.title}</span>
                <span className="muted small">
                  {[a.folder ? pathOf(a.folder) : null, fmtDate(a.date), `${a.count} photo${a.count > 1 ? "s" : ""}`]
                    .filter(Boolean).join(" · ")}
                </span>
                <span className="pm-tags">
                  <span className={`pm-tag ${a.visible ? "on" : "off"}`}>{a.visible ? "Publié" : "Caché"}</span>
                  {a.visible && <span className="pm-tag">{a.proms.length ? a.proms.join(", ") : "Tout le monde"}</span>}
                  {a.hidden > 0 && <span className="pm-tag">{a.hidden} masquée{a.hidden > 1 ? "s" : ""}</span>}
                  {a.missing && <span className="pm-tag warn">Absent du Drive</span>}
                </span>
              </span>
            </button>
            {open === a.id && (
              <AlbumEditor album={a} paths={paths} choices={data.proms_choices} onSaved={reload} />
            )}
          </li>
        ))}
        {albums.length === 0 && <li className="muted small">Aucun album.</li>}
      </ul>
    </div>
  );
}

function Folders({ folders, paths, onChange }: {
  folders: ManageFolder[];
  paths: { id: number; label: string; depth: number }[];
  onChange: () => void;
}) {
  const [title, setTitle] = useState("");
  const [parent, setParent] = useState("");
  const [edit, setEdit] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await api("photos/gestion/dossiers", { method: "POST", json: { title, parent: parent ? Number(parent) : null } });
      setTitle("");
      onChange();
    } catch (x) {
      setErr((x as Error).message);
    }
  };

  return (
    <section className="pm-folders">
      <h2>Dossiers</h2>
      <p className="muted small">
        Pour ranger les albums dans l'onglet (un dossier peut en contenir d'autres). Un dossier n'apparaît que pour les PG
        qui peuvent voir au moins un de ses albums.
      </p>
      {paths.length > 0 && (
        <ul className="pm-folder-list">
          {paths.map((p) => {
            const f = folders.find((x) => x.id === p.id)!;
            return (
              <li key={p.id} style={{ paddingLeft: `${p.depth * 18}px` }}>
                {edit === p.id ? (
                  <FolderEdit folder={f} paths={paths} onDone={() => (setEdit(null), onChange())} />
                ) : (
                  <div className="pm-folder-row">
                    <span className="ph-folder-ico sm" aria-hidden="true" />
                    <span className="pm-folder-name">{f.title}</span>
                    <button type="button" className="link small" onClick={() => setEdit(p.id)}>Modifier</button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <form className="pm-new" onSubmit={create}>
        <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Nouveau dossier" maxLength={200} required />
        {paths.length > 0 && (
          <select value={parent} onChange={(e) => setParent(e.target.value)} aria-label="Dans le dossier">
            <option value="">À la racine</option>
            {paths.map((p) => <option key={p.id} value={p.id}>Dans {p.label}</option>)}
          </select>
        )}
        <button className="btn sm">Créer</button>
      </form>
      {err && <p className="error small">{err}</p>}
    </section>
  );
}

function FolderEdit({ folder, paths, onDone }: {
  folder: ManageFolder;
  paths: { id: number; label: string; depth: number }[];
  onDone: () => void;
}) {
  const [title, setTitle] = useState(folder.title);
  const [parent, setParent] = useState(folder.parent ? String(folder.parent) : "");
  const [order, setOrder] = useState(String(folder.order));
  const [err, setErr] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const self = paths.find((p) => p.id === folder.id)?.label ?? "";
  // Pas dans lui-même ni dans un de ses sous-dossiers.
  const options = paths.filter((p) => p.id !== folder.id && !p.label.startsWith(`${self} › `));

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await api(`photos/gestion/dossiers/${folder.id}`, {
        method: "PATCH", json: { title, parent: parent ? Number(parent) : null, order: Number(order) || 0 },
      });
      onDone();
    } catch (x) {
      setErr((x as Error).message);
    }
  };
  const remove = async () => {
    try {
      await api(`photos/gestion/dossiers/${folder.id}`, { method: "DELETE" });
      onDone();
    } catch (x) {
      setErr((x as Error).message);
    }
  };

  return (
    <form className="form pm-folder-edit" onSubmit={save}>
      <label>Titre<input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} required /></label>
      <div className="row">
        <label>Rangé dans
          <select value={parent} onChange={(e) => setParent(e.target.value)}>
            <option value="">La racine</option>
            {options.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        </label>
        <label className="pm-order">Ordre<input type="number" inputMode="numeric" value={order} onChange={(e) => setOrder(e.target.value)} /></label>
      </div>
      {err && <p className="error small">{err}</p>}
      <div className="row">
        <button className="btn sm">Enregistrer</button>
        <button type="button" className="btn ghost sm" onClick={onDone}>Annuler</button>
        {confirm ? (
          <button type="button" className="btn danger sm" onClick={remove}>Oui, supprimer</button>
        ) : (
          <button type="button" className="btn ghost sm" onClick={() => setConfirm(true)}>Supprimer</button>
        )}
      </div>
      {confirm && <p className="muted small">Ses albums et sous-dossiers remontent d'un cran. Aucune photo n'est supprimée.</p>}
    </form>
  );
}

function AlbumEditor({ album, paths, choices, onSaved }: {
  album: ManageAlbum;
  paths: { id: number; label: string }[];
  choices: string[];
  onSaved: () => void;
}) {
  const [title, setTitle] = useState(album.title);
  const [date, setDate] = useState(album.date ?? "");
  const [folder, setFolder] = useState(album.folder ? String(album.folder) : "");
  const [visible, setVisible] = useState(album.visible);
  const [restricted, setRestricted] = useState(album.proms.length > 0);
  const [proms, setProms] = useState<string[]>(album.proms);
  const [other, setOther] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const offered = [...new Set([...choices, ...proms])].sort().reverse();
  const toggle = (p: string) => setProms((l) => (l.includes(p) ? l.filter((x) => x !== p) : [...l, p]));

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setOk(null);
    const list = restricted ? proms : [];
    if (restricted && list.length === 0) {
      setErr("Coche au moins une prom's, ou choisis « Tout le monde ».");
      return;
    }
    try {
      await api(`photos/gestion/albums/${album.id}`, {
        method: "PATCH",
        json: { title, date: date || null, folder: folder ? Number(folder) : null, visible, proms: list },
      });
      setOk(visible && !album.visible ? "Publié. Les photos arrivent dans quelques minutes." : "Enregistré.");
      onSaved();
    } catch (x) {
      setErr((x as Error).message);
    }
  };

  return (
    <form className="form pm-editor" onSubmit={save}>
      <p className="muted small pm-path">Drive : {album.path}</p>
      <label>Titre<input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} required /></label>
      <div className="row">
        <label>Date<input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
        <label>Dossier
          <select value={folder} onChange={(e) => setFolder(e.target.value)}>
            <option value="">Aucun (racine)</option>
            {paths.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        </label>
      </div>
      <label className="check"><input type="checkbox" checked={visible} onChange={(e) => setVisible(e.target.checked)} /> Publié dans l'onglet Photos</label>
      <fieldset className="pin-box">
        <legend>Visible par</legend>
        <label className="check"><input type="radio" name={`v${album.id}`} checked={!restricted} onChange={() => setRestricted(false)} /> Tout le monde (y compris les prom's à venir)</label>
        <label className="check"><input type="radio" name={`v${album.id}`} checked={restricted} onChange={() => setRestricted(true)} /> Seulement certaines prom's</label>
        {restricted && (
          <div className="pm-proms">
            {offered.map((p) => (
              <label key={p} className="check pm-prom"><input type="checkbox" checked={proms.includes(p)} onChange={() => toggle(p)} /> {p}</label>
            ))}
            <span className="pm-other">
              <input value={other} onChange={(e) => setOther(e.target.value.replace(/\D/g, "").slice(0, 3))} inputMode="numeric" placeholder="Autre" aria-label="Autre prom's" />
              <button type="button" className="btn ghost sm" disabled={other.length !== 3}
                onClick={() => (setProms((l) => [...new Set([...l, other])]), setOther(""))}>Ajouter</button>
            </span>
            <p className="muted small">Les PG sans prom's renseignée ne voient que les albums ouverts à tout le monde.</p>
          </div>
        )}
      </fieldset>
      {err && <p className="error small">{err}</p>}
      {ok && <p className="ok small">{ok}</p>}
      <div className="row">
        <button className="btn sm">Enregistrer</button>
        <Link to={`/photos/gestion/${album.id}`} className="btn ghost sm">Photos de l'album</Link>
      </div>
    </form>
  );
}

function Removals({ onChange, onClose }: { onChange: () => void; onClose: () => void }) {
  const { data, error, reload } = useApi<{ pending: RemovalItem[]; done: RemovalItem[] }>("photos/gestion/retraits");
  const [err, setErr] = useState<string | null>(null);
  const decide = async (id: number, action: "accept" | "refuse") => {
    setErr(null);
    try {
      await api(`photos/gestion/retraits/${id}`, { method: "POST", json: { action } });
      reload();
      onChange();
    } catch (x) {
      setErr((x as Error).message);
    }
  };
  const label = { pending: "à traiter", accepted: "retirée", refused: "remise en ligne" };
  return (
    <section className="card pm-removals">
      <div className="pm-removals-head">
        <h2>Demandes de retrait</h2>
        <button type="button" className="link small" onClick={onClose}>Fermer</button>
      </div>
      <p className="muted small">
        La photo est masquée dès la demande. « Retirer » la laisse masquée (le fichier reste sur le Drive), « Remettre » la
        republie. Le nom de qui a demandé n'est pas affiché.
      </p>
      {(error || err) && <p className="error small">{error || err}</p>}
      {data?.pending.length === 0 && <p className="small">Rien à traiter.</p>}
      <ul className="pm-rr">
        {data?.pending.map((r) => (
          <li key={r.id}>
            <span className="pm-thumb lg">{r.thumb && <img src={r.thumb} alt="" />}</span>
            <span className="pm-rr-main">
              <span className="small"><strong>{r.album}</strong> · {fmtWhen(r.created_at)}</span>
              <span className="small">{r.reason ? `« ${r.reason} »` : <span className="muted">Sans motif</span>}</span>
              <span className="row">
                <button type="button" className="btn sm" onClick={() => decide(r.id, "accept")}>Retirer</button>
                <button type="button" className="btn ghost sm" onClick={() => decide(r.id, "refuse")}>Remettre</button>
              </span>
            </span>
          </li>
        ))}
      </ul>
      {data && data.done.length > 0 && (
        <details className="pm-done">
          <summary className="small">Déjà traitées ({data.done.length})</summary>
          <ul className="pm-rr">
            {data.done.map((r) => (
              <li key={r.id}>
                <span className="pm-thumb">{r.thumb && <img src={r.thumb} alt="" />}</span>
                <span className="pm-rr-main small">
                  <span>{r.album} · {label[r.status]} le {fmtWhen(r.handled_at)}</span>
                  {r.reason && <span className="muted">« {r.reason} »</span>}
                  {r.status === "accepted" && (
                    <span><button type="button" className="link small" onClick={() => decide(r.id, "refuse")}>Remettre en ligne</button></span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

/** Photos d'un album (même non publié) : masquer, remettre, choisir la couverture. */
export function PhotosManageAlbum() {
  const { id } = useParams();
  const [album, setAlbum] = useState<ManageAlbum | null>(null);
  const [photos, setPhotos] = useState<ManagePhoto[]>([]);
  const [total, setTotal] = useState(0);
  const [waiting, setWaiting] = useState(0);
  const [next, setNext] = useState<number | null>(0);
  const [err, setErr] = useState<string | null>(null);
  const [onlyHidden, setOnlyHidden] = useState(false);
  const busy = useRef(false);
  const sentinel = useRef<HTMLDivElement>(null);

  const loadMore = useCallback(() => {
    if (busy.current || next === null) return;
    busy.current = true;
    api<ManageAlbumPage>(`photos/gestion/albums/${id}?offset=${next}`)
      .then((d) => {
        setAlbum(d.album);
        setTotal(d.total);
        setWaiting(d.waiting);
        setPhotos((p) => [...p, ...d.photos.filter((x) => !p.some((y) => y.id === x.id))]);
        setNext(d.next);
      })
      .catch((e: Error) => (setErr(e.message), setNext(null)))
      .finally(() => (busy.current = false));
  }, [id, next]);

  useEffect(() => {
    const el = sentinel.current;
    if (!el) return;
    const obs = new IntersectionObserver((e) => e[0].isIntersecting && loadMore(), { rootMargin: "800px" });
    obs.observe(el);
    return () => obs.disconnect();
  }, [loadMore]);

  const setHidden = async (p: ManagePhoto, hidden: boolean) => {
    setErr(null);
    try {
      await api(`photos/gestion/photos/${p.id}`, { method: "PATCH", json: { hidden } });
      setPhotos((l) => l.map((x) => (x.id === p.id ? { ...x, hidden, removal: hidden && x.removal } : x)));
      setAlbum((a) => a && { ...a, hidden: a.hidden + (hidden ? 1 : -1), cover_id: hidden && a.cover_id === p.id ? null : a.cover_id });
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const setCover = async (p: ManagePhoto) => {
    setErr(null);
    try {
      const a = await api<ManageAlbum>(`photos/gestion/albums/${id}`, { method: "PATCH", json: { cover: p.id } });
      setAlbum((old) => old && { ...old, cover_id: a.cover_id, cover: a.cover });
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  const shown = onlyHidden ? photos.filter((p) => p.hidden) : photos;
  return (
    <div className="page pm">
      <Link to="/photos/gestion" className="muted small ph-back">← Gérer les photos</Link>
      <h1>{album?.title ?? "Album"}</h1>
      {album && (
        <p className="muted small">
          {album.visible ? "Publié" : "Caché"} · {album.visible ? (album.proms.length ? `visible par ${album.proms.join(", ")}` : "tout le monde") : "personne ne le voit"}
          {" · "}{total} photo{total > 1 ? "s" : ""}{album.hidden > 0 && `, dont ${album.hidden} masquée${album.hidden > 1 ? "s" : ""}`}
          {waiting > 0 && ` · ${waiting} en cours de préparation`}
        </p>
      )}
      {!album?.visible && waiting > 0 && (
        <p className="cv-note small">Les photos d'un album caché ne sont préparées qu'une fois publié.</p>
      )}
      <p className="muted small">★ = couverture de l'album. Une photo masquée disparaît pour tout le monde ; le fichier reste sur le Drive.</p>
      {album && album.hidden > 0 && (
        <label className="check small"><input type="checkbox" checked={onlyHidden} onChange={(e) => setOnlyHidden(e.target.checked)} /> Seulement les photos masquées</label>
      )}
      {err && <p className="error">{err}</p>}
      <ul className="ph-grid pm-grid">
        {shown.map((p) => (
          <li key={p.id} className={p.hidden ? "is-hidden" : ""}>
            <a href={p.large} target="_blank" rel="noreferrer" className="ph-cell" aria-label={`Voir ${p.name}`}>
              <img src={p.thumb} alt="" loading="lazy" width={p.w} height={p.h} />
            </a>
            {p.removal && <span className="pm-badge">Retrait demandé</span>}
            {!p.removal && p.hidden && <span className="pm-badge">Masquée</span>}
            <span className="pm-tools">
              <button type="button" onClick={() => setHidden(p, !p.hidden)}>{p.hidden ? "Remettre" : "Masquer"}</button>
              {!p.hidden && (
                <button type="button" className={album?.cover_id === p.id ? "on" : ""} onClick={() => setCover(p)}
                  aria-label="Mettre en couverture" title="Mettre en couverture">★</button>
              )}
            </span>
          </li>
        ))}
      </ul>
      <div ref={sentinel} className="ph-sentinel">{next !== null && !err && <span className="muted small">Chargement…</span>}</div>
    </div>
  );
}
