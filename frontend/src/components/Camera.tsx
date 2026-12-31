import { useEffect, useRef, useState } from "react";
import Bubble from "./Bubble";

/** Prendre une photo de soi dans Kinapp (caméra avant du téléphone ou webcam). Rien n'est envoyé ici :
 *  la photo est rendue à la page. Permise par `Permissions-Policy: camera=(self)` (frontend/Caddyfile). */
export default function Camera({ onPhoto, onClose }: { onPhoto: (f: File) => void; onClose: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let stream: MediaStream | null = null;
    let left = false;
    const stop = () => stream?.getTracks().forEach((t) => t.stop());
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: false, video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 960 } },
        });
        if (left || !video.current) return stop(); // fermée pendant la demande d'autorisation
        video.current.srcObject = stream;
        await video.current.play();
      } catch (e) {
        if (left) return;
        setError((e as Error).name === "NotAllowedError"
          ? "Kinapp n'a pas accès à la caméra. Autorise-la pour ce site dans les réglages du navigateur, ou choisis une photo dans ta galerie."
          : "La caméra ne répond pas. Ferme les autres applis qui l'utilisent, ou choisis une photo dans ta galerie.");
      }
    })();
    return () => {
      left = true;
      stop();
    };
  }, []);

  const shoot = () => {
    const v = video.current!;
    const c = document.createElement("canvas");
    c.width = v.videoWidth;
    c.height = v.videoHeight;
    c.getContext("2d")!.drawImage(v, 0, 0); // l'aperçu est en miroir, pas la photo
    c.toBlob((b) => {
      if (!b) return setError("La photo n'a pas pu être prise. Réessaie.");
      onPhoto(new File([b], `photo-${Date.now()}.jpg`, { type: "image/jpeg" }));
      onClose();
    }, "image/jpeg", 0.92);
  };

  return (
    <Bubble label="Prendre une photo" onClose={onClose}>
      <h2 className="bulle-titre">Prendre une photo</h2>
      {error ? <p className="error" role="alert">{error}</p> : (
        <>
          <video ref={video} className="cam-video" muted playsInline onLoadedData={() => setReady(true)} />
          <p className="muted small">Regarde la caméra, visage bien éclairé et seul à l'image.</p>
        </>
      )}
      <div className="ph-row cam-row">
        {!error && <button type="button" className="btn go" disabled={!ready} onClick={shoot}>{ready ? "Prendre la photo" : "Ouverture de la caméra…"}</button>}
        <button type="button" className="btn ghost" onClick={onClose}>{error ? "Fermer" : "Annuler"}</button>
      </div>
    </Bubble>
  );
}
