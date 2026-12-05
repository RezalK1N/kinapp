import { Link } from "react-router-dom";
import type { EventItem, Me, News, Service } from "../api";
import { useMe } from "../auth";
import EventRow from "../components/EventRow";
import ServiceTile from "../components/ServiceTile";
import { authorName, fmtAgo } from "../format";
import { useApi } from "../hooks";
import Icon from "../components/Icon";

// Raccourci vers une page de Kinapp : fixe, les autres viennent de /admin (services).
const RECHARGE: Service = {
  id: 0, name: "Recharger", subtitle: "compte Kfet", url: "/recharger", icon: "card",
  shortcut: true, coming_soon: false, restricted: false,
};

// « Sal's » (un seul s) pour la prom's la plus récente (1res années), « Sal'ss » pour les autres.
// La plus récente = proms_choices[0], calculée côté API d'après l'année en cours.
function salut(me: Me): string {
  const newest = me.proms_choices[0];
  const word = me.proms && me.proms.trim() === newest ? "Sal's" : "Sal'ss";
  const name = me.bucque || me.first_name || me.display_name;
  return name ? `${word} ${name}` : word;
}

export default function Home() {
  const me = useMe();
  const next = useApi<EventItem | null>("events/next");
  const news = useApi<News[]>("news?limit=46");
  const services = useApi<Service[]>("services");
  const shortcuts = (services.data ?? []).filter((s) => s.shortcut);

  return (
    <div className="page home">
      <header className="hello">
        <h1>{salut(me)}</h1>
        {(me.fams || me.proms) && <p className="muted">Fam's {me.fams || "?"} · Prom's {me.proms || "?"}</p>}
      </header>

      {!me.kgibs && (
        <Link to="/profil" className="card nudge">
          Renseigne ton kgib's pour que les autres PGs te trouvent dans l'annuaire →
        </Link>
      )}

      <Link to="/kfet" className="card kfet-wide">
        <Icon name="kfet" size={28} />
        <span className="kfet-wide-txt"><strong>Kfet</strong><span className="muted small">Mon solde, mes consos, stats, chercher un PG</span></span>
        <span aria-hidden="true">→</span>
      </Link>

      <div className="home-cols">
        <section>
          <h2>Actualités</h2>
          {news.error && <p className="error">{news.error}</p>}
          {news.data?.length === 0 && <p className="muted">Rien de neuf pour l'instant.</p>}
          {news.data?.map((n) => (
            <article key={n.id} className="card news">
              {n.image && <img src={n.image} alt="" loading="lazy" />}
              <h3>
                {n.pinned && <span className="pin" title="Épinglée"><Icon name="pin" size={16} /></span>}
                {n.title}
              </h3>
              {n.body && <p className="news-body">{n.body}</p>}
              <p className="muted small">{authorName(n.author)} · {fmtAgo(n.created_at)}</p>
            </article>
          ))}
        </section>

        <aside>
          <section className="card">
            <h2 className="h-small">Prochain événement</h2>
            {next.data ? <EventRow e={next.data} /> : <p className="muted">Rien de prévu.</p>}
            <Link to="/agenda" className="more">Tout l'agenda</Link>
          </section>
          <section>
            <h2 className="h-small">Raccourcis</h2>
            <div className="tiles">{[RECHARGE, ...shortcuts].map((s) => <ServiceTile key={s.id} s={s} />)}</div>
          </section>
        </aside>
      </div>
    </div>
  );
}
