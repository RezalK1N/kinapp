import { Link } from "react-router-dom";
import type { Me, Service } from "../api";
import { useMe } from "../auth";
import Icon from "../components/Icon";
import ServiceTile from "../components/ServiceTile";
import { useApi } from "../hooks";

// Pages de Kinapp qui étaient dans la barre du bas avant le 2026-12-11 (Rézal).
// Elles comptent comme l'onglet Services pour la barre et le balayage.
export const SERVICE_PAGES = [
  { to: "/drive", label: "Drive", icon: "drive", sub: "Dossiers de tes boquettes" },
  { to: "/notes", label: "Notes", icon: "grade", sub: "Tes notes sur Lise" },
  { to: "/moyennes", label: "Moyennes", icon: "average", sub: "Ta moyenne par UE" },
  { to: "/absences", label: "Absences", icon: "absence", sub: "Tes absences sur Lise" },
  { to: "/photos", label: "Photos", icon: "photo", sub: "Albums de la rez" },
  { to: "/cvis", label: "C'vis", icon: "cvis", sub: "Carte et stock" },
  { to: "/recharger", label: "Recharger", icon: "card", sub: "Compte Kfet, HelloAsso" },
  { to: "/machines", label: "Machines", icon: "machines", sub: "Machines à laver" },
  { to: "/annuaire", label: "Annuaire", icon: "book", sub: "Bucque, fam's, prom's" },
  { to: "/arbre", label: "Arbre de fam's", icon: "tree", sub: "Ta fam's, de 210 à aujourd'hui" },
];

// Sites externes de la rez (2026-12-16, demande de Rézal) : ouverts dans un nouvel onglet.
export const EXTERNAL_PAGES = [
  { href: "https://promoam.rezal.fr", label: "Promoam", icon: "school", sub: "Promoam" },
  { href: "https://zachine.rezal.fr", label: "Imprimante", icon: "printer", sub: "zachine.rezal.fr" },
  {
    href: "https://cinoche.kin:32400/web/index.html#!/media/fe6c1c48aba4c585b849e28f5e419b403e3f327e/com.plexapp.plugins.library?source=9",
    label: "Plex",
    icon: "plex",
    sub: "Films et séries",
  },
  { href: "https://drive.rezal.fr", label: "Drive Synology", icon: "drive", sub: "Interface complète du NAS" },
  { href: "https://niki.rezal.fr", label: "Wifi", icon: "wifi", sub: "niki.rezal.fr" },
];

/** La page Administration s'ouvre pour qui gère quelque chose : une permission, ou son association (Zident). */
export const canAdminister = (me: Me) => me.admin_perms.some((p) => p !== "pin") || me.managed_associations.length > 0;

export default function Services() {
  const me = useMe();
  const { data, error } = useApi<Service[]>("services");
  // Un lien de l'admin qui pointe vers une de ces pages ferait doublon.
  const links = data?.filter(
    (s) => !SERVICE_PAGES.some((p) => p.to === s.url) && !EXTERNAL_PAGES.some((p) => p.href === s.url),
  );
  return (
    <div className="page">
      <h1>Services</h1>
      <div className="tiles">
        {me.can_caisse && (
          <Link className="tile priv" to="/caisse">
            <Icon name="kfet" />
            <div>
              <div className="tile-name">Nouveau site Kfet</div>
              <div className="muted small">En test, team Rézal</div>
            </div>
          </Link>
        )}
        {canAdminister(me) && (
          <Link className="tile priv" to="/gestion">
            <Icon name="shield" />
            <div>
              <div className="tile-name">{me.admin_perms.some((p) => p !== "pin") ? "Administration" : "Mon association"}</div>
              <div className="muted small">{me.admin_perms.some((p) => p !== "pin") ? "Rôles, canaux, journal" : "Qui publie pour elle"}</div>
            </div>
          </Link>
        )}
        {SERVICE_PAGES.map((p) => (
          <Link key={p.to} className="tile" to={p.to}>
            <Icon name={p.icon} />
            <div>
              <div className="tile-name">{p.label}</div>
              <div className="muted small">{p.sub}</div>
            </div>
          </Link>
        ))}
        {EXTERNAL_PAGES.map((p) => (
          <a key={p.href} className="tile" href={p.href} target="_blank" rel="noopener noreferrer">
            <Icon name={p.icon} />
            <div>
              <div className="tile-name">{p.label}</div>
              <div className="muted small">{p.sub}</div>
            </div>
          </a>
        ))}
      </div>
      {error && <p className="error">{error}</p>}
      {!!links?.length && (
        <>
          <h2 className="h-small svc-sep">Liens</h2>
          <div className="tiles">{links.map((s) => <ServiceTile key={s.id} s={s} />)}</div>
          <p className="muted small legend">
            <span className="lg priv" /> visible grâce à tes droits <span className="lg soon" /> bientôt
          </p>
        </>
      )}
    </div>
  );
}
