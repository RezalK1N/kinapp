import { Link } from "react-router-dom";
import type { Service } from "../api";
import Icon from "../components/Icon";
import ServiceTile from "../components/ServiceTile";
import { useApi } from "../hooks";

// Pages de Kinapp qui étaient dans la barre du bas avant le 2026-12-11 (Rézal).
// Elles comptent comme l'onglet Services pour la barre et le balayage.
export const SERVICE_PAGES = [
  { to: "/photos", label: "Photos", icon: "photo", sub: "Albums de la rez" },
  { to: "/cvis", label: "C'vis", icon: "cvis", sub: "Carte et stock" },
  { to: "/recharger", label: "Recharger", icon: "card", sub: "Compte Kfet, HelloAsso" },
  { to: "/machines", label: "Machines", icon: "machines", sub: "Machines à laver" },
  { to: "/annuaire", label: "Annuaire", icon: "book", sub: "Bucque, fam's, prom's" },
  { to: "/arbre", label: "Arbre de fam's", icon: "tree", sub: "Ta fam's, de 210 à aujourd'hui" },
];

export default function Services() {
  const { data, error } = useApi<Service[]>("services");
  // Un lien de l'admin qui pointe vers une de ces pages ferait doublon.
  const links = data?.filter((s) => !SERVICE_PAGES.some((p) => p.to === s.url));
  return (
    <div className="page">
      <h1>Services</h1>
      <div className="tiles">
        {SERVICE_PAGES.map((p) => (
          <Link key={p.to} className="tile" to={p.to}>
            <Icon name={p.icon} />
            <div>
              <div className="tile-name">{p.label}</div>
              <div className="muted small">{p.sub}</div>
            </div>
          </Link>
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
