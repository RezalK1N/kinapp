import { useEffect, useState } from "react";
import { api } from "../api";
import { fmtAgo } from "../format";
import { errorText, LEVELS, post, useCaisse, usePoll, type Entity, type Perm } from "./lib";
import { Empty, Modal, Suggest } from "./ui";

type Right = { id: number; username: string; name: string; full_name: string; entity: number | null; entity_name: string; perms: Perm[]; level: number; active: boolean; remote: boolean };
type Person = { username: string; name: string; full_name: string };
type Level = { key: string; label: string; level: number };
type OldCodes = {
  readable: { codes: boolean; levels: boolean; free: boolean; kitchen: boolean }; codes: number; levels: number; free: number; kitchen: number;
  hidden: number; refused: { product: string; code: string; why: string }[];
};
type Log = { id: number; date: string; user: string; action: string; detail: string };

export default function Admin() {
  const { session, reloadSession, reloadPgs, say } = useCaisse();
  const rights = usePoll<Right[]>("droits");
  const log = usePoll<Log[]>("journal");
  const [edit, setEdit] = useState<Right | "new" | null>(null);
  const [place, setPlace] = useState<Entity | null>(null);
  const [copy, setCopy] = useState(false);
  const [codes, setCodes] = useState(false);
  const levels = usePoll<Level[]>("degres");
  const refresh = () => { rights.reload(); log.reload(); };
  if (rights.error) return <p className="error">{rights.error}</p>;
  return (
    <>
      <h1>Administration</h1>
      <div className="ks-title"><h2>Débucqueurs et droits</h2><button className="btn sm" onClick={() => setEdit("new")}>Donner des droits</button></div>
      <p className="muted">La team Rézal a tous les droits partout. {session.test_mode && "Pendant les tests, seuls elle et les trésoriers (groupe Grip'ss O) ouvrent ce site : les droits donnés ici serviront à l'ouverture."}</p>
      {rights.data?.length === 0 ? <Empty>Personne d'autre n'a de droits.</Empty> : (
        <ul className="ks-tickets">
          {rights.data?.map((r) => (
            <li key={r.id} className={r.active ? "" : "off"}>
              <div className="ks-grow"><button type="button" className="ks-name" onClick={() => setEdit(r)}>{r.name}</button> <span className="muted small">{r.full_name}, {r.entity_name}</span>
                <span className="ks-badges"><span className="ks-tag">degré {r.level}</span>{r.perms.map((p) => <span key={p} className="ks-tag">{session.perm_labels[p]}</span>)}{r.remote && <span className="ks-tag">hors des caisses</span>}{!r.active && <span className="ks-tag bad">désactivé</span>}</span></div>
              <button type="button" className="link" onClick={() => api(`caisse/droits/${r.id}`, { method: "PATCH", json: { active: !r.active } }).then(refresh).catch((e) => say(errorText(e), true))}>{r.active ? "Désactiver" : "Réactiver"}</button>
            </li>
          ))}
        </ul>
      )}
      <h2>Degrés</h2>
      <p className="muted">Chaque débucqueur a un degré de 0 à 5. Il vend les articles de son degré et en dessous (le degré d'un article se règle dans Produits). Les actions sur les soldes s'ouvrent à partir du degré choisi ici.</p>
      <div className="ks-two ks-levels">
        {levels.data?.map((l) => (
          <label key={l.key}>{l.label}
            <select value={l.level} onChange={(e) => api("caisse/degres", { method: "PATCH", json: { [l.key]: Number(e.target.value) } })
              .then(() => { levels.reload(); reloadSession(); log.reload(); say("Degré enregistré."); }).catch((x) => say(errorText(x), true))}>
              {LEVELS.map((n) => <option key={n} value={n}>{n === 5 ? "degré 5" : `degré ${n} et plus`}</option>)}
            </select></label>
        ))}
      </div>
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
        <button className="btn ghost" onClick={() => setCodes(true)}>Reprendre les codes de l'ancien site</button>
        {session.test_mode && <button className="btn ghost" onClick={() => setCopy(true)}>Recopier l'ancienne Kfet</button>}
      </div>
      <h2>Journal</h2>
      <ul className="ks-tickets">
        {log.data?.map((l) => <li key={l.id}><div className="ks-grow"><b>{l.action}</b><span className="ks-what">{l.detail}</span><span className="muted small">{fmtAgo(l.date)}, {l.user}</span></div></li>)}
      </ul>
      {edit && <RightForm right={edit === "new" ? null : edit} levels={levels.data ?? []} close={() => setEdit(null)} done={() => { setEdit(null); refresh(); say("Droits enregistrés."); }} />}
      {place && <PlaceForm entity={place} close={() => setPlace(null)} done={() => { setPlace(null); reloadSession(); log.reload(); say("Caisses enregistrées."); }} />}
      {codes && <CodesForm close={() => setCodes(false)} done={() => { setCodes(false); log.reload(); say("Codes et degrés repris."); }} />}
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

function RightForm({ right, levels, close, done }: { right: Right | null; levels: Level[]; close: () => void; done: () => void }) {
  const { session } = useCaisse();
  const [person, setPerson] = useState<Person | null>(right);
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Person[]>([]);
  const [entity, setEntity] = useState(right?.entity ? String(right.entity) : "");
  const [perms, setPerms] = useState<Perm[]>(right?.perms ?? ["debit"]);
  const [level, setLevel] = useState(right?.level ?? 0);
  const [remote, setRemote] = useState(right?.remote ?? false);
  const opens = levels.filter((l) => l.level <= level).map((l) => l.label.toLowerCase());
  useEffect(() => {
    if (q.trim().length < 2) return setFound([]);
    let alive = true;
    const t = setTimeout(() => api<Person[]>(`caisse/comptes?q=${encodeURIComponent(q.trim())}`).then((r) => alive && setFound(r)).catch(() => {}), 200);
    return () => { alive = false; clearTimeout(t); };
  }, [q]);
  return (
    <Modal title={right ? `Droits de ${right.name}` : "Donner des droits"} action="Enregistrer" disabled={!person || !perms.length} onClose={close} onSubmit={async () => {
      if (right) await api(`caisse/droits/${right.id}`, { method: "PATCH", json: { perms, level, remote } });
      else await post("droits", { username: person!.username, entity: entity ? Number(entity) : null, perms, level, remote });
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
      <label>Degré
        <select value={level} onChange={(e) => setLevel(Number(e.target.value))}>{LEVELS.map((n) => <option key={n} value={n}>{n}</option>)}</select>
        <span className="muted small">{!perms.includes("debit") ? "Le degré ne sert qu'avec le droit de débucquer." : `Vend les articles jusqu'au degré ${level}${opens.length ? `. Peut aussi : ${opens.join(" ; ")}` : ", sans toucher aux soldes"}.`}</span></label>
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

/** Codes et degrés de l'ancien site, sans refaire toute la copie. */
function CodesForm({ close, done }: { close: () => void; done: () => void }) {
  const { data, error } = usePoll<OldCodes>("codes");
  const found = data ? data.codes + data.levels + data.free + data.kitchen + data.hidden : 0;
  return (
    <Modal title="Reprendre les codes de l'ancien site" action="Reprendre" disabled={!found} onClose={close} onSubmit={async () => { await post("codes"); done(); }}>
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Lecture de l'ancienne Kfet…</p>}
      {data && !data.readable.codes && (
        <p className="ks-alert">Kinapp n'a pas encore le droit de lire les codes dans la base de l'ancienne Kfet. La ligne à y lancer est dans docs/caisse.md, « Mise en route ».</p>
      )}
      {data?.readable.codes && (
        <>
          <p>{data.codes} codes, {data.levels} degrés d'article, {data.free} prix libres et {data.kitchen} catégories biffute à reprendre.
            {data.hidden > 0 && ` ${data.hidden} fausses entrées de recharge sortent de la carte.`}</p>
          <p className="muted small">Les soldes, les opérations et ce que tu as déjà réglé ici ne changent pas.</p>
          {data.refused.length > 0 && (
            <details><summary>{data.refused.length} codes impossibles à reprendre</summary>
              <ul className="ks-orders">{data.refused.map((r) => <li key={r.product + r.code}><span className="ks-code">{r.code}</span><span className="ks-grow">{r.product}</span><span className="muted small">{r.why}</span></li>)}</ul></details>
          )}
        </>
      )}
    </Modal>
  );
}
