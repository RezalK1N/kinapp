import { useEffect, useState } from "react";
import { useApi } from "../hooks";
import { enablePush, isIos, isStandalone, permission, pushSupported, syncPush, type PushConfig } from "../push";
import Icon from "./Icon";

const LATER = "kinapp-notif-later"; // date du dernier « Plus tard »
const IOS_HINT = "kinapp-notif-ios-hint";
const ASK_AGAIN_MS = 3 * 86400_000;

/** Demande d'activer les notifications à la première ouverture (et de nouveau 3 jours
 * après un « Plus tard »). Sur iPhone hors écran d'accueil, explique comment installer. */
export default function NotifPrompt() {
  const config = useApi<PushConfig>("push/config");
  const [open, setOpen] = useState(false);
  const [iosHint, setIosHint] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const c = config.data;
    if (!c?.enabled) return;
    if (pushSupported()) {
      if (permission() === "granted") {
        syncPush(c.public_key).catch(() => undefined);
        return;
      }
      const later = Number(localStorage.getItem(LATER) || 0);
      setOpen(permission() === "default" && Date.now() - later > ASK_AGAIN_MS);
    } else if (isIos() && !isStandalone()) {
      setIosHint(!localStorage.getItem(IOS_HINT));
    }
  }, [config.data]);

  const enable = async () => {
    if (!config.data) return;
    setBusy(true);
    setError(null);
    try {
      const perm = await enablePush(config.data.public_key);
      if (perm === "default") localStorage.setItem(LATER, String(Date.now()));
      setOpen(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const later = () => {
    localStorage.setItem(LATER, String(Date.now()));
    setOpen(false);
  };

  if (iosHint) {
    return (
      <div className="card notif-hint" role="status">
        <p>
          <strong>Pour recevoir les notifs sur iPhone</strong>, ajoute Kinapp à l'écran d'accueil : bouton Partager
          puis « Sur l'écran d'accueil », et ouvre Kinapp depuis là.
        </p>
        <button className="btn ghost sm" onClick={() => { localStorage.setItem(IOS_HINT, "1"); setIosHint(false); }}>OK</button>
      </div>
    );
  }
  if (!open) return null;
  return (
    <div className="notif-veil" role="dialog" aria-modal="true" aria-labelledby="notif-title">
      <div className="card notif-ask">
        <span className="notif-bell"><Icon name="bell" size={30} /></span>
        <h2 id="notif-title">Active les notifications</h2>
        <p>
          Kinapp te prévient à chaque nouvelle info de la rez : coupures, soirées, Kfet… Les infos épinglées
          arrivent avec une notification spéciale.
        </p>
        <p className="muted small">Tu choisis lesquelles recevoir (toutes, seulement les épinglées, aucune) dans ton Profil.</p>
        {error && <p className="error">{error}</p>}
        <button className="btn" onClick={enable} disabled={busy}>Activer les notifications</button>
        <button className="link" onClick={later}>Plus tard</button>
      </div>
    </div>
  );
}
