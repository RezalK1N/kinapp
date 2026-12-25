import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

// En dev, l'API Django tourne sur :7746 et Vite lui passe /api, /media et /admin.
const backend = process.env.KINAPP_BACKEND ?? "http://127.0.0.1:7746";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      // Enregistrement fait dans src/pwa.ts (vérification au retour dans l'appli, rechargement).
      injectRegister: false,
      includeAssets: ["favicon.ico", "favicon-96.png", "apple-touch-icon.png"],
      manifest: {
        id: "/?xlvi",
        name: "Kinapp",
        short_name: "Kinapp",
        description: "L'appli de la rez : infos, agenda et services.",
        lang: "fr",
        start_url: "/",
        display: "standalone",
        background_color: "#081426",
        theme_color: "#081426",
        icons: [
          { src: "pwa-192.png", sizes: "192x192", type: "image/png" },
          { src: "pwa-512.png", sizes: "512x512", type: "image/png" },
          { src: "pwa-512-maskable.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        cacheId: "kinapp-xlvi",
        // La nouvelle version prend la main tout de suite. À dire ici : le plugin ne le fait
        // seul que si `injectRegister` est « auto », sinon elle attend que tout soit fermé.
        skipWaiting: true,
        clientsClaim: true,
        // Réception et clic des notifications push (public/push-sw.js).
        importScripts: ["push-sw.js"],
        // La caisse légère (public/comptoir) est une page à part : ni gardée ni remplacée par l'appli.
        globIgnores: ["**/node_modules/**/*", "comptoir/**"],
        // L'API, l'admin et les médias ne passent jamais par le cache de l'appli.
        navigateFallbackDenylist: [/^\/api\//, /^\/admin/, /^\/media\//, /^\/static\//, /^\/office\//, /^\/comptoir/],
      },
    }),
  ],
  server: {
    port: 4677,
    proxy: {
      "/api": backend,
      "/media": backend,
      "/admin": backend,
      "/static": backend,
    },
  },
});
