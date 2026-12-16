import { useEffect } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { News } from "../api";
import { useMe } from "../auth";
import InfoCard, { FoldedInfo } from "../components/InfoCard";
import { useApi } from "../hooks";

/** Fil des informations : les épinglées en haut (repliées), puis les plus récentes.
 * ?i=<id> (lien d'une notification) déroule et montre cette info. */
export default function Infos() {
  const me = useMe();
  const infos = useApi<News[]>("news?limit=77");
  const [params] = useSearchParams();
  const target = Number(params.get("i")) || null;
  const pinned = (infos.data ?? []).filter((n) => n.pinned);
  const others = (infos.data ?? []).filter((n) => !n.pinned);

  useEffect(() => {
    if (target && infos.data) document.getElementById(`info-${target}`)?.scrollIntoView({ block: "center" });
  }, [target, infos.data]);

  return (
    <div className="page narrow">
      <header className="page-head">
        <h1>Infos</h1>
        {me.can_post_info && <Link to="/publier" className="btn sm">Publier une info</Link>}
      </header>
      {infos.error && <p className="error">{infos.error}</p>}
      {pinned.map((n) => <FoldedInfo key={n.id} n={n} open={n.id === target} onRemoved={infos.reload} />)}
      {others.map((n) => <InfoCard key={n.id} n={n} onRemoved={infos.reload} />)}
      {infos.data?.length === 0 && <p className="muted">Pas encore d'info.</p>}
    </div>
  );
}
