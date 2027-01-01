import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  api, type AdminChannel, type AdminLevel, type AdminOverview, type AdminPg, type AdminRight, type AdminRole,
  type AssociationPage, type BoolRow, type FaceAccess, type FaceSearch, type JournalPage,
} from "../api";
import { useAuth, useMe } from "../auth";
import { CertBadge, RolePill } from "../components/Cert";
import Levels from "../components/Levels";
import PersonPicker from "../components/PersonPicker";
import ReviewQueue from "../components/ReviewQueue";
import { TagChip, useTagList } from "../components/Tags";
import { useApi } from "../hooks";
import { around } from "./PhotosMe";

/** Page Administration, façon modération Discord : rôles, PG, canaux, propositions, journal.
 *  Chacun ne voit que les onglets de ses permissions. Un Zident règle ses membres sur la page de sa
 *  boquette (`Boquettes.tsx`) et n'a ici que les bool'ss et les propositions. */

const GENERAL: { target: AdminRight["target"]; label: string; hint: string }[] = [
  { target: "all", label: "Tout le monde", hint: "Tous les PG connectés" },
  { target: "proms", label: "Toutes les prom's", hint: "Chaque canal de prom's" },
  { target: "zident", label: "Son association", hint: "Là où il est Zident" },
  { target: "member", label: "Ses associations", hint: "Là où il est simple membre" },
];
const PERMS = [
  { key: "pin", label: "Épingler une info à l'accueil" },
  { key: "suspend", label: "Suspendre un PG" },
  { key: "channels", label: "Gérer les associations et les canaux" },
  { key: "log", label: "Voir le journal" },
  { key: "roles", label: "Gérer les rôles" },
  { key: "votes", label: "Organiser les votes" },
];
const LEVEL_WORD = { propose: "Proposer", publish: "Publier", review: "Valider" };

const errorOf = (e: unknown) => (e as Error).message;

export default function Administration() {
  const me = useMe();
  const { refresh } = useAuth();
  const { data, error, reload } = useApi<AdminOverview>("administration");
  const [params, setParams] = useSearchParams();
  const [dirty, setDirty] = useState(false);
  const has = (p: string) => me.admin_perms.includes(p);

  const tabs = [
    ...(has("roles") ? [{ key: "roles", label: "Rôles" }] : []),
    ...(has("roles") || has("channels") || has("suspend") ? [{ key: "pg", label: "PG" }] : []),
    ...(has("channels") ? [{ key: "canaux", label: "Canaux et associations" }] : []),
    ...(has("channels") || me.managed_associations.length
      ? [{ key: "boolss", label: `Bool'ss${me.boolss_to_review ? ` (${me.boolss_to_review})` : ""}` }] : []),
    ...(has("channels") ? [{ key: "tags", label: "Tags" }] : []),
    ...(me.can_review ? [{ key: "valider", label: "À valider" }] : []),
    ...(data?.admin ? [{ key: "visages", label: "Reconnaissance faciale" }] : []),
    ...(has("log") ? [{ key: "journal", label: "Journal" }] : []),
  ];
  const first = has("roles") ? "roles" : tabs[0]?.key;
  const tab = tabs.some((t) => t.key === params.get("onglet")) ? params.get("onglet")! : first;
  const changed = () => { reload(); refresh(); };

  // Fermer l'onglet du navigateur avec un rôle modifié : le navigateur demande confirmation.
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const go = (key: string) => {
    if (dirty && !window.confirm("Quitter sans enregistrer les modifications du rôle ?")) return;
    setDirty(false);
    setParams({ onglet: key }, { replace: true });
  };

  return (
    <div className="page ad">
      <h1>Administration</h1>
      {me.managed_associations.length > 0 && (
        <p className="small">Pages dont tu es Zident : {me.managed_associations.map((a, i) => (
          <span key={a.key}>{i > 0 && ", "}<Link to={`/boquettes/${a.key}`} className="lien">{a.label}</Link></span>
        ))}</p>
      )}
      {tabs.length > 1 && (
        <div className="ad-tabs no-swipe" role="tablist">
          {tabs.map((t) => (
            <button key={t.key} type="button" role="tab" aria-selected={t.key === tab} onClick={() => go(t.key)}>{t.label}</button>
          ))}
        </div>
      )}
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Chargement…</p>}
      {data && tab === "roles" && <Roles data={data} onChange={changed} dirty={dirty} setDirty={setDirty} />}
      {data && tab === "pg" && <People />}
      {data && tab === "canaux" && <Channels data={data} onChange={changed} />}
      {tab === "boolss" && <Boolss onChange={refresh} />}
      {tab === "tags" && <Topics />}
      {tab === "valider" && <ReviewQueue onChange={() => undefined} />}
      {tab === "visages" && <Faces />}
      {tab === "journal" && <Journal />}
    </div>
  );
}

// --- Rôles -------------------------------------------------------------------------

const NEW: AdminRole = {
  id: 0, name: "", color: "#2e6f8e", locked: false, active: true, groups: [], proms: [], users: [], kinapp_roles: [],
  zidents: false, everyone: false, perms: [], rights: [], count: 0,
};

function Roles({ data, onChange, dirty, setDirty }: {
  data: AdminOverview; onChange: () => void; dirty: boolean; setDirty: (d: boolean) => void;
}) {
  const [open, setOpen] = useState<number | null>(null); // null : rien choisi (liste seule sur téléphone)
  const pick = (id: number | null) => {
    if (dirty && !window.confirm("Quitter ce rôle sans enregistrer les modifications ?")) return;
    setDirty(false);
    setOpen(id);
  };
  const role = open === 0 ? NEW : data.roles.find((r) => r.id === open) ?? null;
  const shown = role ?? data.roles[0] ?? NEW;
  return (
    <div className="ad-split" data-open={open !== null}>
      <div className="ad-side">
        {data.roles.map((r) => (
          <button key={r.id} type="button" className="ad-item" aria-current={shown.id === r.id} onClick={() => pick(r.id)}>
            <span className="ad-dot" style={{ background: r.color }} aria-hidden="true" />
            <span className="ad-item-main"><b>{r.name}</b>{!r.active && <span className="muted small">désactivé</span>}</span>
            <span className="muted small">{r.count === null ? "tous" : `${r.count} PG`}</span>
          </button>
        ))}
        <button type="button" className="ad-new" onClick={() => pick(0)}>Créer un rôle</button>
      </div>
      <div className="ad-main">
        <button type="button" className="link ad-back" onClick={() => pick(null)}>← Tous les rôles</button>
        <RoleEditor key={`${shown.id}`} role={shown} data={data} setDirty={setDirty}
          onSaved={(id) => { setDirty(false); setOpen(id); onChange(); }} />
      </div>
    </div>
  );
}

function RoleEditor({ role, data, setDirty, onSaved }: {
  role: AdminRole; data: AdminOverview; setDirty: (d: boolean) => void; onSaved: (id: number | null) => void;
}) {
  const [saved, setSaved] = useState(role);
  const [r, setR] = useState(role);
  const [split, setSplit] = useState(role.rights.some((x) => x.level !== x.event_level));
  const [adding, setAdding] = useState<"group" | "proms" | "pg" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const dirty = JSON.stringify(r) !== JSON.stringify(saved);
  useEffect(() => { setDirty(dirty); }, [dirty]); // eslint-disable-line react-hooks/exhaustive-deps
  const edit = (patch: Partial<AdminRole>) => { setR({ ...r, ...patch }); setError(null); };

  const find = (target: string, audience: string | null) => r.rights.find((x) => x.target === target && x.audience === audience);
  const setLevel = (target: AdminRight["target"], audience: string | null, patch: Partial<AdminRight>) => {
    const cur = find(target, audience) ?? { target, audience, level: 0 as AdminLevel, event_level: 0 as AdminLevel };
    const next = { ...cur, ...patch };
    const others = r.rights.filter((x) => x !== find(target, audience));
    // « Rien » sur une ligne générale = pas de droit ; sur un canal précis, c'est une vraie exception.
    const empty = target !== "audience" && !next.level && !next.event_level;
    const order = (x: AdminRight) => GENERAL.findIndex((g) => g.target === x.target);
    edit({ rights: empty ? others : [...others, next].sort((a, b) => (order(a) + 9) % 9 - (order(b) + 9) % 9 || (a.audience ?? "").localeCompare(b.audience ?? "")) });
  };
  const exceptions = r.rights.filter((x) => x.target === "audience");
  const channelOf = (key: string | null) => data.channels.find((c) => c.key === key);
  const free = data.channels.filter((c) => !exceptions.some((x) => x.audience === c.key));

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const json = { ...r, users: r.users.map((u) => u.username) };
      const done = await api<AdminRole>(r.id ? `administration/roles/${r.id}` : "administration/roles", { method: r.id ? "PUT" : "POST", json });
      setSaved(done);
      setR(done);
      onSaved(done.id);
    } catch (e) {
      setError(errorOf(e));
    } finally {
      setBusy(false);
    }
  }
  async function remove() {
    if (!window.confirm(`Supprimer le rôle « ${saved.name} » ? Ses membres perdent les droits qu'il donne.`)) return;
    try {
      await api(`administration/roles/${r.id}`, { method: "DELETE" });
      onSaved(null);
    } catch (e) {
      setError(errorOf(e));
    }
  }

  const chips: { kind: string; label: string; title?: string; off: Partial<AdminRole> }[] = [
    ...(r.everyone ? [{ kind: "Tous", label: "les PG", off: { everyone: false } }] : []),
    ...(r.zidents ? [{ kind: "Tous", label: "les Zidents", off: { zidents: false } }] : []),
    ...r.groups.map((g) => ({ kind: "Groupe", label: g, off: { groups: r.groups.filter((x) => x !== g) } })),
    ...r.kinapp_roles.map((g) => ({ kind: "Rôle Kinapp", label: g, off: { kinapp_roles: r.kinapp_roles.filter((x) => x !== g) } })),
    ...r.proms.map((p) => ({ kind: "Prom's", label: p, off: { proms: r.proms.filter((x) => x !== p) } })),
    ...r.users.map((u) => ({ kind: "PG", label: u.name, title: u.by ? `Ajouté par ${u.by}` : undefined, off: { users: r.users.filter((x) => x !== u) } })),
  ];

  return (
    <>
      {r.locked ? (
        <div className="ad-head"><h2>{r.name}</h2><span className="chip">Verrouillé, a tous les droits</span></div>
      ) : (
        <div className="ad-head">
          <input type="color" value={r.color} aria-label="Couleur du rôle" onChange={(e) => edit({ color: e.target.value })} />
          <input className="ad-name" value={r.name} maxLength={77} placeholder="Nom du rôle" aria-label="Nom du rôle"
            onChange={(e) => edit({ name: e.target.value })} />
        </div>
      )}

      <section>
        <h3>Qui a ce rôle</h3>
        <div className="ad-chips">
          {chips.map((c) => (
            <span key={`${c.kind}${c.label}`} className="ad-chip" title={c.title}>
              <span className="muted small">{c.kind}</span> {c.label}
              {!r.locked && <button type="button" aria-label={`Retirer ${c.label}`} onClick={() => edit(c.off)}>×</button>}
            </span>
          ))}
          {!chips.length && <span className="muted">Personne pour l'instant.</span>}
        </div>
        {!r.locked && (
          <>
            <div className="ad-buttons">
              {([["group", "Ajouter un groupe"], ["proms", "Ajouter une prom's"], ["pg", "Ajouter un PG"]] as const).map(([k, label]) => (
                <button key={k} type="button" className="btn ghost sm" aria-expanded={adding === k} onClick={() => setAdding(adding === k ? null : k)}>{label}</button>
              ))}
            </div>
            {adding === "group" && (
              <label className="ad-add">Groupe
                <select value="" autoFocus onChange={(e) => {
                  const v = e.target.value;
                  edit(v === "*z" ? { zidents: true } : v === "*all" ? { everyone: true } : { groups: [...r.groups, v] });
                  setAdding(null);
                }}>
                  <option value="" disabled>Choisir…</option>
                  <optgroup label="Kinapp">
                    {!r.zidents && <option value="*z">Tous les Zidents</option>}
                    {!r.everyone && <option value="*all">Tous les PG</option>}
                  </optgroup>
                  <optgroup label="Groupes LDAP (gérés dans niki)">
                    {data.groups.filter((g) => !r.groups.some((x) => x.toLowerCase() === g.name)).map((g) => (
                      <option key={g.name} value={g.name}>{g.name} ({g.count})</option>
                    ))}
                  </optgroup>
                </select>
              </label>
            )}
            {adding === "proms" && (
              <label className="ad-add">Prom's
                <select value="" autoFocus onChange={(e) => { edit({ proms: [...r.proms, e.target.value] }); setAdding(null); }}>
                  <option value="" disabled>Choisir…</option>
                  {data.proms_choices.filter((p) => !r.proms.includes(p)).map((p) => <option key={p}>{p}</option>)}
                </select>
              </label>
            )}
            {adding === "pg" && (
              <PersonPicker label="PG à ajouter" autoFocus onPick={(p) => {
                if (!r.users.some((u) => u.username.toLowerCase() === p.username.toLowerCase())) edit({ users: [...r.users, { ...p, by: "" }] });
                setAdding(null);
              }} />
            )}
          </>
        )}
      </section>

      <section>
        <div className="ad-sechead">
          <h3>Où ce rôle publie</h3>
          {!r.locked && (
            <label className="check">
              <input type="checkbox" checked={split} onChange={(e) => {
                setSplit(e.target.checked);
                if (!e.target.checked) edit({ rights: r.rights.map((x) => ({ ...x, event_level: x.level })) });
              }} />
              Régler les infos et l'agenda séparément
            </label>
          )}
        </div>
        {GENERAL.map((g) => (
          <LevelRow key={g.target} label={g.label} hint={g.hint} right={find(g.target, null)} split={split} disabled={r.locked}
            onSet={(patch) => setLevel(g.target, null, patch)} />
        ))}
        {exceptions.map((x) => (
          <LevelRow key={x.audience} label={channelOf(x.audience)?.label ?? x.audience ?? ""} hint="Exception : l'emporte sur les lignes du dessus"
            right={x} split={split} disabled={r.locked} onSet={(patch) => setLevel("audience", x.audience, patch)}
            onRemove={() => edit({ rights: r.rights.filter((y) => y !== x) })} />
        ))}
        {!r.locked && free.length > 0 && (
          <select className="ad-exception" value="" aria-label="Ajouter une exception pour un canal"
            onChange={(e) => setLevel("audience", e.target.value, { level: 0, event_level: 0 })}>
            <option value="" disabled>Ajouter une exception pour un canal…</option>
            {free.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
          </select>
        )}
      </section>

      <section>
        <h3>Autres permissions</h3>
        {PERMS.map((p) => (
          <label key={p.key} className="ad-perm">
            <span>{p.label}</span>
            <input type="checkbox" checked={r.perms.includes(p.key)} disabled={r.locked}
              onChange={(e) => edit({ perms: PERMS.map((x) => x.key).filter((k) => (k === p.key ? e.target.checked : r.perms.includes(k))) })} />
          </label>
        ))}
      </section>

      {!r.locked && r.id > 0 && (
        <div className="ad-buttons">
          <button type="button" className="btn ghost sm" onClick={() => edit({ active: !r.active })}>
            {r.active ? "Désactiver ce rôle" : "Réactiver ce rôle"}
          </button>
          <button type="button" className="btn danger sm" onClick={remove}>Supprimer ce rôle</button>
        </div>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      {dirty && (
        <div className="ad-savebar" role="status">
          <span>Modifications non enregistrées</span>
          <span>
            <button type="button" onClick={() => { setR(saved); setSplit(saved.rights.some((x) => x.level !== x.event_level)); setError(null); }}>Annuler</button>
            <button type="button" className="go" disabled={busy || !r.name.trim()} onClick={save}>Enregistrer</button>
          </span>
        </div>
      )}
    </>
  );
}

function LevelRow({ label, hint, right, split, disabled, onSet, onRemove }: {
  label: string; hint: string; right?: AdminRight; split: boolean; disabled?: boolean;
  onSet: (patch: Partial<AdminRight>) => void; onRemove?: () => void;
}) {
  const level = right?.level ?? 0;
  const event = right?.event_level ?? 0;
  return (
    <div className="ad-row">
      <div className="ad-row-label">
        <b>{label}</b>
        <span className="muted small">{hint}</span>
        {onRemove && !disabled && <button type="button" className="link" onClick={onRemove}>Retirer l'exception</button>}
      </div>
      <div className="ad-levels">
        {split ? (
          <>
            <Levels name={`${label}, infos`} caption="Infos" value={level} disabled={disabled} onSet={(v) => onSet({ level: v })} />
            <Levels name={`${label}, agenda`} caption="Agenda" value={event} disabled={disabled} onSet={(v) => onSet({ event_level: v })} />
          </>
        ) : (
          <Levels name={label} value={level} disabled={disabled} onSet={(v) => onSet({ level: v, event_level: v })} />
        )}
      </div>
    </div>
  );
}

// --- PG ----------------------------------------------------------------------------

function People() {
  const [who, setWho] = useState<string | null>(null);
  return (
    <div className="ad-narrow">
      <PersonPicker label="Chercher un PG" onPick={(p) => setWho(p.username)} />
      {who ? <Person key={who} username={who} /> : <p className="muted">Cherche un PG pour voir ses rôles, ce qu'il peut faire et d'où ça vient.</p>}
    </div>
  );
}

function Person({ username }: { username: string }) {
  const { data: p, error, reload } = useApi<AdminPg>(`administration/pg/${encodeURIComponent(username)}`);
  const [suspending, setSuspending] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  if (error) return <p className="error">{error}</p>;
  if (!p) return <p className="muted">Chargement…</p>;
  const lift = async () => {
    try {
      await api(`administration/pg/${encodeURIComponent(username)}/suspension`, { method: "DELETE" });
      reload();
    } catch (e) {
      setMsg(errorOf(e));
    }
  };
  return (
    <>
      <div className="ad-sechead">
        <div><h2>{p.name}</h2><span className="muted small">{p.sub}</span></div>
        {p.can_suspend && (p.suspension
          ? <button type="button" className="btn ghost sm" onClick={lift}>Lever la suspension</button>
          : <button type="button" className="btn ghost sm" onClick={() => setSuspending(!suspending)}>Suspendre ses publications</button>)}
      </div>
      {msg && <p className="error">{msg}</p>}
      {suspending && !p.suspension && <SuspendForm username={username} onDone={() => { setSuspending(false); reload(); }} />}
      {p.suspension && (
        <p className="ad-suspended">
          Suspendu jusqu'au {fmt(p.suspension.until, false)}{p.suspension.by ? ` par ${p.suspension.by}` : ""} : « {p.suspension.reason} ».
          Il garde ses rôles, mais ne peut ni publier ni proposer.
        </p>
      )}
      {!p.has_account ? <p className="muted">Ce PG ne s'est jamais connecté à Kinapp : ses droits s'afficheront après sa première connexion.</p> : (
        <>
          <section>
            <h3>Ses rôles, et d'où ils viennent</h3>
            {p.roles.map((r) => (
              <div key={r.id} className="ad-line">
                <span><span className="ad-dot" style={{ background: r.color }} aria-hidden="true" /> <b>{r.name}</b></span><span className="muted">{r.why}</span>
              </div>
            ))}
            {!p.roles.length && <p className="muted">Aucun rôle.</p>}
          </section>
          <section>
            <h3>Ce qu'il peut faire</h3>
            {p.rights.map((r) => (
              <div key={r.key} className="ad-line">
                <b>{r.label}</b>
                <span>
                  {r.level === r.event_level
                    ? r.level && LEVEL_WORD[r.level]
                    : `${r.level ? LEVEL_WORD[r.level] : "Rien"} (infos), ${r.event_level ? LEVEL_WORD[r.event_level] : "Rien"} (agenda)`}
                  {r.by && <span className="muted"> · {r.by}</span>}
                </span>
              </div>
            ))}
            {PERMS.filter((x) => p.perms.includes(x.key)).map((x) => <div key={x.key} className="ad-line"><b>{x.label}</b></div>)}
            {!p.rights.length && !p.perms.length && <p className="muted">Seulement son agenda perso.</p>}
          </section>
        </>
      )}
    </>
  );
}

function SuspendForm({ username, onDone }: { username: string; onDone: () => void }) {
  const inAWeek = new Date(Date.now() + 7 * 86400_000);
  const [until, setUntil] = useState(isoDay(inAWeek));
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await api(`administration/pg/${encodeURIComponent(username)}/suspension`, { method: "POST", json: { until, reason } });
      onDone();
    } catch (err) {
      setError(errorOf(err));
    }
  }
  return (
    <form className="form card" onSubmit={submit}>
      <label>Jusqu'au (inclus)<input type="date" value={until} min={isoDay(new Date())} required onChange={(e) => setUntil(e.target.value)} /></label>
      <label>Motif (il le verra)<input value={reason} maxLength={377} required onChange={(e) => setReason(e.target.value)} /></label>
      {error && <p className="error small">{error}</p>}
      <button className="btn danger">Suspendre</button>
    </form>
  );
}

const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const fmt = (d: string, time = true) =>
  new Date(d).toLocaleString("fr-FR", { day: "numeric", month: "short", ...(time ? { hour: "2-digit", minute: "2-digit" } : { year: "numeric" }) });

// --- Canaux et associations ----------------------------------------------------------

function Channels({ data, onChange }: { data: AdminOverview; onChange: () => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const block = (title: string, kind: AdminChannel["kind"], text: (c: AdminChannel) => ReactNode) => (
    <section>
      <h3>{title}</h3>
      {data.channels.filter((c) => c.kind === kind).map((c) => (
        <div key={c.key}>
          <button type="button" className="ad-item ad-channel" aria-expanded={open === c.key} onClick={() => setOpen(open === c.key ? null : c.key)}>
            <span className="ad-item-main"><b>{c.label}</b><span className="muted small">{text(c)}</span></span>
            {!c.active && <span className="muted small">plus proposé</span>}
          </button>
          {open === c.key && <ChannelEditor channel={c} onChange={onChange} />}
        </div>
      ))}
    </section>
  );
  return (
    <div className="ad-narrow">
      <div className="ad-buttons">
        <button type="button" className="btn ghost sm" aria-expanded={creating} onClick={() => setCreating(!creating)}>Ajouter un canal</button>
      </div>
      {creating && <NewChannel data={data} onDone={() => { setCreating(false); onChange(); }} />}
      {block("Prom's", "proms", (c) => `PG de la prom's ${c.value}`)}
      {block("Associations", "group", (c) => {
        const names = c.zidents.map((z) => z.name).join(", ");
        return `${names ? `Zidents : ${names}` : "Aucun Zident"}${c.grants.length ? ` · ${c.grants.length} membre${c.grants.length > 1 ? "s" : ""} autorisé${c.grants.length > 1 ? "s" : ""}` : ""}`;
      })}
    </div>
  );
}

function ChannelEditor({ channel, onChange }: { channel: AdminChannel; onChange: () => void }) {
  const [label, setLabel] = useState(channel.label);
  const [error, setError] = useState<string | null>(null);
  const patch = async (json: object) => {
    setError(null);
    try {
      await api(`administration/canaux/${channel.key}`, { method: "PATCH", json });
      onChange();
    } catch (e) {
      setError(errorOf(e));
    }
  };
  const logins = channel.zidents.map((z) => z.username);
  return (
    <div className="card ad-channel-edit">
      <form className="ad-inline" onSubmit={(e) => { e.preventDefault(); patch({ label }); }}>
        <label>Nom affiché<input value={label} maxLength={77} required onChange={(e) => setLabel(e.target.value)} /></label>
        {label.trim() !== channel.label && <button className="btn sm">Renommer</button>}
      </form>
      {channel.kind === "group" && <ColorField value={channel.color} onSave={(color) => patch({ color })} />}
      <label className="check"><input type="checkbox" checked={channel.active} onChange={(e) => patch({ active: e.target.checked })} />Proposé dans « Publier pour »</label>
      {channel.kind === "group" && (
        <>
          <h3>Zidents</h3>
          <div className="ad-chips">
            {channel.zidents.map((z) => (
              <span key={z.username} className="ad-chip">{z.name}
                <button type="button" aria-label={`Retirer ${z.name}`} onClick={() => patch({ zidents: logins.filter((u) => u !== z.username) })}>×</button>
              </span>
            ))}
            {!channel.zidents.length && <span className="muted">Aucun pour l'instant.</span>}
          </div>
          <PersonPicker label="Nommer un Zident" onPick={(p) => patch({ zidents: [...logins, p.username] })} />
          <Association channel={channel.key} />
        </>
      )}
      {error && <p className="error small" role="alert">{error}</p>}
    </div>
  );
}

function NewChannel({ data, onDone }: { data: AdminOverview; onDone: () => void }) {
  const [kind, setKind] = useState<AdminChannel["kind"]>("group");
  const [value, setValue] = useState("");
  const [label, setLabel] = useState("");
  const [error, setError] = useState<string | null>(null);
  const used = new Set(data.channels.map((c) => c.value.toLowerCase()));
  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await api("administration/canaux", { method: "POST", json: { kind, value, label } });
      onDone();
    } catch (err) {
      setError(errorOf(err));
    }
  }
  return (
    <form className="form card" onSubmit={submit}>
      <div className="seg">
        <button type="button" className={kind === "group" ? "on" : ""} onClick={() => { setKind("group"); setValue(""); }}>Association</button>
        <button type="button" className={kind === "proms" ? "on" : ""} onClick={() => { setKind("proms"); setValue(""); }}>Prom's</button>
      </div>
      {kind === "group" ? (
        <>
          <label>Groupe LDAP (créé dans niki)
            <select value={value} required onChange={(e) => setValue(e.target.value)}>
              <option value="" disabled>Choisir…</option>
              {data.groups.filter((g) => !used.has(g.name)).map((g) => <option key={g.name} value={g.name}>{g.name} ({g.count})</option>)}
            </select>
          </label>
          <label>Nom affiché<input value={label} maxLength={77} required onChange={(e) => setLabel(e.target.value)} placeholder="Elec" /></label>
        </>
      ) : (
        <label>Numéro<input value={value} inputMode="numeric" pattern="\d{3}" required placeholder="227" onChange={(e) => setValue(e.target.value)} /></label>
      )}
      {error && <p className="error small">{error}</p>}
      <button className="btn">Ajouter</button>
    </form>
  );
}

/** Qui publie pour une association, dans la fiche du canal. */
function Association({ channel }: { channel: string }) {
  const { data: loaded, error } = useApi<AssociationPage>(`administration/associations/${channel}`);
  const [fresh, setFresh] = useState<AssociationPage | null>(null);
  const [q, setQ] = useState("");
  const [fail, setFail] = useState<string | null>(null);
  const data = fresh ?? loaded;
  // Ordre gardé tant que la page est ouverte : une ligne ne bouge pas quand on change son droit.
  const order = useMemo(() => new Map((loaded?.members ?? []).map((m, i) => [m.username, i])), [loaded]);
  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Chargement…</p>;
  const set = async (username: string, level: AdminLevel) => {
    setFail(null);
    try {
      setFresh(await api<AssociationPage>(`administration/associations/${channel}`, { method: "PATCH", json: { username, level } }));
    } catch (e) {
      setFail(errorOf(e));
    }
  };
  const members = data.members
    .filter((m) => `${m.name} ${m.sub}`.toLowerCase().includes(q.trim().toLowerCase()))
    .sort((a, b) => (order.get(a.username) ?? 999) - (order.get(b.username) ?? 999));
  return (
    <section>
      <h3>Qui publie pour {data.label}</h3>
      {data.members.length > 12 && (
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Chercher un membre" aria-label="Chercher un membre" />
      )}
      {members.map((m) => (
        <div key={m.username} className="ad-row">
          <div className="ad-row-label"><b>{m.name}</b><span className="muted small">{m.sub}</span></div>
          {m.zident ? <span className="ad-zident">Zident</span> : <Levels name={m.name} value={m.level} max={2} onSet={(v) => set(m.username, v)} />}
        </div>
      ))}
      {!members.length && <p className="muted">Aucun membre.</p>}
      {fail && <p className="error" role="alert">{fail}</p>}
      <p className="muted small">La liste vient du groupe {data.group}, géré dans niki. Un membre qui propose attend la validation d'un Zident.</p>
    </section>
  );
}

// --- Tags -----------------------------------------------------------------------------

/** Les sujets proposés à qui publie ; chaque association a déjà son tag. */
function Topics() {
  const [version, setVersion] = useState(0);
  return <TopicList key={version} onChange={() => setVersion(version + 1)} />;
}

function TopicList({ onChange }: { onChange: () => void }) {
  const list = useTagList();
  const [label, setLabel] = useState("");
  const [error, setError] = useState<string | null>(null);
  const send = async (path: string, method: string, json?: object) => {
    setError(null);
    try {
      await api(`administration/tags${path}`, { method, json });
      onChange();
    } catch (e) {
      setError(errorOf(e));
    }
  };
  if (!list) return <p className="muted">Chargement…</p>;
  return (
    <div className="ad-narrow">
      <p className="muted small">Chaque infal'ss et chaque événement porte un à cinq tags, et chacun filtre ce qui l'intéresse. Les boquettes ont déjà le leur.</p>
      {list.topics.map((t) => (
        <div key={t.key} className="ad-row">
          <span><TagChip tag={t} /></span>
          <span className="mine-actions">
            <button type="button" className="link" onClick={() => { const v = window.prompt("Nouveau nom :", t.label); if (v?.trim()) send(`/${t.key}`, "PATCH", { label: v }); }}>Renommer</button>
            <button type="button" className="link danger" onClick={() => window.confirm(`Supprimer le tag « ${t.label} » ? Il disparaît des publications qui le portent.`) && send(`/${t.key}`, "DELETE")}>Supprimer</button>
          </span>
        </div>
      ))}
      <form className="ad-inline" onSubmit={(e) => { e.preventDefault(); send("", "POST", { label }); }}>
        <label>Ajouter un tag<input value={label} maxLength={46} required onChange={(e) => setLabel(e.target.value)} placeholder="Musique" /></label>
        <button className="btn sm">Ajouter</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  );
}

// --- Journal -------------------------------------------------------------------------

function Journal() {
  const { data, error } = useApi<JournalPage>("administration/journal");
  const [more, setMore] = useState<JournalPage[]>([]);
  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Chargement…</p>;
  const pages = [data, ...more];
  const next = pages[pages.length - 1].next;
  const items = pages.flatMap((p) => p.items);
  return (
    <div className="ad-narrow">
      {items.map((x) => (
        <div key={x.id} className="ad-log"><span className="muted small">{fmt(x.at)}</span><p><b>{x.who}</b> {x.text}</p></div>
      ))}
      {!items.length && <p className="muted">Rien pour l'instant : les changements de rôles, les validations et les suspensions s'écriront ici.</p>}
      {next && (
        <button type="button" className="btn ghost sm" onClick={async () => {
          const page = await api<JournalPage>(`administration/journal?before=${next}`);
          setMore([...more, page]);
        }}>Voir la suite</button>
      )}
    </div>
  );
}

// --- Reconnaissance faciale -----------------------------------------------------------

/** PG autorisés à utiliser « Mes photos ». Donner l'accès n'inscrit personne : l'accord vient du PG. */
const FACE_STATE = { "": "pas encore de photos", pending: "photos à valider", accepted: "inscription validée", refused: "photos refusées" };

/** Albums publiés où les PG inscrits sont cherchés, et avancement. Rien n'est coché d'office. */
function FaceAlbums() {
  const { data: loaded, error } = useApi<FaceSearch>("administration/visages");
  const [fresh, setFresh] = useState<FaceSearch | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const data = fresh ?? loaded;
  const running = !!data && data.left > 0;
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => api<FaceSearch>("administration/visages").then(setFresh).catch(() => {}), 30_000);
    return () => clearInterval(t);
  }, [running]);
  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Chargement…</p>;
  const on = data.albums.filter((a) => a.on);
  const off = data.albums.filter((a) => !a.on);
  const set = async (ids: number[], value: boolean) => {
    setBusy(true);
    setFailed(null);
    try {
      setFresh(await api<FaceSearch>("administration/visages", { method: "POST", json: { albums: ids, on: value } }));
    } catch (e) {
      setFailed(errorOf(e));
    } finally {
      setBusy(false);
    }
  };
  const all = () => {
    if (window.confirm(`Chercher dans les ${data.albums.length} albums publiés ? Toutes les personnes visibles y seront analysées au passage, même celles qui ne sont pas inscrites. Coche tout seulement si elles sont d'accord.`)) {
      void set(off.map((a) => a.id), true);
    }
  };
  const state = !data.configured ? "Le service de calcul n'est pas encore branché sur le serveur."
    : !on.length ? "Aucun album coché : la recherche attend."
    : !data.people ? "Personne n'est encore inscrit : la recherche attend."
    : !data.alive ? "La recherche est arrêtée sur le serveur."
    : data.left ? `${data.left.toLocaleString("fr-FR")} photos à lire, fin ${data.eta ? around(data.eta) : "inconnue"}.`
    : "Tout est à jour. Les nouvelles photos sont cherchées toutes seules.";
  return (
    <section>
      <h3>Albums où chercher ({on.length} sur {data.albums.length})</h3>
      <p role="status">{state}</p>
      <p className="muted small">
        Pour trouver les inscrits, tous les visages d'un album sont analysés un instant, puis oubliés. Ne coche que les
        albums où les personnes visibles sont d'accord. Décocher efface ce qui y a été trouvé. Un nouvel album n'est pas coché tout seul.
      </p>
      {data.albums.map((a) => (
        <label key={a.id} className="check ad-row">
          <input type="checkbox" checked={a.on} disabled={busy} onChange={(e) => set([a.id], e.target.checked)} />
          <span className="ad-row-label">
            <b>{a.title}</b>
            <span className="muted small">{[a.date && fmt(a.date, false), `${a.count} photos`, a.left ? `${a.left} à lire` : ""].filter(Boolean).join(" · ")}</span>
          </span>
        </label>
      ))}
      {off.length > 1 && <p><button type="button" className="btn ghost" disabled={busy} onClick={all}>Tout cocher</button></p>}
      {failed && <p className="error" role="alert">{failed}</p>}
    </section>
  );
}

function Faces() {
  const { data: loaded, error } = useApi<FaceAccess[]>("administration/reconnaissance");
  const [fresh, setFresh] = useState<FaceAccess[] | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const rows = fresh ?? loaded;
  if (error) return <p className="error">{error}</p>;
  if (!rows) return <p className="muted">Chargement…</p>;
  const add = async (username: string) => {
    setFailed(null);
    try {
      setFresh(await api<FaceAccess[]>("administration/reconnaissance", { method: "POST", json: { username } }));
    } catch (e) {
      setFailed(errorOf(e));
    }
  };
  const remove = async (p: FaceAccess) => {
    if (!window.confirm(`Retirer à ${p.name} l'accès à la reconnaissance faciale ?`)) return;
    setFailed(null);
    try {
      await api(`administration/reconnaissance/${encodeURIComponent(p.username)}`, { method: "DELETE" });
      setFresh(rows.filter((x) => x.username !== p.username));
    } catch (e) {
      setFailed(errorOf(e));
    }
  };
  const review = async (p: FaceAccess, decision: "accept" | "refuse") => {
    if (decision === "refuse" && !window.confirm(`Refuser et effacer les photos de ${p.name} ?`)) return;
    setFailed(null);
    try {
      await api(`administration/reconnaissance/${encodeURIComponent(p.username)}/validation`, { method: "POST", json: { decision } });
      setFresh(await api<FaceAccess[]>("administration/reconnaissance"));
    } catch (e) {
      setFailed(errorOf(e));
    }
  };
  const waiting = rows.filter((p) => p.photos.length > 0);
  return (
    <div className="ad-narrow">
      <p className="muted small">
        Seuls les PG de cette liste voient l'onglet « Mes photos » dans Phot'ss, admins compris. Donner l'accès
        n'inscrit personne : chacun donne ensuite son accord et 2 à 4 photos de son visage, qu'un autre admin vérifie.
        La recherche démarre alors toute seule. Retirer l'accès efface tout.
      </p>
      {waiting.length > 0 && (
        <section>
          <h3>À vérifier ({waiting.length})</h3>
          <p className="muted small">C'est bien cette personne, seule sur chaque photo ? Une fois validées, ces photos servent à calculer l'empreinte, puis sont effacées.</p>
          {waiting.map((p) => (
            <div key={p.username} className="pi-review">
              <b>{p.name}</b> <span className="muted small">{p.sub}</span>
              <ul className="pi-grid">
                {p.photos.map((u, i) => <li key={u}><img src={u} alt={`Photo ${i + 1} envoyée par ${p.name}`} /></li>)}
              </ul>
              <div className="ph-row">
                <button type="button" className="btn go" onClick={() => review(p, "accept")}>C'est bien cette personne</button>
                <button type="button" className="btn ghost" onClick={() => review(p, "refuse")}>Refuser et effacer</button>
              </div>
            </div>
          ))}
        </section>
      )}
      <PersonPicker label="Donner l'accès à un PG" onPick={(p) => add(p.username)} />
      {failed && <p className="error" role="alert">{failed}</p>}
      <section>
        <h3>Ont accès ({rows.length})</h3>
        {!rows.length && <p className="muted">Personne pour l'instant.</p>}
        {rows.map((p) => (
          <div key={p.username} className="ad-row">
            <span className="ad-row-label">
              <b>{p.name}</b>
              <span className="muted small">{[p.sub, FACE_STATE[p.status] + (p.own && p.status === "pending" ? " par un autre admin" : ""), `ajouté le ${fmt(p.at, false)}${p.by ? ` par ${p.by}` : ""}`].filter(Boolean).join(" · ")}</span>
            </span>
            <button type="button" className="link danger" aria-label={`Retirer l'accès de ${p.name}`} onClick={() => remove(p)}>Retirer</button>
          </div>
        ))}
      </section>
      <FaceAlbums />
    </div>
  );
}

// --- Bool'ss ------------------------------------------------------------------------

/** Couleur des certifications d'une boquette ; enregistrée en quittant le sélecteur. */
function ColorField({ value, onSave }: { value: string; onSave: (color: string) => void }) {
  const [color, setColor] = useState(value);
  useEffect(() => setColor(value), [value]);
  return (
    <label className="check ad-color">
      <input type="color" value={color} onChange={(e) => setColor(e.target.value)} onBlur={() => color !== value && onSave(color)} />
      <CertBadge color={color} size={20} /> Couleur des bool'ss
    </label>
  );
}

/** Demandes de bool'ss à valider, puis ceux déjà acceptés (à retirer si besoin). */
function Boolss({ onChange }: { onChange: () => void }) {
  const { data, error, reload } = useApi<{ pending: BoolRow[]; accepted: BoolRow[]; can_color: boolean }>("administration/boolss");
  const [failed, setFailed] = useState<string | null>(null);
  const send = async (b: BoolRow, json: object) => {
    setFailed(null);
    try {
      await api(`administration/boolss/${b.id}`, { method: "POST", json });
      reload();
      onChange();
    } catch (e) {
      setFailed(errorOf(e));
    }
  };
  const refuse = (b: BoolRow, what: string) => {
    const note = window.prompt(`${what} « ${b.name} · ${b.boquette} » de ${b.who} ? Motif (facultatif) :`, "");
    if (note !== null) send(b, { decision: "refuse", note });
  };
  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Chargement…</p>;
  const who = (b: BoolRow) => (
    <span className="ad-row-label"><b>{b.who}</b>{b.sub && <span className="muted small">{b.sub}</span>}</span>
  );
  return (
    <div className="ad-narrow">
      <p className="muted small">Un bool'ss validé s'affiche sur le compte du PG et, s'il le choisit, à côté de son nom sur ses infal'ss. Il ne donne aucun droit.</p>
      {failed && <p className="error" role="alert">{failed}</p>}
      <section>
        <h3>À valider</h3>
        {!data.pending.length && <p className="muted">Aucune demande en attente.</p>}
        {data.pending.map((b) => (
          <div key={b.id} className="ad-row">
            {who(b)}
            <span><CertBadge color={b.color} /> <RolePill b={b} /></span>
            {data.can_color && <ColorField value={b.color} onSave={(color) => send(b, { color })} />}
            <span className="row">
              <button type="button" className="btn sm" onClick={() => send(b, { decision: "accept" })}>Accepter</button>
              <button type="button" className="btn sm ghost" onClick={() => refuse(b, "Refuser")}>Refuser</button>
            </span>
          </div>
        ))}
      </section>
      <section>
        <h3>Validés</h3>
        {!data.accepted.length && <p className="muted">Aucun pour l'instant.</p>}
        {data.accepted.map((b) => (
          <div key={b.id} className="ad-row">
            {who(b)}
            <span><CertBadge color={b.color} /> <RolePill b={b} /></span>
            <button type="button" className="link danger" onClick={() => refuse(b, "Retirer")}>Retirer</button>
          </div>
        ))}
      </section>
    </div>
  );
}
