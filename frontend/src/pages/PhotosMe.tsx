import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, type FoundPage, type MyFace } from "../api";
import Camera from "../components/Camera";
import { useApi } from "../hooks";
import { Viewer } from "./Photos";

const MAX_MB = 8; // comme KINAPP_INFO_IMAGE_MAX_MB côté serveur

/** « Phot'ss | Mes photos », montré seulement aux PG autorisés par un admin. */
export function PhotoTabs({ mine }: { mine: boolean }) {
  return (
    <nav className="ph-tabs" aria-label="Rubriques des photos">
      <Link to="/photos" aria-current={mine ? undefined : "page"}>Albums</Link>
      <Link to="/photos/moi" aria-current={mine ? "page" : undefined}>Mes photos</Link>
    </nav>
  );
}

const STATE = {
  "": "",
  pending: "Un admin doit vérifier que c'est bien toi sur ces photos. Dès que c'est fait, la recherche démarre toute seule et l'heure de fin s'affiche ici.",
  accepted: "",
  refused: "Tes photos n'ont pas été acceptées et elles sont effacées. Tu peux en remettre d'autres, de face et bien éclairées.",
};

/** « vers 18h30 », « demain vers 9h », « lundi vers 9h » : arrondi aux dix minutes au-dessus. */
export function around(iso: string) {
  const step = 10 * 60_000;
  const d = new Date(Math.ceil(new Date(iso).getTime() / step) * step);
  const time = `vers ${d.getHours()}h${d.getMinutes() ? String(d.getMinutes()).padStart(2, "0") : ""}`;
  const midnight = new Date();
  midnight.setHours(0, 0, 0, 0);
  const days = Math.floor((d.getTime() - midnight.getTime()) / 86_400_000);
  if (days <= 0) return time;
  if (days === 1) return `demain ${time}`;
  return `${d.toLocaleDateString("fr-FR", days < 7 ? { weekday: "long" } : { day: "numeric", month: "long" })} ${time}`;
}

const nb = (n: number) => n.toLocaleString("fr-FR");

/** Avancement de la recherche, puis les photos trouvées (elles arrivent au fur et à mesure). */
function MyFolder({ search }: { search: NonNullable<MyFace["search"]> }) {
  const [photos, setPhotos] = useState<FoundPage["photos"]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [undo, setUndo] = useState<number | null>(null);
  const [originals, setOriginals] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  const load = useCallback((offset: number) => {
    api<FoundPage>(`photos/moi/trouvees?offset=${offset}`)
      .then((d) => {
        setPhotos((old) => (offset ? [...old, ...d.photos.filter((x) => !old.some((y) => y.id === x.id))] : d.photos));
        setTotal(d.total);
        setNext(d.next);
      })
      .catch((e: Error) => setFailed(e.message));
  }, []);
  // Relu à chaque avancée, sauf si une photo est ouverte ou la liste déjà dépliée (elle sauterait sous le doigt).
  const busy = open !== null || photos.length > 60;
  useEffect(() => {
    if (!busy) load(0);
  }, [load, search.left, busy]);
  useEffect(() => {
    api<{ originals: boolean }>("photos/albums").then((d) => setOriginals(d.originals)).catch(() => {});
  }, []);

  const drop = (id: number) => {
    setPhotos((old) => old.filter((x) => x.id !== id));
    setTotal((t) => (t === null ? t : t - 1));
    setOpen(null);
  };
  const notMe = async (id: number) => {
    setFailed(null);
    try {
      await api(`photos/moi/trouvees/${id}`, { method: "POST" });
      drop(id);
      setUndo(id);
    } catch (e) {
      setFailed((e as Error).message);
    }
  };
  const back = async () => {
    try {
      await api(`photos/moi/trouvees/${undo}`, { method: "DELETE" });
      setUndo(null);
      load(0);
    } catch (e) {
      setFailed((e as Error).message);
    }
  };

  const { total: all, left, alive, eta } = search;
  const done = Math.max(0, all - left);
  return (
    <section>
      {all === 0 ? (
        <p className="cv-note" role="status">Aucun album n'est encore ouvert à la recherche. Dès qu'un admin en choisit, elle démarre toute seule.</p>
      ) : left > 0 ? (
        <div className="cv-note" role="status">
          <p><b>{alive && eta ? `Ton dossier sera prêt ${around(eta)}.` : "La recherche est en pause."}</b></p>
          <p>
            {alive ? "On te cherche dans" : "Elle reprendra toute seule. Il reste à te chercher dans"} {nb(all)} phot'ss.
            {" "}Celles où tu es s'affichent ici au fur et à mesure, et tu reçois une notification à la fin si tu les as activées.
          </p>
          <progress className="pi-bar" max={all} value={done} aria-label="Avancement de la recherche" />
        </div>
      ) : (
        <p className="muted small">Recherche finie dans {nb(all)} phot'ss. Les prochaines sont cherchées toutes seules.</p>
      )}
      {total !== null && total > 0 && <h2 className="h-small">{nb(total)} phot'ss de toi</h2>}
      {undo !== null && <p role="status" className="small">Photo retirée de ton dossier. <button type="button" className="link" onClick={back}>Annuler</button></p>}
      <ul className="ph-grid">
        {photos.map((p, i) => (
          <li key={p.id}>
            <button type="button" className="ph-cell" onClick={() => setOpen(i)} aria-label={`Ouvrir ${p.name}, ${p.album.title}`}>
              <img src={p.thumb} alt="" loading="lazy" width={p.w} height={p.h} />
            </button>
          </li>
        ))}
      </ul>
      {next !== null && <p><button type="button" className="btn ghost" onClick={() => load(next)}>Afficher la suite</button></p>}
      {total === 0 && left === 0 && all > 0 && <p className="cv-note">Aucune photo de toi trouvée pour l'instant.</p>}
      {left === 0 && all > 0 && (
        <p className="muted small">L'algorithme en rate, surtout de profil ou dans le noir. S'il se trompe de personne, ouvre la photo et touche « Ce n'est pas moi ».</p>
      )}
      {failed && <p className="error" role="alert">{failed}</p>}
      {open !== null && photos[open] && (
        <Viewer
          photos={photos}
          index={open}
          originals={originals}
          onIndex={(i) => {
            setOpen(i);
            if (next !== null && i >= photos.length - 5) load(next);
          }}
          onClose={() => setOpen(null)}
          onRemoved={drop}
          onNotMe={notMe}
        />
      )}
    </section>
  );
}

/** Photos de référence du PG pour la reconnaissance des visages (docs/mes-photos.md).
 *  Si le texte de l'accord change, changer aussi CONSENT_VERSION dans backend/photos/faces.py. */
export default function PhotosMe() {
  const { data: loaded, error } = useApi<MyFace>("photos/moi");
  const [fresh, setFresh] = useState<MyFace | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [camera, setCamera] = useState(false);
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const previews = useMemo(() => files.map((f) => URL.createObjectURL(f)), [files]);
  useEffect(() => () => previews.forEach((u) => URL.revokeObjectURL(u)), [previews]);

  const me = fresh ?? loaded;
  // Tant que quelque chose avance côté serveur (vérification, recherche), on regarde toutes les 20 secondes.
  const waiting = me?.status === "pending" || (me?.search?.left ?? 0) > 0;
  useEffect(() => {
    if (!waiting) return;
    const t = setInterval(() => {
      if (!document.hidden) api<MyFace>("photos/moi").then(setFresh).catch(() => {});
    }, 20_000);
    return () => clearInterval(t);
  }, [waiting]);
  if (error) return <div className="page"><h1>Mes photos</h1><p className="error">{error}</p><Link to="/photos">Retour aux albums</Link></div>;
  if (!me) return <div className="page"><h1>Mes photos</h1><p className="muted">Chargement…</p></div>;
  const ready = me.status === "accepted" && !me.outdated;
  const room = me.status === "accepted" ? 0 : me.max - me.photos.length - files.length;
  const missing = me.min - me.photos.length - files.length;

  const pick = (list: FileList | File[] | null) => {
    setFailed(null);
    const chosen = Array.from(list ?? []);
    const good = chosen.filter((f) => f.size <= MAX_MB * 1024 * 1024);
    if (good.length < chosen.length) setFailed(`${MAX_MB} Mo au plus par photo.`);
    else if (good.length > room) setFailed(`${me.max} photos au plus.`);
    setFiles([...files, ...good.slice(0, room)]);
  };
  const run = async (go: () => Promise<MyFace>) => {
    setBusy(true);
    setFailed(null);
    try {
      setFresh(await go());
      return true;
    } catch (e) {
      setFailed((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const send = async (e: FormEvent) => {
    e.preventDefault();
    const body = new FormData();
    files.forEach((f) => body.append("images", f));
    body.append("consent", "true");
    if (await run(() => api<MyFace>("photos/moi", { method: "POST", body }))) {
      setFiles([]);
      setOk(false);
    }
  };
  const drop = (id: number) => run(() => api<MyFace>(`photos/moi/${id}`, { method: "DELETE" }));
  const dropAll = async () => {
    if (window.confirm("Retirer ton accord ? Tes photos de référence, l'empreinte de ton visage et ton dossier seront effacés tout de suite. Les albums ne changent pas.")) await run(() => api<MyFace>("photos/moi", { method: "DELETE" }));
  };

  return (
    <div className="page">
      <h1>Mes photos</h1>
      <PhotoTabs mine />
      {me.search && <MyFolder search={me.search} />}
      {!ready && !me.outdated && (
        <>
          <p>
            Ajoute {me.min} à {me.max} photos de ton visage, et Kinapp retrouve les phot'ss où tu es dans les albums.
            Avec 3 ou 4 photos, il en retrouve plus.
          </p>
          <ul className="pi-tips">
            <li>De face, bien éclairé, visage net.</li>
            <li>Seul sur la photo, sans lunettes de soleil ni masque.</li>
            <li>Prises à des jours différents, si possible hors des albums de Kinapp.</li>
          </ul>
        </>
      )}
      {me.outdated && (
        <p className="cv-note" role="status">La recherche est ouverte. Tes photos sont déjà validées : il manque seulement ton accord au nouveau texte pour la lancer.</p>
      )}
      {STATE[me.status] && !(me.status === "pending" && me.photos.length < me.min) && <p className="cv-note" role="status">{STATE[me.status]}</p>}
      {me.photos.length > 0 && me.photos.length < me.min && (
        <p className="cv-note" role="status">Il manque {me.min - me.photos.length} photo pour qu'un admin puisse valider.</p>
      )}
      {me.photos.length > 0 && (
        <section>
          <h2 className="h-small">Mes photos de référence</h2>
          <ul className="pi-grid">
            {me.photos.map((p, i) => (
              <li key={p.id}>
                <img src={p.url} alt={`Photo de référence ${i + 1}`} />
                <button type="button" className="link danger" disabled={busy} aria-label={`Effacer la photo ${i + 1}`} onClick={() => drop(p.id)}>Effacer</button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {(room > 0 || files.length > 0 || me.outdated) && (
        <form onSubmit={send} className="pi-form">
          {files.length > 0 && (
            <ul className="pi-grid">
              {files.map((f, i) => (
                <li key={previews[i]}>
                  <img src={previews[i]} alt={f.name} />
                  <button type="button" className="link" aria-label={`Enlever ${f.name}`} onClick={() => setFiles(files.filter((x) => x !== f))}>Enlever</button>
                </li>
              ))}
            </ul>
          )}
          {room > 0 && (
            <div className="ph-row pi-add">
              <button type="button" className="btn ghost" disabled={busy} onClick={() => setCamera(true)}>Prendre une photo</button>
              <label className="btn ghost pi-pick">
                Choisir dans ma galerie
                <input type="file" accept="image/*" multiple disabled={busy} onChange={(e) => { pick(e.target.files); e.target.value = ""; }} />
              </label>
            </div>
          )}
          {(files.length > 0 || me.outdated) && (
            <>
              <div className="pi-consent">
                <label className="check">
                  <input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} />
                  J'accepte que Kinapp calcule l'empreinte de mon visage à partir de ces photos, et s'en serve pour me chercher dans les albums choisis par les admins.
                </label>
                <ul className="muted small">
                  <li>Ce sont des photos de moi, et de personne d'autre.</li>
                  <li>Un admin les regarde une fois pour vérifier. Ensuite Kinapp calcule l'empreinte et efface ces photos.</li>
                  <li>L'empreinte est chiffrée sur le serveur de l'asso. Rien ne part ailleurs. Moi seul vois mon dossier dans Kinapp.</li>
                  <li>Je ne verrai que des photos d'albums auxquels j'ai déjà accès.</li>
                  <li>Je peux tout effacer ici à tout moment, et l'accord est à redonner tous les ans. Refuser ne change rien au reste de Kinapp.</li>
                </ul>
              </div>
              {missing > 0 && !me.outdated && <p className="muted small">Encore {missing} photo au moins.</p>}
              <button className="btn go" disabled={!ok || busy || (missing > 0 && !me.outdated)}>
                {busy ? "Envoi…" : me.outdated ? "Lancer la recherche" : "Envoyer mes photos"}
              </button>
            </>
          )}
        </form>
      )}
      {camera && <Camera onPhoto={(f) => pick([f])} onClose={() => setCamera(false)} />}
      {failed && <p className="error" role="alert">{failed}</p>}
      {(me.photos.length > 0 || ready) && (
        <p>
          {ready && <span className="muted small">Pour changer de photos de référence, efface tout et recommence. </span>}
          <button type="button" className="link danger" disabled={busy} onClick={dropAll}>Tout effacer et retirer mon accord</button>
        </p>
      )}
    </div>
  );
}
