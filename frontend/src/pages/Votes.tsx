import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useMe } from "../auth";
import Icon from "../components/Icon";
import VoteResult from "../components/VoteResult";
import { fmtDay } from "../format";
import { useApi } from "../hooks";
import { fmtLeft, plural, useCountdown, useLive, type Meeting, type MeetingList, type Room } from "../votes";

const STATE = { draft: "En préparation", live: "En cours", ended: "Terminée" };
type RoomPoll = Room["polls"][number];

/** Les séances de vote : en cours, puis passées (résultats). */
export default function Votes() {
  const { data, error } = useApi<MeetingList>("votes");
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [creating, setCreating] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function create(e: FormEvent) {
    e.preventDefault();
    if (busy) return; // double clic : une seule séance
    setBusy(true);
    try {
      const m = await api<Meeting>("votes", { method: "POST", json: { title } });
      navigate(`/votes/${m.id}/gestion`);
    } catch (err) {
      setFailed((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="page narrow">
      <h1>Votes</h1>
      {error && <p className="error">{error}</p>}
      {data?.can_manage && (creating ? (
        <form className="form card" onSubmit={create}>
          <label>Nom de la séance
            <input value={title} maxLength={177} required autoFocus placeholder="Élections des boquettes" onChange={(e) => setTitle(e.target.value)} />
          </label>
          {failed && <p className="error small">{failed}</p>}
          <button className="btn" disabled={busy}>Créer la séance</button>
        </form>
      ) : <button type="button" className="btn" onClick={() => setCreating(true)}>Préparer une séance de vote</button>)}
      <div className="vt-list">
        {data?.meetings.map((m) => (
          <Link key={m.id} className={`vt-meeting ${m.state}`} to={data.can_manage ? `/votes/${m.id}/gestion` : `/votes/${m.id}`}>
            <span><b>{m.title}</b><span className="muted small">{fmtDay(m.at)}{m.polls > 0 && ` · ${plural(m.polls, "vote")}`}</span></span>
            <span className="vt-state">{STATE[m.state]}</span>
          </Link>
        ))}
      </div>
      {data && !data.meetings.length && <p className="muted">Pas de vote pour l'instant. Quand une séance s'ouvre, elle apparaît ici et sur l'accueil.</p>}
    </div>
  );
}

/** La salle, vue par un électeur : entrée, bulletins, résultats. */
export function VoteRoom() {
  const { id } = useParams();
  const me = useMe();
  const { data: room, error, reload } = useLive<Room>(`votes/${id}`, 5000);
  if (!room) return <div className="page narrow">{error ? <p className="error">{error}</p> : <p className="muted">Chargement…</p>}</div>;
  const open = room.polls.filter((p) => p.state === "open");
  const done = room.polls.filter((p) => p.state === "closed" || p.state === "review");
  return (
    <div className="page narrow no-swipe">
      <h1>{room.title}</h1>
      {me.admin_perms.includes("votes") && <p><Link className="lien" to={`/votes/${room.id}/gestion`}>Organiser cette séance ›</Link></p>}
      {error && <p className="error small">{error}</p>}
      {room.state === "live" && room.entry === "none" && <Entry room={room} onDone={reload} />}
      {room.state === "live" && room.entry === "waiting" && (
        <section className="card vt-step" role="status">
          <h2>Code bon, plus qu'une étape</h2>
          <p>Montre-toi à l'organisateur à l'entrée : il te valide dans la liste, et cette page change toute seule.</p>
        </section>
      )}
      {room.state === "live" && room.entry === "in" && !open.length && (
        <section className="card vt-step" role="status">
          <h2>Tu es dans la salle</h2>
          <p>Garde cette page ouverte. Quand un vote est lancé, un nouveau code s'affiche dans la salle : il ouvre ton bulletin.</p>
        </section>
      )}
      {room.state === "live" && room.entry === null && !open.length && <p className="muted">Aucun vote ouvert pour l'instant. Cette page se met à jour toute seule.</p>}
      {open.map((p) => <BallotCard key={p.id} poll={p} now={room.now} onDone={reload} />)}
      {done.length > 0 && <h2>Résultats</h2>}
      {done.map((p) => (
        <section key={p.id} className="card">
          <PollTitle poll={p} />
          {p.published ? <VoteResult poll={p} /> : <p className="muted">{p.voted ? "Ton vote est dans l'urne. " : ""}Le résultat s'affichera quand les organisateurs le publieront.</p>}
        </section>
      ))}
      {room.state === "ended" && !done.length && <p className="muted">Séance terminée, sans résultat.</p>}
      {room.secured && room.state === "live" && (
        <p className="muted small">{plural(room.present, "présent")} dans la salle{room.by_hand > 0 && `, dont ${plural(room.by_hand, "ajouté")} à la main`}.</p>
      )}
    </div>
  );
}

function PollTitle({ poll }: { poll: RoomPoll }) {
  return (
    <div className="vt-title">
      {poll.association && <span className="small muted">{poll.association}</span>}
      <h2>{poll.title}</h2>
    </div>
  );
}

/** Six chiffres lus sur l'écran de la salle, envoyés dès le dernier tapé. */
function CodeForm({ path, label, onDone }: { path: string; label: string; onDone: () => void }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function send(value: string) {
    setBusy(true);
    setError(null);
    try {
      await api(path, { method: "POST", json: { code: value } });
      onDone();
    } catch (e) {
      setError((e as Error).message);
      setCode("");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={(e) => { e.preventDefault(); send(code); }}>
      <label>{label}
        <input className="vt-code" value={code} inputMode="numeric" autoComplete="one-time-code" placeholder="000000" maxLength={7} readOnly={busy}
          onChange={(e) => {
            const v = e.target.value.replace(/\D/g, "").slice(0, 6);
            setCode(v);
            if (v.length === 6 && !busy) send(v);
          }} />
      </label>
      {error && <p className="error small" role="alert">{error}</p>}
    </form>
  );
}

function Entry({ room, onDone }: { room: Room; onDone: () => void }) {
  if (!room.doors_open) {
    return (
      <section className="card vt-step">
        <h2>L'amphi a démarré</h2>
        <p>Les entrées sont fermées. Si tu es dans la salle, demande à un organisateur de t'ajouter à la main.</p>
      </section>
    );
  }
  return (
    <section className="card vt-step">
      <h2>Entre dans la salle</h2>
      <CodeForm path={`votes/${room.id}/entree`} label="Tape le code affiché à l'entrée" onDone={onDone} />
      <p className="muted small">Il change toutes les 30 secondes, et ne marche plus une fois l'amphi démarré. Un souci de téléphone ? Un organisateur peut t'ajouter à la main.</p>
    </section>
  );
}

/** Le bulletin : on choisit, on relit, on confirme. Rien n'est gardé sur l'appareil. */
function BallotCard({ poll, now, onDone }: { poll: RoomPoll; now: string; onDone: () => void }) {
  const left = useCountdown(poll.closes_at, now);
  const [picked, setPicked] = useState<number[]>([]);
  const [blank, setBlank] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [voted, setVoted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const many = poll.max_choices > 1;

  const toggle = (id: number) => {
    setBlank(false);
    setError(null);
    if (!many) return setPicked([id]);
    if (picked.includes(id)) return setPicked(picked.filter((x) => x !== id));
    if (picked.length < poll.max_choices) setPicked([...picked, id]);
  };
  async function send() {
    setBusy(true);
    try {
      await api(`votes/scrutins/${poll.id}/bulletin`, { method: "POST", json: { choices: blank ? [] : picked } });
      setVoted(true);
      setPicked([]);
      setBlank(false);
      onDone();
    } catch (e) {
      setError((e as Error).message);
      setConfirm(false);
      onDone();
    } finally {
      setBusy(false);
    }
  }
  const names = poll.options.filter((o) => picked.includes(o.id)).map((o) => o.label).join(", ");

  return (
    <section className="card vt-ballot">
      <div className="vt-ballot-head">
        <PollTitle poll={poll} />
        <span className={`vt-time${left <= 30 ? " last" : ""}`}>{fmtLeft(left)}</span>
      </div>
      {poll.voted || voted ? (
        <p className="vt-done" role="status"><Icon name="vote" size={28} /><span><b>A voté !</b><span className="small muted">Ton bulletin est dans l'urne. Résultat après le dépouillement.</span></span></p>
      ) : poll.why_not ? (
        <p className="muted">{poll.why_not}</p>
      ) : left === 0 ? (
        <p className="muted">Temps écoulé.</p>
      ) : !poll.unlocked ? (
        <div className="vt-step"><CodeForm path={`votes/scrutins/${poll.id}/code`} label="Tape le code de ce vote, affiché dans la salle" onDone={onDone} /></div>
      ) : confirm ? (
        <div className="vt-confirm">
          <p>{blank ? <>Tu votes <b>blanc</b>.</> : <>Tu votes pour <b>{names}</b>.</>} C'est définitif.</p>
          <button type="button" className="btn" disabled={busy} onClick={send}>Mettre dans l'urne</button>
          <button type="button" className="btn ghost" disabled={busy} onClick={() => setConfirm(false)}>Changer</button>
        </div>
      ) : (
        <>
          <p className="muted small">{many ? `Jusqu'à ${poll.max_choices} choix.` : "Un seul choix."} Les organisateurs voient que tu as voté, jamais pour qui.</p>
          <div className="vt-options" role="group" aria-label={poll.title}>
            {poll.options.map((o) => (
              <button key={o.id} type="button" aria-pressed={picked.includes(o.id)} onClick={() => toggle(o.id)}
                disabled={many && !picked.includes(o.id) && picked.length >= poll.max_choices}>
                <span><b>{o.label}</b>{o.details && <span className="small">{o.details}</span>}</span>
              </button>
            ))}
            <button type="button" className="blank" aria-pressed={blank} onClick={() => { setBlank(true); setPicked([]); }}><span><b>Vote blanc</b></span></button>
          </div>
          <button type="button" className="btn" disabled={!blank && !picked.length} onClick={() => setConfirm(true)}>Voter</button>
        </>
      )}
      {error && <p className="error small" role="alert">{error}</p>}
    </section>
  );
}
