import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useMe } from "../auth";
import type { Me } from "../api";
import Icon from "./Icon";

/** Champs que chaque PG doit remplir (Rézal, 2026-12-11). Bucque, fam's et prom's comptent
 * remplies si niki ou la Kfet les donnent déjà (valeurs « effectives » de /api/me). */
const REQUIRED: { key: keyof Me; label: string }[] = [
  { key: "bucque", label: "bucque" },
  { key: "fams", label: "fam's" },
  { key: "proms", label: "prom's" },
  { key: "kgibs", label: "kgib's" },
];

export function missingFields(me: Me): string[] {
  return REQUIRED.filter((f) => !String(me[f.key] ?? "").trim()).map((f) => f.label);
}

const LISE_LATER = "kinapp-lise-later"; // date du dernier « Plus tard »
const LISE_FIRST = "kinapp-lise-first"; // première ouverture vue sans identifiant
const LISE_DELAY_MS = 2 * 86400_000; // première invitation 2 jours après la première visite
const LISE_AGAIN_MS = 5 * 86400_000; // puis tous les 5 jours après un « Plus tard »

/** Faut-il inviter à saisir l'identifiant Lise ? Jamais à la toute première ouverture
 * (le PG a déjà la demande de notifications), puis de temps en temps. */
function liseDue(now = Date.now()): boolean {
  let first = Number(localStorage.getItem(LISE_FIRST) || 0);
  if (!first) {
    first = now;
    localStorage.setItem(LISE_FIRST, String(now));
  }
  if (now - first < LISE_DELAY_MS) return false;
  const later = Number(localStorage.getItem(LISE_LATER) || 0);
  return now - later > LISE_AGAIN_MS;
}

/** Îlots en haut de l'écran :
 * - « Complète ton profil » tant que bucque, fam's, prom's ou kgib's manque ; impossible à
 *   fermer, il disparaît de lui-même une fois tout enregistré ;
 * - sinon, de temps en temps, l'invitation à saisir l'identifiant Lise (refermable). */
export default function ProfileNudge() {
  const me = useMe();
  const { pathname } = useLocation();
  const onProfile = pathname === "/profil";
  const missing = missingFields(me);
  const [liseOpen, setLiseOpen] = useState(() => !me.lise_id && liseDue());

  if (missing.length) {
    const text = (
      <>
        <span className="isl-text">
          <strong>Complète ton profil</strong>
          <span className="isl-sub">Il manque : {missing.join(", ")}</span>
        </span>
      </>
    );
    // Sur le Profil, le formulaire est juste dessous : l'îlot rappelle seulement ce qui manque.
    return onProfile ? (
      <a className="island" href="#mes-infos" role="status">{text}<Icon name="user" /></a>
    ) : (
      <Link className="island" to="/profil#mes-infos" role="status">{text}<span className="isl-go" aria-hidden="true">›</span></Link>
    );
  }

  if (!liseOpen || me.lise_id || onProfile) return null;
  const later = () => {
    localStorage.setItem(LISE_LATER, String(Date.now()));
    setLiseOpen(false);
  };
  return (
    <div className="island soft" role="status">
      <Link className="isl-text" to="/profil#mes-cours" onClick={later}>
        <strong>Tes cours dans l'Agenda</strong>
        <span className="isl-sub">Ajoute ton identifiant Lise dans ton profil</span>
      </Link>
      <button className="isl-close" onClick={later} aria-label="Plus tard">×</button>
    </div>
  );
}
