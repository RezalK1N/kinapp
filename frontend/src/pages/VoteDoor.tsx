import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import Logo from "../components/Logo";
import type { RoomCodes } from "../votes";

/** Écran de la salle (tablette, ordi, projecteur) : le code de l'entrée, puis celui de chaque vote. */
export default function VoteDoor() {
  const { id } = useParams();
  const [data, setData] = useState<RoomCodes | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [until, setUntil] = useState(0);
  const [left, setLeft] = useState(0);

  useEffect(() => {
    let alive = true;
    let t = 0;
    const load = async () => {
      let wait = 3;
      try {
        const d = await api<RoomCodes>(`votes/${id}/code`);
        if (!alive) return;
        setData(d);
        setError(null);
        setUntil(Date.now() + d.next_in * 1000);
        wait = Math.min(3, d.next_in + 0.1); // jamais un vieux code à l'écran
      } catch (e) {
        if (alive) setError((e as Error).message);
      }
      if (alive) t = window.setTimeout(load, wait * 1000);
    };
    load();
    return () => { alive = false; clearTimeout(t); };
  }, [id]);
  useEffect(() => {
    const t = setInterval(() => setLeft(Math.max(0, Math.ceil((until - Date.now()) / 1000))), 250);
    return () => clearInterval(t);
  }, [until]);
  // L'écran ne se met pas en veille (quand le navigateur le permet).
  useEffect(() => {
    let lock: WakeLockSentinel | null = null;
    const ask = () => {
      if (document.visibilityState === "visible") navigator.wakeLock?.request("screen").then((l) => { lock = l; }, () => undefined);
    };
    ask();
    document.addEventListener("visibilitychange", ask);
    return () => { document.removeEventListener("visibilitychange", ask); lock?.release(); };
  }, []);

  return (
    <div className="vt-door">
      <header><Logo size={34} /><span>{data?.title ?? "Votes"}</span><Link to={`/votes/${id}/gestion`}>Quitter</Link></header>
      <main>
        {error && <p className="error">{error}</p>}
        {data?.codes.map((c) => (
          <section key={c.kind + c.title}>
            {c.kind === "entry"
              ? <p>Pour entrer : ouvre Kinapp, puis Services, Votes, et tape ce code</p>
              : <p>Vote en cours : <b>{c.title}</b>. Tape ce code pour ouvrir ton bulletin</p>}
            <div className="vt-door-code" data-many={data.codes.length > 1} aria-live="polite">{c.code.slice(0, 3)} {c.code.slice(3)}</div>
            {c.voters !== null && <p>{c.voters} {c.voters > 1 ? "votants" : "votant"} sur {data.present} présents</p>}
          </section>
        ))}
        {data && data.codes.length > 0 && (
          <>
            <div className="vt-door-bar"><span style={{ width: `${(left / 30) * 100}%` }} /></div>
            <p className="muted">Nouveau code dans {left} s</p>
          </>
        )}
        {data && !data.codes.length && <p>L'amphi a démarré. Le code du prochain vote s'affichera ici.</p>}
      </main>
      {data && <footer><b>{data.present}</b> {data.present > 1 ? "présents" : "présent"}{data.waiting > 0 && <>, <b>{data.waiting}</b> à valider</>}</footer>}
    </div>
  );
}
