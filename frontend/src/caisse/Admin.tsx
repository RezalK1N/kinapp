import { useEffect, useState } from "react";
import { api } from "../api";
import { fmtAgo } from "../format";
import { errorText, post, useCaisse, usePoll, type Entity, type Perm } from "./lib";
import { Empty, Modal, Suggest } from "./ui";

type Right = { id: number; username: string; name: string; full_name: string; entity: number | null; entity_name: string; perms: Perm[]; active: boolean; remote: boolean };
type Person = { username: string; name: string; full_name: string };
type Log = { id: number; date: string; user: string; action: string; detail: string };

export default function Admin() {
  const { session, reloadSession, reloadPgs, say } = useCaisse();
  const rights = usePoll<Right[]>("droits");
  const log = usePoll<Log[]>("journal");
  const [edit, setEdit] = useState<Right | "new" | null>(null);
  const [place, setPlace] = useState<Entity | null>(null);
  const [copy, setCopy] = useState(false);
  const refresh = () => { rights.reload(); log.reload(); };
  if (rights.error) return <p className="error">{rights.error}</p>;
  return (
    <>
      <h1>Administration</h1>
      <div className="ks-title"><h2>Débucqueurs et droits</h2><button className="btn sm" onClick={() => setEdit("new")}>Donner des droits</button></div>
      <p className="muted">La team Rézal a tous les droits partout. {session.test_mode && "Pendant les tests, elle seule peut ouvrir ce site : les droits donnés ici serviront à l'ouverture."}</p>
      {rights.data?.length === 0 ? <Empty>Personne d'autre n'a de droits.</Empty> : (
        <ul className="ks-tickets">
          {rights.data?.map((r) => (
            <li key={r.id} className={r.active ? "" : "off"}>
              <div className="ks-grow"><button type="button" className="ks-name" onClick={() => setEdit(r)}>{r.name}</button> <span className="muted small">{r.full_name}, {r.entity_name}</span>
                <span className="ks-badges">{r.perms.map((p) => <span key={p} className="ks-tag">{session.perm_labels[p]}</span>)}{r.remote && <span className="ks-tag">hors des caisses</span>}{!r.active && <span className="ks-tag bad">désactivé</span>}</span></div>
              <button type="button" className="link" onClick={() => api(`caisse/droits/${r.id}`, { method: "PATCH", json: { active: !r.active } }).then(refresh).catch((e) => say(errorText(e), true))}>{r.active ? "Désactiver" : "Réactiver"}</button>
            </li>
          ))}
        </ul>
      )}
      <h2>PC de caisse</h2>
      <p className="muted">Sans le droit « hors des caisses », on ne débucque que depuis ces adresses. Ouvrir le site sur un PC déclaré choisit son lieu tout seul. Ce poste : {session.ip ?? "adresse inconnue"}.</p>
      <ul className="ks-tickets">
        {session.entities.map((e) => (
          <li key={e.id}><div className="ks-grow"><b>{e.name}</b><span className="muted small">{e.register_ips || "aucune caisse déclarée"}</span></div><button type="button" className="link" onClick={() => setPlace(e)}>Modifier</button></li>
        ))}
      </ul>
      <h2>Données</h2>
      <div className="row">
        {session.database_url && <a className="btn ghost" href={session.database_url} target="_blank" rel="noopener">Ouvrir la base de données</a>}
        {session.test_mode && <button className="btn ghost" onClick={() => setCopy(true)}>Recopier l'ancienne Kfet</button>}
      </div>
      <h2>Journal</h2>
      <ul className="ks-tickets">
        {log.data?.map((l) => <li key={l.id}><div className="ks-grow"><b>{l.action}</b><span className="ks-what">{l.detail}</span><span className="muted small">{fmtAgo(l.date)}, {l.user}</span></div></li>)}
      </ul>
      {edit && <RightForm right={edit === "new" ? null : edit} close={() => setEdit(null)} done={() => { setEdit(null); refresh(); say("Droits enregistrés."); }} />}
      {place && <PlaceForm entity={place} close={() => setPlace(null)} done={() => { setPlace(null); reloadSession(); log.reload(); say("Caisses enregistrées."); }} />}
      {copy && (
        <Modal title="Recopier l'ancienne Kfet ?" danger action="Tout effacer et recopier" onClose={() => setCopy(false)} onSubmit={async () => {
          await post("copie", { confirm: true });
          setCopy(false);
          reloadSession();
          reloadPgs();
          log.reload();
          say("Copie faite : soldes et produits du moment.");
        }}>
          <p>Toutes les opérations faites ici pendant les tests sont effacées, avec les PG et produits ajoutés ici. Les soldes et les produits actuels de l'ancienne Kfet les remplacent. L'ancienne Kfet n'est que lue.</p>
        </Modal>
      )}
    </>
  );
}

function PlaceForm({ entity, close, done }: { entity: Entity; close: () => void; done: () => void }) {
  const { session } = useCaisse();
  const [ips, setIps] = useState(entity.register_ips);
  return (
    <Modal title={`Caisses de ${entity.name}`} action="Enregistrer" onClose={close} onSubmit={async () => { await api(`caisse/lieux/${entity.id}`, { method: "PATCH", json: { register_ips: ips } }); done(); }}>
      <label>Adresses IP ou réseaux, séparés par des virgules<input autoFocus maxLength={300} value={ips} onChange={(e) => setIps(e.target.value)} placeholder="192.0.2.10, 192.0.2.16/28" /></label>
      {session.ip && !ips.includes(session.ip) && <button type="button" className="link" onClick={() => setIps(ips.trim() ? `${ips}, ${session.ip}` : session.ip!)}>Ajouter ce poste ({session.ip})</button>}
    </Modal>
  );
}

function RightForm({ right, close, done }: { right: Right | null; close: () => void; done: () => void }) {
  const { session } = useCaisse();
  const [person, setPerson] = useState<Person | null>(right);
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Person[]>([]);
  const [entity, setEntity] = useState(right?.entity ? String(right.entity) : "");
  const [perms, setPerms] = useState<Perm[]>(right?.perms ?? ["debit"]);
  const [remote, setRemote] = useState(right?.remote ?? false);
  useEffect(() => {
    if (q.trim().length < 2) return setFound([]);
    let alive = true;
    const t = setTimeout(() => api<Person[]>(`caisse/comptes?q=${encodeURIComponent(q.trim())}`).then((r) => alive && setFound(r)).catch(() => {}), 200);
    return () => { alive = false; clearTimeout(t); };
  }, [q]);
  return (
    <Modal title={right ? `Droits de ${right.name}` : "Donner des droits"} action="Enregistrer" disabled={!person || !perms.length} onClose={close} onSubmit={async () => {
      if (right) await api(`caisse/droits/${right.id}`, { method: "PATCH", json: { perms, remote } });
      else await post("droits", { username: person!.username, entity: entity ? Number(entity) : null, perms, remote });
      done();
    }}>
      {!right && (person ? <p><b>{person.name}</b> <span className="muted">{person.full_name}</span> <button type="button" className="link" onClick={() => setPerson(null)}>changer</button></p> : (
        <Suggest value={q} onChange={setQ} options={found} keyOf={(p) => p.username} label="Chercher une personne" placeholder="Bucque, nom ou identifiant" autoFocus
          render={(p) => <span className="ks-grow"><b>{p.name}</b> <span className="muted small">{p.full_name}</span></span>} onPick={setPerson} />
      ))}
      {!right && (
        <label>Où<select value={entity} onChange={(e) => { setEntity(e.target.value); if (e.target.value) setPerms(perms.filter((p) => p !== "admin")); }}>
          <option value="">Partout</option>{session.entities.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}</select></label>
      )}
      <fieldset className="ks-radios col"><legend>Droits</legend>
        {(Object.keys(session.perm_labels) as Perm[]).map((p) => (
          <label key={p} className="check"><input type="checkbox" checked={perms.includes(p)} disabled={p === "admin" && !!entity}
            onChange={(e) => setPerms(e.target.checked ? [...perms, p] : perms.filter((x) => x !== p))} />{session.perm_labels[p]}</label>
        ))}
        <label className="check"><input type="checkbox" checked={remote} onChange={(e) => setRemote(e.target.checked)} />Hors des caisses (depuis un téléphone, n'importe où)</label>
      </fieldset>
      {right && <button type="button" className="link danger" onClick={() => api(`caisse/droits/${right.id}`, { method: "DELETE" }).then(done)}>Retirer tous ces droits</button>}
    </Modal>
  );
}
