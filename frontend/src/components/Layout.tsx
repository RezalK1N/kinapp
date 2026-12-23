import { useRef } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useMe } from "../auth";
import { useSwipe } from "../swipe";
import Icon from "./Icon";
import NotifPrompt from "./NotifPrompt";
import ProfileNudge from "./ProfileNudge";
import { SERVICE_PAGES } from "../pages/Services";

export default function Layout() {
  const me = useMe();
  // Barre (Rézal, 2026-12-11) : Infos, Agenda, Accueil, Kfet, Services, + Publication si le
  // rôle LDAP le permet. Le reste (Photos, C'vis, Recharger, Machines, Annuaire) est dans Services.
  const items = [
    { to: "/infos", label: "Infos", icon: "info" },
    { to: "/agenda", label: "Agenda", icon: "agenda" },
    { to: "/", label: "Accueil", icon: "home" },
    { to: "/kfet", label: "Kfet", icon: "kfet" },
    { to: "/services", label: "Services", icon: "grid" },
    ...(me.can_publish || me.can_post_info ? [{ to: "/publier", label: "Publication", icon: "plus" }] : []),
  ];

  // Balayage gauche/droite : page suivante/précédente, dans l'ordre de la barre.
  // Une sous-page (album, fiche Kfet…) compte comme son onglet. L'agenda gère le sien (semaines).
  const location = useLocation();
  const navigate = useNavigate();
  const main = useRef<HTMLElement>(null);
  const under = (path: string, to: string) => path === to || path.startsWith(`${to}/`);
  const current = items.findIndex((it) =>
    it.to === "/"
      ? location.pathname === "/"
      : under(location.pathname, it.to) || (it.to === "/services" && (under(location.pathname, "/gestion") || SERVICE_PAGES.some((p) => under(location.pathname, p.to)))),
  );
  useSwipe(
    main,
    (dir) => {
      const next = items[current + dir];
      if (current >= 0 && next) navigate(next.to, { state: { swipe: dir > 0 ? "next" : "prev" } });
    },
    true,
  );
  const swipeDir = (location.state as { swipe?: string } | null)?.swipe;

  return (
    <div className="shell">
      <nav className="nav" aria-label="Navigation principale" data-count={items.length}>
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
      <main className="main" ref={main} data-dir={swipeDir}>
        <ProfileNudge />
        <NotifPrompt />
        <Outlet />
        <footer className="credit">Usiné par Clio XLVI-77 KIN225</footer>
      </main>
    </div>
  );
}
