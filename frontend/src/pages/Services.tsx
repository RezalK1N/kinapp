import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Me, Service } from "../api";
import { useMe } from "../auth";
import Icon from "../components/Icon";
import SearchBox from "../components/SearchBox";
import { useApi } from "../hooks";
import { matches } from "../text";

type Tile = { to?: string; href?: string; label: string; icon: string; sub: string };

const KIN: Tile[] = [
  { to: "/cvis", label: "C'vis", icon: "cvis", sub: "Carte et stock" },
  { to: "/drive", label: "Drive", icon: "drive", sub: "Dossiers de tes boquettes" },
  { to: "/machines", label: "Baba'ss", icon: "machines", sub: "Machines à laver" },
  { to: "/annuaire", label: "Annuaire", icon: "book", sub: "Bucque, fam's, prom's" },
  { to: "/arbre", label: "Arbre de fam'ss", icon: "tree", sub: "Ta fam's, de 210 à aujourd'hui" },
  { to: "/sondages", label: "Sondages", icon: "poll", sub: "Répondre, ou créer un sondage" },
  { to: "/boquettes", label: "Boquettes", icon: "boquette", sub: "Ce qu'elles font, qui y est" },
];
// Les autres arrivent dans une séance par le bandeau de l'accueil, le temps qu'elle dure.
const VOTES: Tile = { to: "/votes", label: "Votes", icon: "vote", sub: "Organiser les votes de la rez" };
const LISE: Tile[] = [
  { to: "/notes", label: "Notes", icon: "grade", sub: "Tes notes sur Lise" },
  { to: "/moyennes", label: "Moyennes", icon: "average", sub: "Ta moyenne par UE" },
  { to: "/absences", label: "Absences", icon: "absence", sub: "Tes absences sur Lise" },
];
/** Pages de Kinapp ouvertes depuis Services (le balayage les situe entre l'Agenda et la K'fet). */
export const SERVICE_PATHS = [...KIN, VOTES, ...LISE].map((t) => t.to!).concat("/services", "/gestion");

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

const SON: Tile = { href: "http://son.kin", label: "son.kin", icon: "son", sub: "Le son de la rez, réservé aux admins" };

/** « Ma Boquette » : celle dont je suis Zident, sinon membre ; plusieurs, la liste (les miennes en tête). */
function myBoquette(me: Me): Tile | null {
  const mine = me.managed_associations.length ? me.managed_associations : me.associations;
  if (!mine.length) return null;
  const one = mine.length === 1;
  return { to: one ? `/boquettes/${mine[0].key}` : "/boquettes", label: one ? "Ma Boquette" : "Mes Boquettes", icon: "maboquette",
    sub: one ? mine[0].label : mine.map((a) => a.label).join(", ") };
}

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
  const [q, setQ] = useState("");
  const pages = [...KIN, VOTES, ...LISE, ...EXTERNAL, SON];
  // Un lien de l'admin qui pointe vers une page déjà listée ferait doublon, de même un « bientôt »
  // dont le service existe maintenant.
  const known = new Set(pages.map((t) => t.to ?? t.href).concat("/kfet", "/photos"));
  const names = new Set(pages.map((t) => t.label.toLowerCase()));
  const links = (data ?? []).filter((s) => !known.has(s.url) && s.name.toLowerCase() !== SON.label && !(s.coming_soon && names.has(s.name.toLowerCase())));

  type Entry = { t: Tile; priv?: boolean; badge?: number; soon?: boolean };
  const boquette = myBoquette(me);
  const zident = me.managed_associations.length > 0;
  const groups: { id: string; title: string; tiles: Entry[] }[] = [
    { id: "kin", title: "KIN", tiles: [
      ...(isAdmin(me) ? [{ priv: true, badge: me.boolss_to_review, t: { to: "/gestion", label: "Administration", icon: "shield", sub: "Rôles, canaux, bool'ss, journal" } }] : []),
      ...KIN.map((t) => ({ t })),
      ...(boquette ? [{ t: boquette, priv: zident, badge: zident && !isAdmin(me) ? me.boolss_to_review : 0 }] : []),
      ...(me.admin_perms.includes("votes") ? [{ t: VOTES, priv: true }] : []),
      ...(me.can_caisse ? [{ priv: true, t: { to: "/caisse", label: "Nouveau site K'fet", icon: "kfet", sub: "En test, team Rézal" } }] : []),
    ] },
    { id: "lise", title: "Lise", tiles: LISE.map((t) => ({ t })) },
    { id: "liens", title: "Liens", tiles: [
      ...EXTERNAL.map((t) => ({ t })),
      ...(me.is_admin ? [{ t: SON, priv: true }] : []),
      ...links.map((s) => ({ priv: s.restricted, soon: s.coming_soon,
        t: { [s.url.startsWith("/") ? "to" : "href"]: s.url, label: s.name, icon: s.icon, sub: s.subtitle } })),
    ] },
  ];
  const icon = (e: Entry) => <ServiceIcon key={`${e.t.to ?? e.t.href}${e.t.label}`} {...e} />;
  const found = groups.flatMap((g) => g.tiles).filter((e) => matches(q, e.t.label, e.t.sub));
  return (
    <>
      <SearchBox value={q} onChange={setQ} placeholder="Chercher un service" />
      {q.trim()
        ? found.length ? <div className="svc-grid">{found.map(icon)}</div> : <p className="muted small">Aucun service à ce nom.</p>
        : groups.map((g) => <Group key={g.id} id={g.id} title={g.title}>{g.tiles.map(icon)}</Group>)}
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
