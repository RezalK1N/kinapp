import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

// En dev, l'API Django tourne sur :8000 et Vite lui passe /api, /media et /admin.
const backend = process.env.KINAPP_BACKEND ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["icon.svg", "apple-touch-icon.png"],
      manifest: {
        name: "Kinapp",
        short_name: "Kinapp",
        description: "L'appli de la rez : actus, agenda et services.",
        lang: "fr",
        start_url: "/",
        display: "standalone",
        background_color: "#ffffff",
        theme_color: "#e3120b",
        icons: [
          { src: "pwa-192.png", sizes: "192x192", type: "image/png" },
          { src: "pwa-512.png", sizes: "512x512", type: "image/png" },
          { src: "pwa-512-maskable.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        // L'API, l'admin et les médias ne passent jamais par le cache de l'appli.
        navigateFallbackDenylist: [/^\/api\//, /^\/admin/, /^\/media\//, /^\/static\//],
      },
    }),
  ],
  server: {
    proxy: {
      "/api": backend,
      "/media": backend,
      "/admin": backend,
      "/static": backend,
    },
  },
});
