import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, type MyFace } from "../api";
import Camera from "../components/Camera";
import { useApi } from "../hooks";

const MAX_MB = 8; // comme KINAPP_INFO_IMAGE_MAX_MB côté serveur

/** « Phot'ss | Mes photos », montré seulement aux PG choisis pour l'essai. */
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
  pending: "Un admin doit vérifier que c'est bien toi sur ces photos.",
  accepted: "Photos validées. Elles serviront au prochain essai. Les photos où tu apparais ne s'affichent pas encore ici.",
  refused: "Un admin a refusé tes photos et elles ont été effacées. Tu peux en remettre d'autres.",
};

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
  if (error) return <div className="page"><h1>Mes photos</h1><p className="error">{error}</p><Link to="/photos">Retour aux albums</Link></div>;
  if (!me) return <div className="page"><h1>Mes photos</h1><p className="muted">Chargement…</p></div>;
  const room = me.max - me.photos.length - files.length;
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
    if (window.confirm("Retirer ton accord et effacer toutes tes photos de référence ?")) await run(() => api<MyFace>("photos/moi", { method: "DELETE" }));
  };

  return (
    <div className="page">
      <h1>Mes photos</h1>
      <PhotoTabs mine />
      <p>
        Ajoute {me.min} à {me.max} photos de toi : elles apprennent à l'algorithme à te reconnaître dans les albums.
        C'est un essai, réservé à quelques PG.
      </p>
      <ul className="pi-tips">
        <li>De face, bien éclairé, visage net.</li>
        <li>Seul sur la photo, sans lunettes de soleil ni masque.</li>
        <li>Prises à des jours différents, si possible hors des albums de Kinapp.</li>
      </ul>
      {me.status && !(me.status === "pending" && me.photos.length < me.min) && <p className="cv-note" role="status">{STATE[me.status]}</p>}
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
      {(room > 0 || files.length > 0) && (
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
          {files.length > 0 && (
            <>
              <div className="pi-consent">
                <label className="check">
                  <input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} />
                  J'accepte que Kinapp calcule l'empreinte de mon visage à partir de ces photos, pour chercher où j'apparais dans un album d'essai.
                </label>
                <ul className="muted small">
                  <li>Ce sont des photos de moi, et de personne d'autre.</li>
                  <li>Un admin les regarde une fois pour vérifier. Ensuite, elles ne sont plus visibles dans Kinapp que par moi.</li>
                  <li>Elles sont chiffrées sur le serveur de l'asso. Rien ne part ailleurs. La copie faite pour l'essai est effacée à la fin.</li>
                  <li>Je peux tout effacer ici à tout moment. Sinon, elles sont effacées au bout de {me.keep_days} jours. Refuser ne change rien au reste de Kinapp.</li>
                </ul>
              </div>
              {missing > 0 && <p className="muted small">Encore {missing} photo au moins.</p>}
              <button className="btn go" disabled={!ok || busy || missing > 0}>{busy ? "Envoi…" : "Envoyer mes photos"}</button>
            </>
          )}
        </form>
      )}
      {camera && <Camera onPhoto={(f) => pick([f])} onClose={() => setCamera(false)} />}
      {failed && <p className="error" role="alert">{failed}</p>}
      {me.photos.length > 0 && <p><button type="button" className="link danger" disabled={busy} onClick={dropAll}>Tout effacer et retirer mon accord</button></p>}
    </div>
  );
}
