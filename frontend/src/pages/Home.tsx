import type { CSSProperties } from "react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import type { Edt, EventItem, KfetMe, Me, News } from "../api";
import { DAY_START, eventClass, eventEnd, eventLink, isAllDay, layoutDay } from "../agenda";
import { useMe } from "../auth";
import { Legend, SlotText, useHiddenKinds } from "../components/AgendaBits";
import Avatar from "../components/Avatar";
import Band from "../components/Band";
import Icon from "../components/Icon";
import NextEvent from "../components/NextEvent";
import { RechargeBubble } from "../components/Recharge";
import { fmtAgo, fmtDay, isoDate } from "../format";
import { useApi } from "../hooks";
import type { SurveyList } from "../surveys";
import { plural, type MeetingList } from "../votes";

// « Sal's » (un seul s) pour la prom's la plus récente (1res années), « Sal'ss » pour les autres.
// La plus récente = proms_choices[0], calculée côté API d'après l'année en cours.
function salut(me: Me): string {
  const newest = me.proms_choices[0];
  const word = me.proms && me.proms.trim() === newest ? "Sal's" : "Sal'ss";
  const name = me.bucque ? `${me.bucque} ${me.fams}`.trim() : me.first_name || me.display_name;
  return name ? `${word} ${name}` : word;
}

const euros = (v: string) => Number(v).toLocaleString("fr-FR", { style: "currency", currency: "EUR" });

export default function Home() {
  const me = useMe();
  const next = useApi<EventItem | null>("events/next");
  // Les épinglées d'abord, puis les plus récentes.
  const infos = useApi<News[]>("news?limit=12");
  const rows = (infos.data ?? []).filter((n, i) => n.pinned || i < 5);

  return (
    <div className="page home">
      <Band me={me} title={salut(me)} avatar={<Avatar who={me} size={54} />} />
      <Balance />
      <VoteBanner />
      <SurveyBanner />

      <h2 className="titre">Prochain événement</h2>
      {next.data ? <NextEvent e={next.data} /> : <p className="muted">{next.loading ? "Chargement…" : "Rien de prévu."}</p>}

      <h2 className="titre">Dernières infal'ss</h2>
      {infos.error && <p className="error">{infos.error}</p>}
      {rows.map((n) => (
        <Link key={n.id} to={`/infos?i=${n.id}`} className="ligne">
          {n.pinned && <Icon name="pin" size={16} />}
          <b>{n.title}</b>
          <span className="small muted">{fmtAgo(n.created_at)}</span>
        </Link>
      ))}
      {infos.data?.length === 0 && <p className="muted">Pas encore d'infal'ss.</p>}
      <Link to="/infos" className="more lien">Toutes les infal'ss ›</Link>

      <Today me={me} />
    </div>
  );
}

/** Une séance de vote est ouverte : un lien direct, le temps qu'elle dure. */
function VoteBanner() {
  const { data } = useApi<MeetingList>("votes");
  return (data?.meetings ?? []).filter((m) => m.state === "live").map((m) => (
    <Link key={m.id} to={`/votes/${m.id}`} className="vt-banner">
      <Icon name="vote" size={26} /><span><b>{m.title}</b><span className="small">Vote en cours, entre dans la salle ›</span></span>
    </Link>
  ));
}

/** Sondages ouverts où je n'ai pas répondu, et ceux que je dois valider. */
function SurveyBanner() {
  const list = useApi<SurveyList>("sondages").data?.surveys ?? [];
  const todo = list.filter((s) => s.can_answer && !s.answered);
  const review = list.filter((s) => s.to_decide.length > 0);
  return (
    <>
      {todo.length > 0 && (
        <Link to={todo.length === 1 ? `/sondages/${todo[0].id}` : "/sondages"} className="vt-banner sd-banner">
          <Icon name="poll" size={26} />
          <span><b>{todo.length === 1 ? todo[0].title : `${todo.length} sondages à remplir`}</b>
            <span className="small">{todo.length === 1 ? `Sondage ouvert jusqu'au ${fmtDay(todo[0].closes_at)} ›` : "Voir la liste ›"}</span></span>
        </Link>
      )}
      {review.length > 0 && <Link to="/sondages" className="more lien">{plural(review.length, "sondage")} à valider ›</Link>}
    </>
  );
}

/** Le solde K'fet, à cheval sur le bandeau. */
function Balance() {
  const { data, error } = useApi<KfetMe>("kfet/me?light=1");
  const balance = data?.linked ? data.balance : null;
  const [charging, setCharging] = useState(false);
  return (
    <section className="montant">
      <Link to="/kfet" className="montant-txt">
        <span className="small">Montant K'fet</span>
        {balance !== null
          ? <span className={`montant-val ${Number(balance) < 0 ? "neg" : "pos"}`}>{euros(balance)}</span>
          : <span className="small muted">{error ?? (data ? "Relie ta fiche K'fet pour voir ton solde." : "Chargement…")}</span>}
        <span className="small lien">Ouvrir la K'fet ›</span>
      </Link>
      <button type="button" className="rech" onClick={() => setCharging(true)}>+ Recharger</button>
      {charging && <RechargeBubble onClose={() => setCharging(false)} />}
    </section>
  );
}

/** La journée en cours, toujours heure par heure : événements de la rez et cours Lise, sur une colonne. */
function Today({ me }: { me: Me }) {
  const now = new Date();
  const key = isoDate(now);
  const range = `from=${key}&to=${key}`;
  const rez = useApi<EventItem[]>(`events?${range}`);
  const edt = useApi<Edt>(me.lise_id ? `edt?${range}` : null);
  const kinds = useHiddenKinds();
  const { allDay, slots, hours } = useMemo(() => {
    const day = new Date(`${key}T00:00`);
    const all = [...(rez.data ?? []), ...(edt.data?.events ?? [])].filter(kinds.visible);
    const allDay = all.filter((e) => isAllDay(e, day));
    const slots = layoutDay(all.filter((e) => !allDay.includes(e)), day);
    // 8 h à 20 h, plus loin seulement si la soirée est occupée.
    return { allDay, slots, hours: Math.max(12, ...slots.map((s) => Math.ceil((s.top + s.len) / 60))) };
  }, [rez.data, edt.data, key, kinds.hidden]); // eslint-disable-line react-hooks/exhaustive-deps
  const minutes = now.getHours() * 60 + now.getMinutes() - DAY_START;
  const pct = (m: number) => `${(m / (hours * 60)) * 100}%`;

  return (
    <>
      <h2 className="titre">Aujourd'hui · {now.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" })}</h2>
      {allDay.length > 0 && (
        <div className="day-all">
          {allDay.map((e) => <Link key={e.id} to={eventLink(e, key)} className={eventClass(e, "wk-pill")}>{e.title}</Link>)}
        </div>
      )}
      <div className="day" style={{ "--hours": hours } as CSSProperties}>
        {Array.from({ length: hours + 1 }, (_, i) => (
          <span key={i} className="day-h" style={{ top: pct(i * 60) }}>{DAY_START / 60 + i}h</span>
        ))}
        {slots.map((s) => (
          <Link key={s.e.id} to={eventLink(s.e, key)} className={`${eventClass(s.e, "wk-ev")}${eventEnd(s.e) < now ? " past" : ""}`}
            style={{ top: pct(s.top), height: pct(s.len), left: `${(s.lane / s.lanes) * 100}%`, width: `${100 / s.lanes}%` }}>
            <SlotText e={s.e} end />
          </Link>
        ))}
        {minutes >= 0 && minutes <= hours * 60 && <div className="wk-now" style={{ top: pct(minutes) }} aria-hidden />}
      </div>
      <Legend kinds={kinds} courses={!!me.lise_id} />
      <Link to="/agenda" className="more lien">Tout l'agenda ›</Link>
    </>
  );
}
