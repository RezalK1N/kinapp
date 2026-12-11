import { registerSW } from "virtual:pwa-register";

/**
 * Mises à jour de l'appli installée (PWA), sans action de l'utilisateur.
 *
 * Le service worker prend la main tout de suite (skipWaiting + clientsClaim), mais une
 * appli installée reste ouverte en arrière-plan et ne recharge jamais seule : elle gardait
 * l'ancien code. Ici :
 *  - on cherche une nouvelle version à chaque retour dans l'appli (et à l'ouverture) ;
 *  - quand le nouveau service worker prend la main, la page se recharge une fois.
 * Pas de vérification en tâche de fond : le rechargement ne tombe donc pas en pleine
 * saisie d'une publication, il suit l'ouverture de l'appli.
 */
export function setupPwaUpdates() {
  if (!("serviceWorker" in navigator)) return;

  // Première installation : pas de rechargement, il n'y a pas d'ancienne version.
  const hadController = !!navigator.serviceWorker.controller;
  let reloading = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (!hadController || reloading) return;
    reloading = true;
    window.location.reload();
  });

  registerSW({
    immediate: true,
    onRegisteredSW(_url, registration) {
      if (!registration) return;
      const check = () => {
        if (document.visibilityState === "visible") registration.update().catch(() => {});
      };
      document.addEventListener("visibilitychange", check);
      window.addEventListener("focus", check);
      check();
    },
  });
}
