import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { AuthProvider } from "./auth";
import App from "./App";
import "./styles.css";
import "./charte.css";
import "./votes.css";
import "./surveys.css";
import { setupPwaUpdates } from "./pwa";

setupPwaUpdates();

console.info("%cKinapp", "color:#6cc4ff;font:700 20px system-ui", "· XLVI");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <App />
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
);
