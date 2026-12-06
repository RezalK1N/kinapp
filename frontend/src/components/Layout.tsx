import { NavLink, Outlet } from "react-router-dom";
import { useMe } from "../auth";
import Icon from "./Icon";
import NotifPrompt from "./NotifPrompt";

export default function Layout() {
  const me = useMe();
  const items = [
    { to: "/", label: "Accueil", icon: "home" },
    { to: "/infos", label: "Infos", icon: "info" },
    { to: "/agenda", label: "Agenda", icon: "agenda" },
    { to: "/photos", label: "Photos", icon: "photo" },
    { to: "/recharger", label: "Recharger", icon: "card" },
    { to: "/cvis", label: "C'vis", icon: "cvis" },
    { to: "/machines", label: "Machines", icon: "machines" },
    { to: "/services", label: "Services", icon: "grid" },
    { to: "/annuaire", label: "Annuaire", icon: "book" },
    ...(me.can_publish || me.can_post_info ? [{ to: "/publier", label: "Publier", icon: "plus" }] : []),
  ];
  return (
    <div className="shell">
      <nav className="nav" aria-label="Navigation principale">
        <div className="brand">
          <img className="logo" src="/pwa-192.png" alt="" />
          <span>Kinapp</span>
        </div>
        {items.map((it) => (
          <NavLink key={it.to} to={it.to} end={it.to === "/"} className="nav-item">
            <Icon name={it.icon} />
            <span>{it.label}</span>
          </NavLink>
        ))}
        {/* Sur ordi, le profil est dans la barre ; sur mobile, c'est la pastille en haut à droite. */}
        <NavLink to="/profil" className="nav-item desk-only">
          <Icon name="user" />
          <span>Profil</span>
        </NavLink>
      </nav>
      <NavLink to="/profil" className="me-chip" aria-label="Mon profil">
        {me.display_name.slice(0, 1).toUpperCase()}
      </NavLink>
      <main className="main">
        <NotifPrompt />
        <Outlet />
        <footer className="credit">Usiné par Clio XLVI-77 KIN225</footer>
      </main>
    </div>
  );
}
