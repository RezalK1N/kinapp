import { useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import PersonPicker from "../components/PersonPicker";
import VoteResult from "../components/VoteResult";
import {
  fmtLeft, fmtMinutes, useCountdown, useLive, type ManagedPoll, type Management, type OptionKind,
} from "../votes";

const DURATIONS = [2, 5, 10, 15, 30, 60];
const REMOTE_DURATIONS = [60, 360, 1440, 2880, 10080];
type Act = (path: string, json?: object, method?: string) => Promise<boolean>;

/** La séance côté organisateurs : réglages, présents, votes. Mise à jour toute seule. */
export default function VotesManage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { data: m, error, reload } = useLive<Management>(`votes/${id}/gestion`, 4000);
  const [failed, setFailed] = useState<string | null>(null);
  const [editing, setEditing] = useState<number | null>(null); // 0 : nouveau vote
  const sending = useRef(new Set<string>());
  if (!m) return <div className="page">{error ? <p className="error">{error}</p> : <p className="muted">Chargement…</p>}</div>;

  const act: Act = async (path, json, method = "POST") => {
    // Double clic : la même demande ne part pas deux fois.
    const key = `${method} ${path} ${JSON.stringify(json)}`;
    if (sending.current.has(key)) return false;
    sending.current.add(key);
    setFailed(null);
    try {
      await api(`votes/${path}`, { method, json });
      await reload();
      return true;
    } catch (e) {
      setFailed((e as Error).message);
      return false;
    } finally {
      sending.current.delete(key);
    }
  };
  const step = (action: string) => act(`${m.id}/action`, { action });
  const running = m.polls.some((p) => p.state === "open" || p.state === "review");
  const launched = m.polls.some((p) => p.state !== "draft");

  return (
    <div className="page vt-manage no-swipe">
      <Link to="/votes" className="lien small">‹ Toutes les séances</Link>
      <h1>{m.title}</h1>
      {(failed || error) && <p className="error" role="alert">{failed ?? error}</p>}

      {m.state === "draft" && (
        <section className="card vt-step">
          <h2>Séance en préparation</h2>
          <p>Prépare les votes et les réglages, puis ouvre la séance. Personne d'autre que les organisateurs ne la voit avant.</p>
          <button type="button" className="btn" onClick={() => step("start")}>{m.secured ? "Ouvrir la séance et les entrées" : "Ouvrir la séance"}</button>
        </section>
      )}
      {m.state === "live" && (
        <p className="vt-links">{m.secured && <Link className="btn sm" to={`/votes/${m.id}/entree`}>Écran des codes</Link>}<Link className="btn ghost sm" to={`/votes/${m.id}`}>Aller voter</Link>
          <button type="button" className="btn ghost sm" disabled={running}
            onClick={() => window.confirm("Terminer la séance ? Plus aucun vote ne pourra être lancé.") && step("end")}>Terminer la séance</button></p>
      )}
      {m.state === "ended" && <p className="muted">Séance terminée. Les résultats publiés restent visibles par tous.</p>}

      {m.secured && m.state === "live" && <People m={m} act={act} step={step} />}

      <h2>Votes</h2>
      {m.polls.map((p) => editing === p.id
        ? <PollForm key={p.id} m={m} poll={p} act={act} onDone={() => setEditing(null)} />
        : <PollCard key={p.id} m={m} poll={p} act={act} onEdit={() => setEditing(p.id)} />)}
      {!m.polls.length && editing === null && <p className="muted">Aucun vote. Ajoute-en un par association ou par poste à élire.</p>}
      {m.state !== "ended" && (editing === 0
        ? <PollForm m={m} act={act} onDone={() => setEditing(null)} />
        : <button type="button" className="ad-new vt-add" onClick={() => setEditing(0)}>Ajouter un vote</button>)}

      {m.state !== "ended" && (
        <>
          <h2>Sécurité de la séance</h2>
          <section className="card">
            <label className="ad-perm">
              <span>Seuls les présents votent<span className="muted small vt-hint">Décoché : chacun vote d'où il veut, avec son compte.</span></span>
              <input type="checkbox" checked={m.secured} disabled={launched} onChange={(e) => act(String(m.id), { secured: e.target.checked }, "PATCH")} />
            </label>
            {m.secured && (
              <label className="ad-perm">
                <span>Valider chaque arrivée à la porte<span className="muted small vt-hint">En plus des deux codes : un organisateur confirme chaque personne qui entre.</span></span>
                <input type="checkbox" checked={m.door_check} onChange={(e) => act(String(m.id), { door_check: e.target.checked }, "PATCH")} />
              </label>
            )}
          </section>
          {!launched && (
            <button type="button" className="link danger" onClick={async () => {
              if (window.confirm(`Supprimer la séance « ${m.title} » ?`) && await act(String(m.id), undefined, "DELETE")) navigate("/votes");
            }}>Supprimer cette séance</button>
          )}
        </>
      )}
    </div>
  );
}

// --- Présents ------------------------------------------------------------------------

function People({ m, act, step }: { m: Management; act: Act; step: (a: string) => Promise<boolean> }) {
  const waiting = m.attendances.filter((a) => !a.present);
  const present = m.attendances.filter((a) => a.present);
  const admit = (username: string) => act(`${m.id}/presents`, { username });
  const remove = (username: string) => act(`${m.id}/presents/${encodeURIComponent(username)}`, undefined, "DELETE");
  return (
    <>
      <h2>Présents</h2>
      <section className="card">
        <div className="vt-count"><b>{present.length}</b><span>{present.length > 1 ? "présents" : "présent"}. Compte les gens dans la salle avant de lancer un vote : le nombre doit être le même.</span></div>
        <div className="ad-buttons">
          <button type="button" className={m.doors_open ? "btn" : "btn ghost"} onClick={() => step(m.doors_open ? "close_doors" : "open_doors")}>
            {m.doors_open ? "Démarrer l'amphi" : "Rouvrir les entrées"}
          </button>
        </div>
        <p className="muted small">{m.doors_open
          ? "Le code de l'entrée est actif. Quand l'amphi démarre, ou au premier vote lancé, il ne marche plus."
          : "L'amphi a démarré : le code de l'entrée ne marche plus. Un retardataire s'ajoute à la main."}</p>
        {waiting.length > 0 && (
          <>
            <h3>À valider ({waiting.length})</h3>
            {waiting.map((a) => (
              <div key={a.username} className="vt-person">
                <span><b>{a.name}</b><span className="muted small">{a.sub}</span></span>
                <button type="button" className="btn ghost sm" onClick={() => remove(a.username)}>Refuser</button>
                <button type="button" className="btn sm" onClick={() => admit(a.username)}>Valider</button>
              </div>
            ))}
          </>
        )}
        <PersonPicker label="Ajouter un présent à la main" onPick={(p) => admit(p.username)} />
        {present.length > 0 && (
          <details>
            <summary>Liste des présents</summary>
            {[...present].sort((a, b) => a.name.localeCompare(b.name)).map((a) => (
              <div key={a.username} className="vt-person">
                <span><b>{a.name}</b><span className="muted small">{a.sub}{a.by_hand && ` · ajouté à la main par ${a.added_by}`}</span></span>
                <button type="button" className="link danger" onClick={() => window.confirm(`Retirer ${a.name} des présents ?`) && remove(a.username)}>Retirer</button>
              </div>
            ))}
          </details>
        )}
      </section>
    </>
  );
}

// --- Un vote ---------------------------------------------------------------------------

function PollCard({ m, poll, act, onEdit }: { m: Management; poll: ManagedPoll; act: Act; onEdit: () => void }) {
  const left = useCountdown(poll.closes_at, m.now);
  const [again, setAgain] = useState<number[] | null>(null);
  const go = (action: string, extra?: object) => act(`scrutins/${poll.id}/action`, { action, ...extra });
  const n = poll.voters.length;
  const live = poll.state === "open" || poll.state === "review";
  const drop = (username: string, name: string) =>
    window.confirm(`Retirer le vote de ${name} ? Son bulletin est détruit sans être lu, et ${name} n'est plus dans les présents.`)
    && act(`scrutins/${poll.id}/votants/${encodeURIComponent(username)}`, undefined, "DELETE");
  const few = m.secured && m.attendances.filter((a) => a.present).length < 5;
  const choices = poll.options.filter((o) => o.kind !== "against");

  return (
    <section className={`card vt-poll ${poll.state}`}>
      <div className="vt-ballot-head">
        <div className="vt-title">
          {poll.association && <span className="small muted">{poll.association}</span>}
          <h3>{poll.title}</h3>
        </div>
        {poll.state === "open" && <span className={`vt-time${left <= 30 ? " last" : ""}`}>{fmtLeft(left)}</span>}
        {poll.state === "review" && <span className="vt-state">À dépouiller</span>}
        {poll.state === "cancelled" && <span className="vt-state">Annulé</span>}
      </div>
      {(poll.state === "draft" || poll.state === "open") && (
        <p className="muted small">
          {poll.options.map((o) => o.label).join(", ")}. {poll.max_choices > 1 ? `Jusqu'à ${poll.max_choices} choix` : "Un choix"}, {fmtMinutes(poll.minutes)}
          {poll.electorate.length > 0 && `, réservé à ${poll.electorate.map((a) => a.label).join(", ")}`}.
        </p>
      )}

      {poll.state === "draft" && m.state !== "ended" && (
        <>
          {m.state === "live" && few && <p className="vt-warn small">Moins de 5 présents : avec si peu de bulletins, le résultat peut trahir qui a voté quoi.</p>}
          <div className="ad-buttons">
            {m.state === "live" && (
              <button type="button" className="btn" onClick={() => window.confirm(`Lancer « ${poll.title} » pour ${fmtMinutes(poll.minutes)} ? Les choix ne changeront plus.`) && go("open")}>
                Lancer le vote
              </button>
            )}
            <button type="button" className="btn ghost" onClick={onEdit}>Modifier</button>
            <button type="button" className="btn ghost" onClick={() => window.confirm(`Supprimer « ${poll.title} » ?`) && act(`scrutins/${poll.id}`, undefined, "DELETE")}>Supprimer</button>
          </div>
        </>
      )}

      {live && (
        <>
          <div className="vt-count"><b>{n}</b><span>{n > 1 ? "votants" : "votant"}{typeof poll.electors === "number" && ` sur ${poll.electors}`}.
            {" "}{poll.state === "open" ? "Le résultat reste caché à tous jusqu'au dépouillement." : "Le vote est fini. Regarde qui a voté, retire les absents, puis dépouille."}</span></div>
          {!!poll.electors && <div className="vt-track"><span style={{ width: `${Math.min(100, (n / poll.electors) * 100)}%` }} /></div>}
          <div className="ad-buttons">
            {poll.state === "open" ? (
              <>
                <button type="button" className="btn ghost" disabled={!left} onClick={() => go("extend", { minutes: 1 })}>+ 1 min</button>
                <button type="button" className="btn ghost" onClick={() => window.confirm("Arrêter le vote maintenant ?") && go("close")}>Arrêter le vote</button>
              </>
            ) : (
              <button type="button" className="btn" onClick={() => window.confirm("Dépouiller ? Ensuite, plus aucun vote ne peut être retiré.") && go("count")}>Dépouiller</button>
            )}
            <button type="button" className="btn ghost" onClick={() => window.confirm("Annuler ce vote ? Les bulletins sont détruits sans être lus.") && go("cancel")}>Annuler le vote</button>
          </div>
        </>
      )}
      {(live || poll.state === "closed") && n > 0 && (
        <details key={poll.state} open={poll.state === "review"}>
          <summary>Qui a voté ({n}){poll.removed > 0 && `, ${poll.removed} retiré${poll.removed > 1 ? "s" : ""}`}</summary>
          {poll.voters.map((v) => (
            <div key={v.username} className="vt-person">
              <span><b>{v.name}</b><span className="muted small">{v.sub}</span>{live && !v.present && <span className="vt-warn small">N'est plus dans les présents</span>}</span>
              {live && m.secured && <button type="button" className="link danger" onClick={() => drop(v.username, v.name)}>Retirer son vote</button>}
            </div>
          ))}
        </details>
      )}

      {poll.state === "closed" && (
        <>
          <VoteResult poll={poll} />
          {!poll.published && <p className="muted small">Seuls les organisateurs voient ce résultat pour l'instant.</p>}
        </>
      )}
      {(poll.state === "closed" || poll.state === "cancelled") && (again ? (
        <div className="form">
          <p className="small">Qui garder pour le nouveau tour ?</p>
          {choices.map((o) => (
            <label key={o.id} className="check">
              <input type="checkbox" checked={again.includes(o.id)} onChange={(e) => setAgain(e.target.checked ? [...again, o.id] : again.filter((x) => x !== o.id))} />{o.label}
            </label>
          ))}
          <div className="ad-buttons">
            <button type="button" className="btn" disabled={!again.length} onClick={async () => { if (await go("again", { options: again })) setAgain(null); }}>Préparer le vote</button>
            <button type="button" className="btn ghost" onClick={() => setAgain(null)}>Annuler</button>
          </div>
        </div>
      ) : (
        <div className="ad-buttons">
          {poll.state === "closed" && !poll.published && <button type="button" className="btn" onClick={() => go("publish")}>Publier le résultat</button>}
          {m.state === "live" && <button type="button" className="btn ghost" onClick={() => setAgain(choices.map((o) => o.id))}>Nouveau tour</button>}
        </div>
      ))}
    </section>
  );
}

type Row = { kind: OptionKind; label: string; details: string };

function PollForm({ m, poll, act, onDone }: { m: Management; poll?: ManagedPoll; act: Act; onDone: () => void }) {
  const [title, setTitle] = useState(poll?.title ?? "");
  const [association, setAssociation] = useState(poll?.association ?? "");
  const [kind, setKind] = useState<OptionKind>(poll?.options[0]?.kind ?? "person");
  const [rows, setRows] = useState<Row[]>(poll?.options ?? [{ kind: "person", label: "", details: "" }]);
  const [max, setMax] = useState(poll?.max_choices ?? 1);
  const [minutes, setMinutes] = useState(poll?.minutes ?? (m.secured ? 5 : 1440));
  const [electorate, setElectorate] = useState<string[]>(poll?.electorate.map((a) => a.key) ?? []);
  const team = kind === "team";
  const filled = rows.filter((r) => r.label.trim());
  const set = (i: number, patch: Partial<Row>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const durations = [...new Set([...(m.secured ? DURATIONS : REMOTE_DURATIONS), minutes])].sort((a, b) => a - b);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const json = {
      title, association, minutes, electorate, max_choices: Math.min(max, filled.length),
      options: filled.map(({ label, details }) => ({ kind, label, details })),
    };
    if (await act(poll ? `scrutins/${poll.id}` : `${m.id}/scrutins`, json, poll ? "PUT" : "POST")) onDone();
  }

  return (
    <form className="form card" onSubmit={submit}>
      <label>Ce qu'on vote
        <input value={title} maxLength={177} required autoFocus placeholder="Bureau de l'Elec 2027" onChange={(e) => setTitle(e.target.value)} />
      </label>
      <label>Pour quelle association
        <input value={association} maxLength={77} list="vt-assos" placeholder="Facultatif" onChange={(e) => setAssociation(e.target.value)} />
        <datalist id="vt-assos">{m.channels.filter((c) => c.kind === "group").map((c) => <option key={c.key} value={c.label} />)}</datalist>
      </label>
      <div>
        <h3>Entre qui on choisit</h3>
        <div className="seg">
          <button type="button" className={team ? "" : "on"} aria-pressed={!team} onClick={() => setKind("person")}>Des personnes</button>
          <button type="button" className={team ? "on" : ""} aria-pressed={team} onClick={() => setKind("team")}>Des teams</button>
        </div>
        {rows.map((r, i) => (
          <div key={i} className="vt-row">
            <div>
              <input value={r.label} maxLength={177} aria-label={team ? "Nom de la team" : "Nom"} placeholder={team ? "Nom de la team" : "Bucque ou nom"} onChange={(e) => set(i, { label: e.target.value })} />
              {team && <input value={r.details} maxLength={777} aria-label="Membres" placeholder="Membres : Hibou, Clio…" onChange={(e) => set(i, { details: e.target.value })} />}
            </div>
            <button type="button" className="link danger" aria-label={`Retirer ${r.label || "ce choix"}`} onClick={() => setRows(rows.filter((_, j) => j !== i))}>Retirer</button>
          </div>
        ))}
        <button type="button" className="btn ghost sm" onClick={() => setRows([...rows, { kind, label: "", details: "" }])}>Ajouter un choix</button>
        {!team && (
          <PersonPicker label="ou chercher un PG dans l'annuaire" onPick={(p) => setRows([...rows.filter((r) => r.label.trim()), { kind, label: p.name, details: p.sub }])} />
        )}
        <p className="muted small">Le vote blanc est toujours proposé. S'il n'y a qu'un choix, « Contre » est ajouté.</p>
      </div>
      <div className="row">
        <label>Temps pour voter
          <select value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
            {durations.map((d) => <option key={d} value={d}>{fmtMinutes(d)}</option>)}
          </select>
        </label>
        {filled.length > 1 && (
          <label>Choix par personne
            <select value={Math.min(max, filled.length)} onChange={(e) => setMax(Number(e.target.value))}>
              {filled.map((_, i) => <option key={i} value={i + 1}>{i ? `Jusqu'à ${i + 1}` : "Un seul"}</option>)}
            </select>
          </label>
        )}
      </div>
      <div>
        <h3>Qui vote</h3>
        <div className="ad-chips">
          {!electorate.length && <span className="ad-chip">{m.secured ? "Tous les présents" : "Tous les PG"}</span>}
          {electorate.map((k) => {
            const label = m.channels.find((c) => c.key === k)?.label ?? k;
            return <span key={k} className="ad-chip">{label}<button type="button" aria-label={`Retirer ${label}`} onClick={() => setElectorate(electorate.filter((x) => x !== k))}>×</button></span>;
          })}
        </div>
        <select value="" aria-label="Limiter à une prom's ou une association" onChange={(e) => setElectorate([...electorate, e.target.value])}>
          <option value="" disabled>Limiter à une prom's ou une association…</option>
          {m.channels.filter((c) => !electorate.includes(c.key)).map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
        </select>
      </div>
      <div className="ad-buttons">
        <button className="btn" disabled={!filled.length}>Enregistrer</button>
        <button type="button" className="btn ghost" onClick={onDone}>Annuler</button>
      </div>
    </form>
  );
}
