import { useEffect, useState } from "react";
import { Navigate, useLocation, useSearchParams } from "react-router-dom";
import type { EventItem, News, Reviewable } from "../api";
import { useMe } from "../auth";
import Bubble from "../components/Bubble";
import ComposeBubble, { type PostKind } from "../components/Compose";
import Icon from "../components/Icon";
import InfoCard from "../components/InfoCard";
import MyEvents from "../components/MyEvents";
import NextEvent from "../components/NextEvent";
import SearchBox from "../components/SearchBox";
import { TagChip, TagPicker, useTagList } from "../components/Tags";
import { useApi, useDebounced } from "../hooks";

type Tab = "all" | "pinned" | "mine";

const TAGS_KEY = "kinapp.infos.tags"; // tags suivis, retenus sur l'appareil
const saved = (): string[] => (localStorage.getItem(TAGS_KEY) ?? "").split(",").filter(Boolean);

/** Fil des infal'ss : bandeau des événements à venir, recherche et tags, puis les infos (épinglées en
 *  tête). Adresses : ?i=<id> amène à cette info (notification, accueil) ; ?mes=1 ouvre mes publications ;
 *  ?publier=info|evenement et ?modifier=<id>[&evenement=1] ouvrent la bulle de publication. */
export default function Infos() {
  const me = useMe();
  const [params, setParams] = useSearchParams();
  const target = Number(params.get("i")) || null;
  const [tab, setTab] = useState<Tab>(params.get("mes") ? "mine" : "all");
  const [q, setQ] = useState("");
  const query = useDebounced(q.trim());
  const [tags, setTagsState] = useState(saved);
  const [picking, setPicking] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const list = useTagList();
  const known = list && [...list.topics, ...list.associations];
  // Une info ouverte par un lien se montre même si ses tags ne sont pas suivis.
  const active = target ? [] : tags;
  const filter = `${query ? `&q=${encodeURIComponent(query)}` : ""}${active.length ? `&tag=${active.join(",")}` : ""}`;
  const feed = useApi<News[]>(`news?limit=77${filter}`);
  const mine = useApi<News[]>(tab === "mine" && me.can_post_info ? `news?mine=1${filter}` : null);
  const myEvents = useApi<EventItem[]>(tab === "mine" && me.can_publish ? `events?mine=1${filter}` : null);
  const [mineKind, setMineKind] = useState<PostKind>(me.can_post_info ? "news" : "event");
  const events = useApi<EventItem[]>("events");

  const setTags = (keys: string[]) => {
    setTagsState(keys);
    localStorage.setItem(TAGS_KEY, keys.join(","));
    if (target) setParams({}, { replace: true });
  };
  useEffect(() => {
    if (target) setTab("all");
  }, [target]);
  useEffect(() => {
    if (params.get("mes")) setTab("mine");
  }, [params]);
  useEffect(() => {
    if (target && feed.data) document.getElementById(`info-${target}`)?.scrollIntoView({ block: "center" });
  }, [target, feed.data]);

  // La bulle de publication est dans l'adresse : le bouton Retour du téléphone la ferme.
  const editing = Number(params.get("modifier")) || undefined;
  const composing: PostKind | null = params.get("publier") || editing
    ? (params.get("publier") === "evenement" || params.get("evenement") ? "event" : "news") : null;
  const closeCompose = () => setParams({}, { replace: true });
  const edit = (kind: PostKind, id: number) => setParams({ modifier: String(id), ...(kind === "event" && { evenement: "1" }) });
  const reload = () => { feed.reload(); mine.reload(); myEvents.reload(); events.reload(); };
  const done = (p: Reviewable) => {
    closeCompose();
    reload();
    setNotice(p.status === "pending"
      ? `Proposition envoyée${p.pending_for?.length ? ` pour ${p.pending_for.join(", ")}` : ""} : elle sera visible une fois validée. Tu la retrouves dans « Mes publications ».`
      : null);
  };

  const canPost = me.can_post_info || me.can_publish;
  const tabs: [Tab, string][] = [["all", "Tout"], ["pinned", "Épinglés"], ...(canPost ? [["mine", "Mes publications"] as [Tab, string]] : [])];
  const eventsTab = tab === "mine" && mineKind === "event";
  const source = tab === "mine" ? mine : feed;
  const shown = (source.data ?? []).filter((n) => tab !== "pinned" || n.pinned);
  const filtered = !!query || active.length > 0;

  return (
    <div className="page narrow">
      <h1>Infal'ss</h1>
      {!!events.data?.length && (
        <div className="bandeau" aria-label="Événements à venir">
          {events.data.slice(0, 10).map((e) => <NextEvent key={e.id} e={e} />)}
        </div>
      )}
      <div className="filtres">
        <SearchBox value={q} onChange={setQ} placeholder="Chercher une infal'ss" />
        <button type="button" className="btn ghost sm" onClick={() => setPicking(true)}>Tags{active.length > 0 && ` (${active.length})`}</button>
      </div>
      {active.length > 0 && known && (
        <div className="tags">
          {active.map((k) => {
            const t = known.find((x) => x.key === k) ?? { key: k, label: k, color: "#8fa9c7" };
            return <TagChip key={k} tag={t} remove onClick={() => setTags(tags.filter((x) => x !== k))} />;
          })}
          <button type="button" className="link" onClick={() => setTags([])}>Tout voir</button>
        </div>
      )}
      {picking && list && (
        <Bubble label="Choisir des tags" onClose={() => setPicking(false)}>
          <h2 className="bulle-titre">Ne voir que ces tags</h2>
          <TagPicker list={list} value={tags} onChange={setTags} />
          <div className="compose-foot">
            <button type="button" className="link" onClick={() => setTags([])}>Tout effacer</button>
            <button type="button" className="btn rond" onClick={() => setPicking(false)}>Voir les infal'ss</button>
          </div>
        </Bubble>
      )}
      <div className="onglets" role="tablist">
        {tabs.map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>
      {notice && <p className="pub-notice" role="status">{notice}</p>}
      {tab === "mine" && me.can_post_info && me.can_publish && (
        <div className="seg mine-kind">
          <button className={mineKind === "news" ? "on" : ""} aria-pressed={mineKind === "news"} onClick={() => setMineKind("news")}>Infal'ss</button>
          <button className={mineKind === "event" ? "on" : ""} aria-pressed={mineKind === "event"} onClick={() => setMineKind("event")}>Événements</button>
        </div>
      )}
      {eventsTab ? (
        <>
          {myEvents.error && <p className="error">{myEvents.error}</p>}
          {myEvents.data && <MyEvents events={myEvents.data} onEdit={(id) => edit("event", id)} onRemoved={reload} />}
        </>
      ) : (
        <>
          {source.error && <p className="error">{source.error}</p>}
          {shown.map((n) => (
            <InfoCard key={n.id} n={n} target={n.id === target} onRemoved={reload} onEdit={(id) => edit("news", id)}
              onTag={(k) => setTags([k])} />
          ))}
          {source.data && !shown.length && (
            <p className="muted">
              {filtered ? "Aucune infal'ss ne correspond." : tab === "pinned" ? "Aucune infal'ss épinglée." : tab === "mine" ? "Tu n'as encore rien publié." : "Pas encore d'infal'ss."}
            </p>
          )}
        </>
      )}
      {canPost && (
        <button type="button" className="fab" aria-label="Publier" onClick={() => setParams({ publier: me.can_post_info ? "info" : "evenement" })}>
          <Icon name="send" size={24} />
        </button>
      )}
      {composing && (editing || canPost) && (
        <ComposeBubble key={`${composing}${editing ?? ""}`} kind={composing} id={editing} onClose={closeCompose} onSaved={done} onReviewed={reload} />
      )}
    </div>
  );
}

/** Anciennes adresses de la page Publier (notifications déjà reçues). */
export function OldPublish() {
  const { search, hash } = useLocation();
  const info = new URLSearchParams(search).get("info");
  return <Navigate replace to={info ? `/infos?modifier=${info}` : hash === "#a-valider" ? "/infos?publier=info#a-valider" : "/infos?mes=1"} />;
}
