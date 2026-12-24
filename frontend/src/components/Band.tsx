import type { ReactNode } from "react";
import type { Me } from "../api";

/** Bandeau bleu en tête de l'Accueil et du Compte : photo, bucque et fam's, nom, identifiant. */
export default function Band({ me, title, avatar }: { me: Me; title: string; avatar: ReactNode }) {
  return (
    <header className="band">
      {avatar}
      <div className="band-txt">
        <h1>{title}</h1>
        <p><b>{me.first_name} {me.last_name}</b></p>
        <p>Identifiant niki : {me.username}</p>
      </div>
      {me.proms && <span className="band-proms">KIN {me.proms}</span>}
    </header>
  );
}
