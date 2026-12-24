import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { EventItem, News } from "../api";
import { useMe } from "../auth";
import Icon from "../components/Icon";
import InfoCard from "../components/InfoCard";
import NextEvent from "../components/NextEvent";
import { useApi } from "../hooks";

type Tab = "all" | "pinned" | "mine";

/** Fil des infal'ss : bandeau des événements à venir, puis les infos (épinglées en tête).
 * ?i=<id> (lien d'une notification ou de l'accueil) amène à cette info. */
export default function Infos() {
  const me = useMe();
  const [tab, setTab] = useState<Tab>("all");
  const feed = useApi<News[]>("news?limit=77");
  const mine = useApi<News[]>(tab === "mine" ? "news?mine=1" : null);
  const events = useApi<EventItem[]>("events");
  const [params] = useSearchParams();
  const target = Number(params.get("i")) || null;

  useEffect(() => {
    if (target) setTab("all");
  }, [target]);
  useEffect(() => {
    if (target && feed.data) document.getElementById(`info-${target}`)?.scrollIntoView({ block: "center" });
  }, [target, feed.data]);

  const tabs: [Tab, string][] = [["all", "Tout"], ["pinned", "Épinglés"], ...(me.can_post_info ? [["mine", "Mes publications"] as [Tab, string]] : [])];
  const source = tab === "mine" ? mine : feed;
  const shown = (source.data ?? []).filter((n) => tab !== "pinned" || n.pinned);

  return (
    <div className="page narrow">
      <h1>Infal'ss</h1>
      {!!events.data?.length && (
        <div className="bandeau" aria-label="Événements à venir">
          {events.data.slice(0, 10).map((e) => <NextEvent key={e.id} e={e} />)}
        </div>
      )}
      <div className="onglets" role="tablist">
        {tabs.map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>
      {source.error && <p className="error">{source.error}</p>}
      {shown.map((n) => <InfoCard key={n.id} n={n} target={n.id === target} onRemoved={source.reload} />)}
      {source.data && !shown.length && (
        <p className="muted">{tab === "pinned" ? "Aucune infal'ss épinglée." : tab === "mine" ? "Tu n'as encore rien publié." : "Pas encore d'infal'ss."}</p>
      )}
      {me.can_post_info && <Link to="/publier" className="fab" aria-label="Publier une infal'ss"><Icon name="send" size={24} /></Link>}
    </div>
  );
}
