import { NavLink, Outlet } from "react-router-dom";
import { useMe } from "../auth";
import Icon from "./Icon";

export default function Layout() {
  const me = useMe();
  const items = [
    { to: "/", label: "Accueil", icon: "home" },
    { to: "/agenda", label: "Agenda", icon: "agenda" },
    { to: "/services", label: "Services", icon: "grid" },
    { to: "/annuaire", label: "Annuaire", icon: "book" },
    ...(me.can_publish ? [{ to: "/publier", label: "Publier", icon: "plus" }] : []),
    { to: "/profil", label: "Profil", icon: "user" },
  ];
  return (
    <div className="shell">
      <nav className="nav" aria-label="Navigation principale">
        <div className="brand">
          <span className="logo">K</span>
          <span>Kinapp</span>
        </div>
        {items.map((it) => (
          <NavLink key={it.to} to={it.to} end={it.to === "/"} className="nav-item">
            <Icon name={it.icon} />
            <span>{it.label}</span>
          </NavLink>
        ))}
      </nav>
      <main className="main">
        <Outlet />
      </main>
    </div>
  );
}
