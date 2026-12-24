import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { api, type Audience, type EventItem, type News, type NewsPhoto, type Reviewable } from "../api";
import { useMe } from "../auth";
import { fmtDay, fmtTime, toLocalInput } from "../format";
import { useApi } from "../hooks";
import DateTimeInput from "../components/DateTimeInput";
import { eventEnd } from "../agenda";
import { CertBadge } from "../components/Cert";

type Kind = "news" | "event";

export default function Publish() {
  const me = useMe();
  const kinds: Kind[] = [...(me.can_post_info ? ["news" as Kind] : []), ...(me.can_publish ? ["event" as Kind] : [])];
  const [kind, setKind] = useState<Kind>(kinds[0] ?? "news");
  const [editing, setEditing] = useState<News | EventItem | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // Mes publications suit le bouton Info / Événement ; les événements se rangent en à venir / passés.
  const [when, setWhen] = useState<"next" | "past">("next");
  const mineNews = useApi<News[]>(me.can_post_info ? "news?mine=1" : null);
  const mineEvents = useApi<EventItem[]>(me.can_publish ? "events?mine=1" : null);

  // ?info=<id> : « Modifier » depuis le fil des infal'ss.
  const [params, setParams] = useSearchParams();
  const wanted = Number(params.get("info")) || null;
  useEffect(() => {
    const found = wanted && mineNews.data?.find((n) => n.id === wanted);
    if (!found) return;
    setKind("news");
    setEditing(found);
    setParams({}, { replace: true });
  }, [wanted, mineNews.data, setParams]);

  const myEvents = useMemo(() => {
    const now = Date.now();
    const all = mineEvents.data ?? [];
    const isPast = (e: EventItem) => eventEnd(e).getTime() < now;
    return {
      next: all.filter((e) => !isPast(e)).sort((a, b) => a.start.localeCompare(b.start)),
      past: all.filter(isPast).sort((a, b) => b.start.localeCompare(a.start)),
    };
  }, [mineEvents.data]);

  const done = (saved?: Reviewable) => {
    setEditing(null);
    mineNews.reload();
    mineEvents.reload();
    setNotice(saved?.status === "pending"
      ? `Proposition envoyée${saved.pending_for?.length ? ` pour ${saved.pending_for.join(", ")}` : ""} : elle sera visible une fois validée.`
      : null);
  };

  const remove = async (k: Kind, id: number) => {
    if (!window.confirm("Supprimer cette publication ?")) return;
    await api(`${k === "news" ? "news" : "events"}/${id}`, { method: "DELETE" });
    if (editing?.id === id) setEditing(null);
    done();
  };

  const startEdit = (k: Kind, item: News | EventItem) => {
    setKind(k);
    setEditing(item);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  return (
    <div className="page narrow">
      <h1>Publier</h1>
      {me.can_review && <ReviewQueue onChange={done} />}
      {kinds.length > 1 && <div className="seg" role="tablist">
        {kinds.map((k) => (
          <button key={k} role="tab" aria-selected={kind === k} className={kind === k ? "on" : ""}
            onClick={() => { setKind(k); setEditing(null); }}>
            {k === "news" ? "Infal'ss" : "Événement"}
          </button>
        ))}
      </div>}

      {kind === "news" ? (
        <NewsForm key={editing?.id ?? "new-news"} initial={editing as News | null} onDone={done} canPin={me.can_pin_info}
          everyone={me.everyone_mode ?? null} audiences={me.info_audiences ?? []} />
      ) : (
        <EventForm key={editing?.id ?? "new-event"} initial={editing as EventItem | null} onDone={done}
          everyone={me.event_everyone_mode ?? null} audiences={me.event_audiences ?? []} />
      )}
      {notice && <p className="pub-notice" role="status">{notice}</p>}

      <h2>Mes publications</h2>
      <div className="card">
        {kind === "news" && (mineNews.data ?? []).map((n) => (
          <div key={`n${n.id}`} className="mine">
            <div><span className="chip">{n.pinned ? "info épinglée" : "info"}</span> {n.title}
              <ForLine p={n} /><StatusLine p={n} /></div>
            <div className="mine-actions">
              <button className="link" onClick={() => startEdit("news", n)}>modifier</button>
              <button className="link danger" onClick={() => remove("news", n.id)}>supprimer</button>
            </div>
          </div>
        ))}
        {kind === "news" && mineNews.data && !mineNews.data.length && <p className="muted">Aucune info publiée pour l'instant.</p>}
        {kind === "event" && <>
          <div className="seg mine-when" role="tablist">
            <button role="tab" aria-selected={when === "next"} className={when === "next" ? "on" : ""} onClick={() => setWhen("next")}>
              À venir{mineEvents.data ? ` (${myEvents.next.length})` : ""}
            </button>
            <button role="tab" aria-selected={when === "past"} className={when === "past" ? "on" : ""} onClick={() => setWhen("past")}>
              Passés{mineEvents.data ? ` (${myEvents.past.length})` : ""}
            </button>
          </div>
          {myEvents[when].map((e) => (
            <div key={`e${e.id}`} className="mine">
              <div><span className="chip">événement</span> {e.title} <span className="muted small">{fmtDay(e.start)} {fmtTime(e.start)}</span>
                <ForLine p={e} /><StatusLine p={e} /></div>
              <div className="mine-actions">
                <button className="link" onClick={() => startEdit("event", e)}>modifier</button>
                <button className="link danger" onClick={() => remove("event", e.id as number)}>supprimer</button>
              </div>
            </div>
          ))}
          {mineEvents.data && !myEvents[when].length && (
            <p className="muted">{when === "next" ? "Aucun événement à venir." : "Aucun événement passé."}</p>
          )}
        </>}
      </div>
    </div>
  );
}

const MAX_PHOTOS = 10;
const MAX_MB = 8;

/** Photos d'une info : jusqu'à 10, 8 Mo chacune. Le serveur les compresse et ne garde
 *  que la version compressée (l'original n'est jamais conservé). */
function PhotoPicker({ kept, files, setFiles, onRemoveKept }: {
  kept: NewsPhoto[]; files: File[]; setFiles: (f: File[]) => void; onRemoveKept: (id: number) => void;
}) {
  const [warn, setWarn] = useState<string | null>(null);
  const previews = useMemo(() => files.map((f) => URL.createObjectURL(f)), [files]);
  useEffect(() => () => previews.forEach((u) => URL.revokeObjectURL(u)), [previews]);
  const room = MAX_PHOTOS - kept.length - files.length;

  function add(list: FileList | null) {
    const picked = Array.from(list ?? []);
    const heavy = picked.filter((f) => f.size > MAX_MB * 1024 * 1024);
    const ok = picked.filter((f) => f.size <= MAX_MB * 1024 * 1024);
    const msgs = [];
    if (heavy.length) msgs.push(`${heavy.map((f) => f.name).join(", ")} : plus de ${MAX_MB} Mo, ignorée${heavy.length > 1 ? "s" : ""}.`);
    if (ok.length > room) msgs.push(`${MAX_PHOTOS} photos maximum : seules les ${Math.max(0, room)} premières sont ajoutées.`);
    setWarn(msgs.join(" ") || null);
    setFiles([...files, ...ok.slice(0, Math.max(0, room))]);
  }

  return (
    <fieldset className="photo-box">
      <legend>Photos (optionnel, {MAX_PHOTOS} max, {MAX_MB} Mo chacune)</legend>
      {(kept.length > 0 || files.length > 0) && (
        <div className="photo-grid">
          {kept.map((p) => (
            <figure key={`k${p.id}`}>
              <img src={p.url} alt="" />
              <button type="button" aria-label="Retirer cette photo" onClick={() => onRemoveKept(p.id)}>×</button>
            </figure>
          ))}
          {files.map((f, i) => (
            <figure key={`n${i}-${f.name}`}>
              <img src={previews[i]} alt="" />
              <button type="button" aria-label="Retirer cette photo" onClick={() => setFiles(files.filter((_, j) => j !== i))}>×</button>
            </figure>
          ))}
        </div>
      )}
      {room > 0 && (
        <input type="file" accept="image/*" multiple onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
      )}
      {warn && <p className="error small">{warn}</p>}
      <p className="muted small">Elles sont compressées par le serveur (sans les données de localisation) ; seule la version compressée est gardée.</p>
    </fieldset>
  );
}

type Everyone = "publish" | "propose" | null;

function NewsForm({ initial, onDone, canPin, everyone, audiences }: {
  initial: News | null; onDone: (saved?: Reviewable) => void; canPin: boolean; everyone: Everyone; audiences: Audience[];
}) {
  const me = useMe();
  const [title, setTitle] = useState(initial?.title ?? "");
  const aud = useTargets(initial, audiences, everyone);
  const [body, setBody] = useState(initial?.body ?? "");
  const [boolss, setBoolss] = useState<number | null>(initial?.boolss?.id ?? null);
  const [pinned, setPinned] = useState(initial?.pinned ?? false);
  const [until, setUntil] = useState("");
  const [renew, setRenew] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [removed, setRemoved] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const maxUntil = toLocalInput(new Date(Date.now() + 7 * 86400_000).toISOString());

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const fd = new FormData();
    fd.append("title", title);
    fd.append("body", body);
    if (boolss !== (initial?.boolss?.id ?? null)) fd.append("boolss", boolss === null ? "" : String(boolss));
    if (aud.offered.length || aud.targets.length || everyone) {
      if (aud.targets.length) aud.targets.forEach((k) => fd.append("audiences", k));
      else fd.append("audiences", "");
    }
    // On n'envoie l'épinglage que s'il change : modifier le texte ne relance pas les 7 jours.
    const pinChanged = pinned !== (initial?.pinned ?? false) || renew || (pinned && until !== "");
    if (canPin && pinChanged) {
      fd.append("pinned", pinned ? "true" : "false");
      if (pinned && until) fd.append("pinned_until", new Date(until).toISOString());
    }
    files.forEach((f) => fd.append("images", f));
    removed.forEach((id) => fd.append("remove_images", String(id)));
    try {
      const saved = await api<News>(initial ? `news/${initial.id}` : "news", { method: initial ? "PATCH" : "POST", body: fd });
      onDone(saved);
      if (!initial) { setTitle(""); setBody(""); setPinned(false); setUntil(""); setFiles([]); setBoolss(null); aud.setTargets([]); }
      setRemoved([]);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form card" onSubmit={submit}>
      <label>Objet<input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={177}
        placeholder="Coupure d'eau, Soirée Kfet…" /></label>
      <label>Message<textarea rows={6} value={body} onChange={(e) => setBody(e.target.value)} /></label>
      <CertPick value={boolss} onChange={setBoolss} mine={!initial || initial.author?.username === me.username} />
      <AudienceBox aud={aud} what="info" />
      <PhotoPicker kept={(initial?.images ?? []).filter((p) => !removed.includes(p.id))}
        files={files} setFiles={setFiles} onRemoveKept={(id) => setRemoved((r) => [...r, id])} />
      {canPin && (
        <fieldset className="pin-box">
          <label className="check"><input type="checkbox" checked={pinned} onChange={(e) => setPinned(e.target.checked)} /> Épingler à l'accueil</label>
          {pinned && (
            <>
              {initial?.pinned && initial.pinned_until && !renew && !until && (
                <p className="muted small">
                  Épinglée jusqu'au {fmtDay(initial.pinned_until)} {fmtTime(initial.pinned_until)}.{" "}
                  <button type="button" className="link" onClick={() => setRenew(true)}>Renouveler pour 7 jours</button>
                </p>
              )}
              {renew && <p className="muted small">Sera épinglée 7 jours à partir de maintenant.</p>}
              <label>Fin de l'épinglage (optionnel, 7 jours max)
                <DateTimeInput value={until} max={maxUntil} onChange={setUntil} />
              </label>
            </>
          )}
          <p className="muted small">
            Chaque info envoie une notification. Une info épinglée apparaît sur l'accueil et sa notification est marquée importante.
          </p>
        </fieldset>
      )}
      {!canPin && <p className="muted small">Ton info enverra une notification aux PG abonnés.</p>}
      {error && <p className="error">{error}</p>}
      <div className="row">
        <button className="btn" disabled={busy}>{aud.proposing ? "Proposer" : initial ? "Enregistrer" : "Publier"}</button>
        {initial && <button type="button" className="btn ghost" onClick={() => onDone()}>Annuler</button>}
      </div>
    </form>
  );
}

/** Certification affichée à côté de mon nom : un de mes bool'ss validés, ou aucune. */
function CertPick({ value, onChange, mine }: { value: number | null; onChange: (id: number | null) => void; mine: boolean }) {
  const own = useMe().boolss.filter((b) => b.state === "accepted");
  if (!mine || !own.length) return null;
  return (
    <fieldset className="pin-box">
      <legend>Certification à afficher</legend>
      <div className="cert-pick">
        {own.map((b) => (
          <button key={b.id} type="button" aria-pressed={value === b.id} onClick={() => onChange(b.id)}>
            <CertBadge color={b.color} /> {b.name} · {b.boquette}
          </button>
        ))}
        <button type="button" aria-pressed={value === null} onClick={() => onChange(null)}>Aucune</button>
      </div>
    </fieldset>
  );
}

export function EventForm({ initial, onDone, everyone, audiences, defaultStart, onCancel }: {
  initial: EventItem | null; onDone: (saved?: Reviewable) => void; everyone: Everyone; audiences: Audience[];
  /** Début proposé (format `YYYY-MM-DDTHH:MM`), par ex. le créneau touché dans l'agenda. */
  defaultStart?: string; onCancel?: () => void;
}) {
  const [title, setTitle] = useState(initial?.title ?? "");
  const aud = useTargets(initial, audiences, everyone);
  const [start, setStart] = useState(toLocalInput(initial?.start ?? null) || defaultStart || "");
  useEffect(() => { if (defaultStart) setStart(defaultStart); }, [defaultStart]);
  const [end, setEnd] = useState(toLocalInput(initial?.end ?? null));
  const [location, setLocation] = useState(initial?.location ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const json = {
      title, location, description,
      start: new Date(start).toISOString(),
      end: end ? new Date(end).toISOString() : null,
      // Rien de coché = tout le monde (ou toi seul si ton rôle ne publie pas pour tous).
      ...(aud.offered.length || aud.targets.length || everyone ? { audiences: aud.targets } : {}),
    };
    try {
      const saved = await api<EventItem>(initial ? `events/${initial.id}` : "events", { method: initial ? "PATCH" : "POST", json });
      onDone(saved);
      if (!initial) { setTitle(""); setStart(""); setEnd(""); setLocation(""); setDescription(""); aud.setTargets([]); }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form card" onSubmit={submit}>
      <label>Titre<input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200} /></label>
      <div className="row">
        <label>Début<DateTimeInput value={start} onChange={setStart} required /></label>
        <label>Fin (optionnel)<DateTimeInput value={end} onChange={setEnd} /></label>
      </div>
      <label>Lieu<input value={location} onChange={(e) => setLocation(e.target.value)} placeholder="Kfet, Biffute, Foyer…" /></label>
      <label>Description<textarea rows={4} value={description} onChange={(e) => setDescription(e.target.value)} /></label>
      <AudienceBox aud={aud} what="événement" />
      {error && <p className="error">{error}</p>}
      <div className="row">
        <button className="btn" disabled={busy}>{aud.proposing ? "Proposer" : initial ? "Enregistrer" : "Publier"}</button>
        {(initial || onCancel) && <button type="button" className="btn ghost" onClick={onCancel ?? (() => onDone())}>Annuler</button>}
      </div>
    </form>
  );
}

type Targets = ReturnType<typeof useTargets>;

const ALL = "tous";
const ME = "moi"; // « moi seul » : visible par son auteur uniquement

/** Canaux cochés (« tous » = tout le monde) ; proposés : ceux du rôle, plus ceux déjà sur la
 *  publication modifiée. `proposing` : au moins un canal coché demande une validation. */
function useTargets(initial: { audiences?: Audience[]; only_author?: boolean } | null, audiences: Audience[], everyone: Everyone) {
  const wasPublic = !!initial && !initial.audiences?.length && !initial.only_author;
  const [targets, setTargets] = useState<string[]>(
    initial?.audiences?.length ? initial.audiences.map((a) => a.key) : wasPublic ? [ALL] : initial?.only_author && everyone ? [ME] : [],
  );
  const offered = [...audiences, ...(initial?.audiences ?? []).filter((a) => !audiences.some((b) => b.key === a.key))];
  const kept = new Set(initial?.audiences?.map((a) => a.key) ?? []);
  const allChecked = targets.includes(ALL) || (everyone === "publish" && targets.length === 0);
  const meChecked = targets.includes(ME);
  const toggle = (key: string) =>
    setTargets((t) => (t.includes(key) ? t.filter((k) => k !== key) : [...t.filter((k) => k !== ALL && k !== ME), key]));
  const toggleAll = () => setTargets(allChecked ? [] : [ALL]);
  const toggleMe = () => setTargets(meChecked ? [] : [ME]);
  const modeOf = (key: string) => (key === ALL ? everyone : offered.find((a) => a.key === key)?.mode);
  const proposing = targets.some((k) => !(k === ALL ? wasPublic : kept.has(k)) && modeOf(k) === "propose");
  return { targets, setTargets, offered, toggle, toggleAll, allChecked, everyone, proposing, modeOf, meChecked, toggleMe };
}

/** Case « Publier pour ». Rien de coché : tout le monde si le rôle le permet, sinon l'auteur seul
 * (un Zt qui ne coche pas sa boquette publie pour lui-même). Un canal marqué « proposition »
 * attend la validation (Com int) avant d'être visible. */
function AudienceBox({ aud, what }: { aud: Targets; what: "info" | "événement" }) {
  if (!aud.offered.length && !aud.everyone) return null;
  const none = aud.targets.length === 0;
  // Qui peut publier pour d'autres a besoin d'une case explicite pour garder pour soi (sinon « rien » = tout le monde).
  const canKeep = !!aud.everyone || aud.offered.length > 0;
  const tag = (mode?: string | null) => mode === "propose" && <span className="aud-tag">proposition</span>;
  return (
    <fieldset className="pin-box aud-box">
      <legend>Publier pour</legend>
      {aud.everyone && (
        <label className="check">
          <input type="checkbox" checked={aud.allChecked}
            onChange={() => (aud.everyone === "publish" && none ? undefined : aud.toggleAll())} /> Tout le monde {tag(aud.everyone)}
        </label>
      )}
      {canKeep && (
        <label className="check">
          <input type="checkbox" checked={aud.meChecked} onChange={aud.toggleMe} /> Moi seul
        </label>
      )}
      {aud.offered.map((a) => (
        <label key={a.key} className="check">
          <input type="checkbox" checked={aud.targets.includes(a.key)} onChange={() => aud.toggle(a.key)} /> {a.label} {tag(a.mode)}
        </label>
      ))}
      <p className="muted small">
        {aud.meChecked
          ? `${what === "info" ? "Cette info" : "Cet événement"} ne sera visible que par toi.`
          : aud.allChecked
          ? "Visible par tous les PG."
          : none
            ? `Rien de coché : ${what === "info" ? "cette info" : "cet événement"} ne sera visible que par toi.`
            : `Seuls les PG des cases cochées ${what === "info" ? "voient cette info et reçoivent sa notification" : "voient cet événement dans l'agenda"}. Les deux prom's = bi-prom's.`}
      </p>
      {aud.proposing && (
        <p className="aud-propose small">
          Une case « proposition » est cochée : {what === "info" ? "ton info sera publiée une fois validée" : "ton événement sera publié une fois validé"} par
          Com int (prom's, tout le monde) ou par le Zident de l'association, pour toutes les cases cochées.
        </p>
      )}
    </fieldset>
  );
}

/** « · pour Elec » ou « · toi seul » dans la liste de mes publications. */
function ForLine({ p }: { p: { audiences?: Audience[]; only_author?: boolean } }) {
  if (p.only_author) return <span className="muted small"> · toi seul</span>;
  if (!p.audiences?.length) return null;
  return <span className="muted small"> · pour {p.audiences.map((a) => a.label).join(", ")}</span>;
}

/** État d'une proposition dans la liste de mes publications. */
function StatusLine({ p }: { p: Reviewable }) {
  if (p.status === "pending")
    return <span className="pub-status pending"> en attente de validation{p.pending_for?.length ? ` (${p.pending_for.join(", ")})` : ""}</span>;
  if (p.status === "refused")
    return <span className="pub-status refused"> refusée{p.review_note ? ` : « ${p.review_note} »` : ""}. Modifie-la pour la proposer de nouveau.</span>;
  return null;
}

/** Propositions à valider (droit « valider » sur leurs canaux : Com int, admins, Zident pour son association). */
export function ReviewQueue({ onChange }: { onChange: () => void }) {
  const news = useApi<News[]>("news?review=1");
  const events = useApi<EventItem[]>("events?review=1");
  const items = [
    ...(news.data ?? []).map((n) => ({ kind: "news" as const, item: n as News | EventItem })),
    ...(events.data ?? []).map((e) => ({ kind: "events" as const, item: e as News | EventItem })),
  ];
  if (!news.data && !events.data) return null;
  const decided = () => { news.reload(); events.reload(); onChange(); };
  return (
    <section id="a-valider" className="card review-queue">
      <h2 className="h-small">À valider {items.length > 0 && <span className="count">{items.length}</span>}</h2>
      {items.length === 0 && <p className="muted small">Aucune proposition en attente.</p>}
      {items.map(({ kind, item }) => <ReviewItem key={`${kind}${item.id}`} kind={kind} item={item} onDone={decided} />)}
    </section>
  );
}

function ReviewItem({ kind, item, onDone }: { kind: "news" | "events"; item: News | EventItem; onDone: () => void }) {
  const [refusing, setRefusing] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const text = "body" in item ? item.body : item.description;

  async function decide(decision: "accept" | "refuse") {
    setBusy(true);
    setError(null);
    try {
      await api(`${kind}/${item.id}/review`, { method: "POST", json: { decision, note } });
      onDone();
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <article className="review-item">
      <p className="review-who">
        <b>{item.requested_by || item.author?.line || "Quelqu'un"}</b> propose {kind === "news" ? "une info" : "un événement"}
        {item.pending_for?.length ? ` pour ${item.pending_for.join(", ")}` : ""}
      </p>
      {item.requested_by && item.author?.line && <p className="small muted">{item.author.line}</p>}
      <h3 className="info-obj">[{item.title}]</h3>
      {"start" in item && <p className="small">{fmtDay(item.start)} {fmtTime(item.start)}{item.location ? ` · ${item.location}` : ""}</p>}
      {text && <p className="review-text">{text}</p>}
      {"images" in item && item.images?.length > 0 && <p className="muted small">{item.images.length} photo{item.images.length > 1 ? "s" : ""}</p>}
      {refusing && (
        <label>Motif (envoyé à l'auteur, optionnel)
          <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={377} placeholder="Trop long, mauvaise prom's…" />
        </label>
      )}
      {error && <p className="error small">{error}</p>}
      <div className="row">
        {!refusing && <button className="btn sm" disabled={busy} onClick={() => decide("accept")}>Accepter</button>}
        {refusing
          ? <>
              <button className="btn sm danger" disabled={busy} onClick={() => decide("refuse")}>Refuser</button>
              <button className="btn sm ghost" disabled={busy} onClick={() => setRefusing(false)}>Annuler</button>
            </>
          : <button className="btn sm ghost" disabled={busy} onClick={() => setRefusing(true)}>Refuser…</button>}
      </div>
    </article>
  );
}
