import type { ReactNode } from "react";
import type { Me } from "../api";
import Logo from "./Logo";

/** Bandeau bleu en tête de l'Accueil et du Compte : photo, titre avec la prom's en face, nom, identifiant.
 *  `logo` : l'emblème de l'association, sur le Compte. */
export default function Band({ me, title, avatar, logo }: { me: Me; title: ReactNode; avatar: ReactNode; logo?: boolean }) {
  return (
    <header className="band">
      {avatar}
      <div className="band-txt">
        <div className="band-h">
          <h1>{title}</h1>
          {me.proms && <span className="band-proms">KIN {me.proms}</span>}
        </div>
        <p className="band-nom">{me.first_name} {me.last_name}</p>
        <p>Identifiant niki : {me.username}</p>
      </div>
      {logo && <Logo size={62} />}
    </header>
  );
}
