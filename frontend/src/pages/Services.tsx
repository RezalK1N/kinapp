import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Me, Service } from "../api";
import { useMe } from "../auth";
import Icon from "../components/Icon";
import { useApi } from "../hooks";

type Tile = { to?: string; href?: string; label: string; icon: string; sub: string };

const KIN: Tile[] = [
  { to: "/cvis", label: "C'vis", icon: "cvis", sub: "Carte et stock" },
  { to: "/drive", label: "Drive", icon: "drive", sub: "Dossiers de tes boquettes" },
  { to: "/machines", label: "Baba'ss", icon: "machines", sub: "Machines à laver" },
  { to: "/annuaire", label: "Annuaire", icon: "book", sub: "Bucque, fam's, prom's" },
  { to: "/arbre", label: "Arbre de fam'ss", icon: "tree", sub: "Ta fam's, de 210 à aujourd'hui" },
  { to: "/votes", label: "Votes", icon: "vote", sub: "Élections et votes de la rez" },
  { to: "/recharger", label: "Recharger", icon: "card", sub: "Compte K'fet, HelloAsso" },
];
const LISE: Tile[] = [
  { to: "/notes", label: "Notes", icon: "grade", sub: "Tes notes sur Lise" },
  { to: "/moyennes", label: "Moyennes", icon: "average", sub: "Ta moyenne par UE" },
  { to: "/absences", label: "Absences", icon: "absence", sub: "Tes absences sur Lise" },
];
/** Pages de Kinapp ouvertes depuis Services (le balayage les situe entre l'Agenda et la K'fet). */
export const SERVICE_PATHS = [...KIN, ...LISE].map((t) => t.to!).filter((p) => p !== "/recharger").concat("/services", "/gestion");

// Sites externes de la rez (2026-12-16, demande de Rézal) : ouverts dans un nouvel onglet.
const EXTERNAL: Tile[] = [
  { href: "https://promoam.rezal.fr", label: "Promoam", icon: "school", sub: "Promoam" },
  { href: "https://zachine.rezal.fr", label: "Imprimante", icon: "printer", sub: "zachine.rezal.fr" },
  {
    href: "https://cinoche.kin:32400/web/index.html#!/media/fe6c1c48aba4c585b849e28f5e419b403e3f327e/com.plexapp.plugins.library?source=9",
    label: "Plex", icon: "plex", sub: "Films et séries",
  },
  { href: "https://drive.rezal.fr", label: "Drive Synology", icon: "synology", sub: "Interface complète du NAS" },
  { href: "https://niki.rezal.fr", label: "Wifi", icon: "wifi", sub: "niki.rezal.fr" },
];

const isAdmin = (me: Me) => me.admin_perms.some((p) => p !== "pin" && p !== "votes");
/** La page Administration s'ouvre pour qui gère quelque chose : une permission, ou son association (Zident). */
export const canAdminister = (me: Me) => isAdmin(me) || me.managed_associations.length > 0;

/** Un service en icône : page de Kinapp (même onglet) ou site (nouvel onglet). */
function ServiceIcon({ t, badge, priv, soon }: { t: Tile; badge?: number; priv?: boolean; soon?: boolean }) {
  const cls = `svc${priv ? " priv" : ""}${soon ? " soon" : ""}`;
  const body = (
    <>
      <span className="svc-ico"><Icon name={t.icon} size={26} />{!!badge && <span className="svc-badge">{badge}</span>}</span>
      <span>{t.label}</span>
      {soon && <span className="svc-soon">bientôt</span>}
    </>
  );
  if (soon) return <div className={cls} aria-disabled="true" title={t.sub}>{body}</div>;
  if (t.to) return <Link className={cls} to={t.to} title={t.sub}>{body}</Link>;
  return <a className={cls} href={t.href} title={t.sub} target="_blank" rel="noopener noreferrer">{body}</a>;
}

/** Une catégorie repliable ; son état est retenu sur l'appareil. */
function Group({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  const key = `kinapp.services.${id}`;
  const [open, setOpen] = useState(() => localStorage.getItem(key) !== "0");
  return (
    <details className="svc-group" open={open} onToggle={(e) => {
      const now = e.currentTarget.open;
      setOpen(now);
      localStorage.setItem(key, now ? "1" : "0");
    }}>
      <summary><h2>{title}</h2></summary>
      <div className="svc-grid">{children}</div>
    </details>
  );
}

/** Le contenu de la bulle du bas (mobile) et de la page Services (ordi). */
export function ServiceGroups() {
  const me = useMe();
  const { data, error } = useApi<Service[]>("services");
  // Un lien de l'admin qui pointe vers une page déjà listée ferait doublon.
  const known = new Set([...KIN, ...LISE, ...EXTERNAL].map((t) => t.to ?? t.href).concat("/kfet", "/photos"));
  // De même un « bientôt » dont le service existe maintenant.
  const names = new Set([...KIN, ...LISE, ...EXTERNAL].map((t) => t.label.toLowerCase()));
  const links = (data ?? []).filter((s) => !known.has(s.url) && !(s.coming_soon && names.has(s.name.toLowerCase())));
  return (
    <>
      <Group id="kin" title="KIN">
        {canAdminister(me) && (
          <ServiceIcon priv badge={me.boolss_to_review} t={isAdmin(me)
            ? { to: "/gestion", label: "Administration", icon: "shield", sub: "Rôles, canaux, bool'ss, journal" }
            : { to: "/gestion", label: "Ma Boquette", icon: "boquette", sub: "Qui publie pour elle" }} />
        )}
        {KIN.map((t) => <ServiceIcon key={t.to} t={t} />)}
        {me.can_caisse && <ServiceIcon priv t={{ to: "/caisse", label: "Nouveau site K'fet", icon: "kfet", sub: "En test, team Rézal" }} />}
      </Group>
      <Group id="lise" title="Lise">{LISE.map((t) => <ServiceIcon key={t.to} t={t} />)}</Group>
      <Group id="liens" title="Liens">
        {EXTERNAL.map((t) => <ServiceIcon key={t.href} t={t} />)}
        {links.map((s) => (
          <ServiceIcon key={s.id} priv={s.restricted} soon={s.coming_soon}
            t={{ [s.url.startsWith("/") ? "to" : "href"]: s.url, label: s.name, icon: s.icon, sub: s.subtitle }} />
        ))}
      </Group>
      {error && <p className="error small">{error}</p>}
    </>
  );
}

export default function Services() {
  return (
    <div className="page">
      <h1>Services</h1>
      <ServiceGroups />
    </div>
  );
}
