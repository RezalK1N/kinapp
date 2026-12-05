// Notifications push (Web Push). Le navigateur demande toujours l'autorisation lui-même :
// on la demande à la première ouverture (NotifPrompt), puis le réglage est dans le Profil.
import { api } from "./api";

export type PushConfig = { enabled: boolean; public_key: string; devices: number };

export const pushSupported = () =>
  typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

export const isIos = () => /iPhone|iPad|iPod/.test(navigator.userAgent);

export const isStandalone = () =>
  window.matchMedia("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone === true;

export const permission = (): NotificationPermission | "unsupported" =>
  pushSupported() ? Notification.permission : "unsupported";

function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const pad = "=".repeat((4 - (base64url.length % 4)) % 4);
  const raw = atob((base64url + pad).replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

function sameKey(a: ArrayBuffer | null | undefined, b: Uint8Array): boolean {
  if (!a) return false;
  const x = new Uint8Array(a);
  return x.length === b.length && x.every((v, i) => v === b[i]);
}

/** Le service worker, ou une erreur claire s'il n'est pas là (mode dev, navigateur privé…). */
async function registration(): Promise<ServiceWorkerRegistration> {
  const timeout = new Promise<never>((_, reject) =>
    setTimeout(() => reject(new Error("Le service de l'appli n'est pas prêt, recharge la page.")), 6000),
  );
  return Promise.race([navigator.serviceWorker.ready, timeout]);
}

export async function currentSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null;
  return (await registration()).pushManager.getSubscription();
}

/** Abonne cet appareil (et l'enregistre côté serveur). Demande l'autorisation si besoin :
 * à appeler depuis un clic (obligatoire sur iPhone). */
export async function enablePush(publicKey: string): Promise<NotificationPermission> {
  const perm = Notification.permission === "granted" ? "granted" : await Notification.requestPermission();
  if (perm !== "granted") return perm;
  const reg = await registration();
  const key = keyBytes(publicKey);
  let sub = await reg.pushManager.getSubscription();
  if (sub && !sameKey(sub.options.applicationServerKey, key)) {
    await sub.unsubscribe(); // clés VAPID changées sur le serveur
    sub = null;
  }
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
  await api("push/subscribe", { method: "POST", json: sub.toJSON() });
  return "granted";
}

/** Coupe les notifications sur cet appareil seulement. */
export async function disablePushHere(): Promise<void> {
  const sub = await currentSubscription();
  if (!sub) return;
  await api("push/unsubscribe", { method: "POST", json: { endpoint: sub.endpoint } }).catch(() => undefined);
  await sub.unsubscribe();
}

/** À l'ouverture : si l'autorisation est déjà donnée, (ré)enregistre l'abonnement de cet
 * appareil. Le navigateur peut le renouveler, et un appareil peut changer de compte. */
export async function syncPush(publicKey: string): Promise<void> {
  if (permission() !== "granted") return;
  if (localStorage.getItem(OFF_HERE) === "1") return; // coupé à la main sur cet appareil
  await enablePush(publicKey);
}

/** Mémorise « coupé sur cet appareil » pour ne pas le réactiver à l'ouverture suivante. */
export const OFF_HERE = "kinapp-push-off";
