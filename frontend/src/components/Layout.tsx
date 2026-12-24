import { useEffect, useRef, useState } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useMe } from "../auth";
import { useSwipe } from "../swipe";
import Avatar from "./Avatar";
import Icon from "./Icon";
import Logo from "./Logo";
import NotifPrompt from "./NotifPrompt";
import ProfileNudge from "./ProfileNudge";
import { SERVICE_PATHS, ServiceGroups } from "../pages/Services";

const under = (path: string, to: string) => path === to || path.startsWith(`${to}/`);

/** Barre du designer (2026-12-24) : trois onglets de chaque côté du gros bouton, qui ouvre la bulle
 *  des services. `also` : pages qui comptent comme cet onglet. */
const TABS = [
  { to: "/", label: "Accueil", icon: "home" },
  { to: "/infos", label: "Infal'ss", icon: "info" },
  { to: "/agenda", label: "Agenda", icon: "agenda" },
  { to: "/kfet", label: "K'fet", icon: "kfet", also: ["/recharger"] },
  { to: "/photos", label: "Phot'ss", icon: "photo" },
  { to: "/profil", label: "Compte", icon: "user" },
];
const LEFT = 3; // onglets avant le gros bouton

export default function Layout() {
  const me = useMe();
  const location = useLocation();
  const navigate = useNavigate();
  const main = useRef<HTMLElement>(null);
  const [menu, setMenu] = useState(false);

  const path = location.pathname;
  const inServices = SERVICE_PATHS.some((p) => under(path, p));
  const current = TABS.findIndex((t) => (t.to === "/" ? path === "/" : [t.to, ...(t.also ?? [])].some((p) => under(path, p))));

  // Balayage gauche/droite : onglet suivant/précédent, dans l'ordre de la barre. Une sous-page
  // compte comme son onglet, une page de service se situe à la place du gros bouton.
  useSwipe(
    main,
    (dir) => {
      const from = inServices ? (dir > 0 ? LEFT - 1 : LEFT) : current;
      const next = TABS[from + dir];
      if (from >= 0 && next) navigate(next.to, { state: { swipe: dir > 0 ? "next" : "prev" } });
    },
    true,
  );
  const swipeDir = (location.state as { swipe?: string } | null)?.swipe;

  // La bulle se referme dès qu'on change de page, ou avec Échap.
  useEffect(() => setMenu(false), [location]);
  useEffect(() => {
    if (!menu) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMenu(false);
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [menu]);

  const tab = (t: (typeof TABS)[number], i: number) => (
    <Link key={t.to} to={t.to} className={`nav-item${i === current && !menu ? " active" : ""}`}
      aria-current={i === current ? "page" : undefined} onClick={() => setMenu(false)}>
      {t.to === "/profil" ? <Avatar who={me} size={26} /> : <Icon name={t.icon} size={24} />}
      <span>{t.label}</span>
    </Link>
  );

  return (
    <div className="shell">
      {menu && <div className="svc-veil" onClick={() => setMenu(false)} />}
      {menu && (
        <div className="svc-bubble" id="services" role="dialog" aria-label="Services">
          <ServiceGroups />
        </div>
      )}
      <nav className="nav" aria-label="Navigation principale">
        <div className="brand"><Logo size={34} /><span>Kinapp</span></div>
        {TABS.slice(0, LEFT).map((t, i) => tab(t, i))}
        <button type="button" className="nav-big" aria-expanded={menu} aria-controls="services"
          aria-label={menu ? "Fermer les services" : "Ouvrir les services"} onClick={() => setMenu(!menu)}>
          {menu ? <span className="nav-close" aria-hidden="true">✕</span> : <Logo size={44} />}
          {!menu && !!me.boolss_to_review && <span className="svc-badge">{me.boolss_to_review}</span>}
        </button>
        {/* Sur ordi, la place ne manque pas : Services est une page, comme les autres onglets. */}
        <Link to="/services" className={`nav-item desk-only${inServices ? " active" : ""}`}>
          <Icon name="grid" size={24} /><span>Services</span>
        </Link>
        {TABS.slice(LEFT).map((t, i) => tab(t, i + LEFT))}
        {(me.can_publish || me.can_post_info) && (
          <Link to="/infos?publier=info" className="btn desk-only nav-publish">Publier</Link>
        )}
      </nav>
      <main className="main" ref={main} data-dir={swipeDir}>
        <ProfileNudge />
        <NotifPrompt />
        <Outlet />
        <footer className="credit">
          <p><b>Crédits</b></p>
          <p>Usiné par</p>
          <p>Clio XLVI-77 KIN 225 et Barathym 57 KIN 225</p>
          <p>Design : Wendigo 129µ16 KIN 225</p>
        </footer>
      </main>
    </div>
  );
}
