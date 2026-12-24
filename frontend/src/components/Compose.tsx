import { useEffect, useId, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { api, type Audience, type EventItem, type News, type NewsDocument, type NewsPhoto, type Reviewable, type Tag } from "../api";
import { useMe } from "../auth";
import { fmtDay, fmtSize, fmtTime, toLocalInput } from "../format";
import { useApi } from "../hooks";
import { matches, norm } from "../text";
import Avatar from "./Avatar";
import Bubble from "./Bubble";
import { CertBadge } from "./Cert";
import DateTimeInput from "./DateTimeInput";
import Icon from "./Icon";
import ReviewQueue from "./ReviewQueue";
import SearchBox from "./SearchBox";
import { ASSO, TagPicker, useTagList } from "./Tags";

export type PostKind = "news" | "event";
type Everyone = "publish" | "propose" | null;
type Done = (saved: Reviewable) => void;

/** Bulle de publication : une infal'ss ou un événement, neuf ou (`id`) à modifier. */
export default function ComposeBubble({ kind: first, id, onClose, onSaved, onReviewed }: {
  kind: PostKind; id?: number; onClose: () => void; onSaved: Done; onReviewed: () => void;
}) {
  const me = useMe();
  const kinds: [PostKind, string][] = [
    ...(me.can_post_info ? [["news", "Infal'ss"] as [PostKind, string]] : []),
    ...(me.can_publish ? [["event", "Événement"] as [PostKind, string]] : []),
  ];
  const [kind, setKind] = useState<PostKind>(id || kinds.some(([k]) => k === first) ? first : kinds[0]?.[0] ?? "event");
  const existing = useApi<News | EventItem>(id ? `${first === "news" ? "news" : "events"}/${id}` : null);
  const typed = useRef(false);
  const { hash } = useLocation();

  return (
    <Bubble label={id ? "Modifier" : "Publier"} onClose={onClose} keep={() => typed.current}>
      {me.can_review && !id && <ReviewQueue onChange={onReviewed} folded={{ open: hash === "#a-valider" }} />}
      {id ? <h2 className="bulle-titre">Modifier</h2> : kinds.length > 1 && (
        <div className="onglets" role="tablist">
          {kinds.map(([k, label]) => <button key={k} type="button" role="tab" aria-selected={kind === k} onClick={() => setKind(k)}>{label}</button>)}
        </div>
      )}
      {existing.error && <p className="error">{existing.error}</p>}
      {id && !existing.data && !existing.error && <p className="muted">Chargement…</p>}
      {(!id || existing.data) && (
        <div onInput={() => { typed.current = true; }}>
          {kind === "news"
            ? <NewsForm initial={existing.data as News | null} onDone={onSaved} onCancel={onClose} />
            : <EventForm initial={existing.data as EventItem | null} onDone={onSaved} onCancel={onClose} />}
        </div>
      )}
    </Bubble>
  );
}

const MAX_PHOTOS = 10;
const MAX_PHOTO_MB = 8;
const MAX_DOCS = 5;
const MAX_DOC_MB = 10;

/** Photos et PDF d'une info : deux boutons, puis ce qui est joint. Le serveur compresse les photos
 *  et ne garde que la version compressée ; un PDF est gardé tel quel. */
function Attachments({ photos, docs, files, pdfs, setFiles, setPdfs, dropPhoto, dropDoc }: {
  photos: NewsPhoto[]; docs: NewsDocument[]; files: File[]; pdfs: File[];
  setFiles: (f: File[]) => void; setPdfs: (f: File[]) => void; dropPhoto: (id: number) => void; dropDoc: (id: number) => void;
}) {
  const [warn, setWarn] = useState<string | null>(null);
  const previews = useMemo(() => files.map((f) => URL.createObjectURL(f)), [files]);
  useEffect(() => () => previews.forEach((u) => URL.revokeObjectURL(u)), [previews]);

  function add(list: FileList | null, before: File[], set: (f: File[]) => void, kept: number, max: number, mb: number, what: string) {
    const picked = Array.from(list ?? []);
    const ok = picked.filter((f) => f.size <= mb * 1024 * 1024);
    const room = Math.max(0, max - kept - before.length);
    const heavy = picked.filter((f) => !ok.includes(f)).map((f) => f.name);
    setWarn([
      heavy.length && `${heavy.join(", ")} : plus de ${mb} Mo, pas ajouté.`,
      ok.length > room && `${max} ${what} au plus : ${room ? `seulement ${room} de plus.` : "aucun de plus."}`,
    ].filter(Boolean).join(" ") || null);
    set([...before, ...ok.slice(0, room)]);
  }

  return (
    <div className="joindre">
      <div className="joindre-btns">
        <label className="btn ghost sm">
          <Icon name="photo" size={18} /> Phot'ss
          <input type="file" accept="image/*" multiple onChange={(e) => { add(e.target.files, files, setFiles, photos.length, MAX_PHOTOS, MAX_PHOTO_MB, "phot'ss"); e.target.value = ""; }} />
        </label>
        <label className="btn ghost sm">
          <Icon name="doc" size={18} /> PDF
          <input type="file" accept="application/pdf,.pdf" multiple onChange={(e) => { add(e.target.files, pdfs, setPdfs, docs.length, MAX_DOCS, MAX_DOC_MB, "PDF"); e.target.value = ""; }} />
        </label>
      </div>
      {photos.length + files.length > 0 && (
        <div className="photo-grid">
          {photos.map((p) => (
            <figure key={p.id}><img src={p.url} alt="" /><button type="button" aria-label="Retirer cette photo" onClick={() => dropPhoto(p.id)}>×</button></figure>
          ))}
          {files.map((f, i) => (
            <figure key={`${i}-${f.name}`}><img src={previews[i]} alt="" /><button type="button" aria-label="Retirer cette photo" onClick={() => setFiles(files.filter((_, j) => j !== i))}>×</button></figure>
          ))}
        </div>
      )}
      {[...docs.map((d) => ({ key: `d${d.id}`, name: d.name, size: d.size, drop: () => dropDoc(d.id) })),
        ...pdfs.map((f, i) => ({ key: `n${i}`, name: f.name, size: f.size, drop: () => setPdfs(pdfs.filter((_, j) => j !== i)) }))].map((d) => (
        <p key={d.key} className="piece"><Icon name="doc" size={20} /><span className="piece-name">{d.name}</span>
          <span className="muted small">{fmtSize(d.size)}</span><button type="button" className="link" aria-label={`Retirer ${d.name}`} onClick={d.drop}>Retirer</button></p>
      ))}
      {warn && <p className="error small" role="alert">{warn}</p>}
    </div>
  );
}

/** Pied des deux formulaires : « Annuler » à gauche, « Publier » à droite. */
function Foot({ busy, label, onCancel, error }: { busy: boolean; label: string; onCancel: () => void; error: string | null }) {
  return (
    <div className="compose-foot">
      {error && <p className="error small" role="alert">{error}</p>}
      <button type="button" className="link" onClick={onCancel}>Annuler</button>
      <button className="btn rond" disabled={busy}>{busy ? "Envoi…" : label}</button>
    </div>
  );
}

function NewsForm({ initial, onDone, onCancel }: { initial: News | null; onDone: Done; onCancel: () => void }) {
  const me = useMe();
  const [title, setTitle] = useState(initial?.title ?? "");
  const [body, setBody] = useState(initial?.body ?? "");
  const [boolss, setBoolss] = useState<number | null>(initial?.boolss?.id ?? null);
  const aud = useTargets(initial, me.info_audiences ?? [], me.everyone_mode ?? null);
  const mine = !initial || initial.author?.username === me.username;
  const tags = useTags(initial, aud, me.boolss.find((b) => b.id === boolss)?.boquette);
  const [pinned, setPinned] = useState(initial?.pinned ?? false);
  const [until, setUntil] = useState("");
  const [renew, setRenew] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [pdfs, setPdfs] = useState<File[]>([]);
  const [noPhotos, setNoPhotos] = useState<number[]>([]);
  const [noDocs, setNoDocs] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const maxUntil = toLocalInput(new Date(Date.now() + 7 * 86400_000).toISOString());

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (tags.missing) return setError(NO_TAG);
    setBusy(true);
    setError(null);
    const fd = new FormData();
    const all = (name: string, values: (string | number | File)[]) => values.forEach((v) => fd.append(name, v instanceof File ? v : String(v)));
    fd.append("title", title);
    fd.append("body", body);
    if (boolss !== (initial?.boolss?.id ?? null)) fd.append("boolss", boolss === null ? "" : String(boolss));
    if (aud.shown) all("audiences", aud.targets);
    if (tags.ready) all("tags", tags.value.length ? tags.value : [""]);
    // On n'envoie l'épinglage que s'il change : modifier le texte ne relance pas les 7 jours.
    if (me.can_pin_info && (pinned !== (initial?.pinned ?? false) || renew || (pinned && until !== ""))) {
      fd.append("pinned", pinned ? "true" : "false");
      if (pinned && until) fd.append("pinned_until", new Date(until).toISOString());
    }
    all("images", files);
    all("remove_images", noPhotos);
    all("documents", pdfs);
    all("remove_documents", noDocs);
    try {
      onDone(await api<News>(initial ? `news/${initial.id}` : "news", { method: initial ? "PATCH" : "POST", body: fd }));
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <form className="compose" onSubmit={submit}>
      <div className="compose-texte">
        <Avatar who={initial?.author ?? me} />
        <input className="compose-titre" value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={177}
          placeholder="Titre de l'infal'ss" aria-label="Titre" />
        <textarea rows={5} value={body} onChange={(e) => setBody(e.target.value)} placeholder="Quoi de neuf ?" aria-label="Message" />
      </div>
      <Attachments files={files} setFiles={setFiles} pdfs={pdfs} setPdfs={setPdfs}
        photos={(initial?.images ?? []).filter((p) => !noPhotos.includes(p.id))} dropPhoto={(id) => setNoPhotos([...noPhotos, id])}
        docs={(initial?.documents ?? []).filter((d) => !noDocs.includes(d.id))} dropDoc={(id) => setNoDocs([...noDocs, id])} />
      {mine && <CertPick value={boolss} onChange={setBoolss} />}
      <AudienceBox aud={aud} what="info" />
      <TagField tags={tags} />
      {me.can_pin_info && (
        <Part title="Épingler">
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
              <p className="muted small">Sa notification est marquée importante.</p>
            </>
          )}
        </Part>
      )}
      <Foot busy={busy} error={error} onCancel={onCancel} label={aud.proposing ? "Proposer" : initial ? "Enregistrer" : "Publier"} />
    </form>
  );
}

export function EventForm({ initial, onDone, defaultStart, onCancel }: {
  initial: EventItem | null; onDone: Done; onCancel: () => void;
  /** Début proposé (format `YYYY-MM-DDTHH:MM`), par ex. le créneau touché dans l'agenda. */
  defaultStart?: string;
}) {
  const me = useMe();
  const [title, setTitle] = useState(initial?.title ?? "");
  const aud = useTargets(initial, me.event_audiences ?? [], me.event_everyone_mode ?? null);
  const tags = useTags(initial, aud);
  const [start, setStart] = useState(toLocalInput(initial?.start ?? null) || defaultStart || "");
  useEffect(() => { if (defaultStart) setStart(defaultStart); }, [defaultStart]);
  const [end, setEnd] = useState(toLocalInput(initial?.end ?? null));
  const [location, setLocation] = useState(initial?.location ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (tags.missing) return setError(NO_TAG);
    setBusy(true);
    setError(null);
    const json = {
      title, location, description,
      start: new Date(start).toISOString(),
      end: end ? new Date(end).toISOString() : null,
      ...(aud.shown && { audiences: aud.targets }),
      ...(tags.ready && { tags: tags.value }),
    };
    try {
      onDone(await api<EventItem>(initial ? `events/${initial.id}` : "events", { method: initial ? "PATCH" : "POST", json }));
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <form className="compose" onSubmit={submit}>
      <input className="compose-titre" value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200}
        placeholder="Titre de l'événement" aria-label="Titre" />
      <textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="De quoi s'agit-il ?" aria-label="Description" />
      <div className="row">
        <label>Début<DateTimeInput value={start} onChange={setStart} required /></label>
        <label>Fin (optionnel)<DateTimeInput value={end} onChange={setEnd} /></label>
      </div>
      <label>Lieu<input value={location} onChange={(e) => setLocation(e.target.value)} placeholder="K'fet, Biffute, Foyer…" /></label>
      <AudienceBox aud={aud} what="événement" />
      <TagField tags={tags} />
      <Foot busy={busy} error={error} onCancel={onCancel} label={aud.proposing ? "Proposer" : initial ? "Enregistrer" : "Publier"} />
    </form>
  );
}

function Part({ title, side, children }: { title: string; side?: ReactNode; children: ReactNode }) {
  const id = useId();
  return (
    <section className="compose-part" role="group" aria-labelledby={id}>
      <div className="compose-part-h"><h3 id={id}>{title}</h3>{side}</div>
      {children}
    </section>
  );
}

/** Certification affichée à côté de mon nom : un de mes bool'ss validés, ou aucune. */
function CertPick({ value, onChange }: { value: number | null; onChange: (id: number | null) => void }) {
  const own = useMe().boolss.filter((b) => b.state === "accepted");
  if (!own.length) return null;
  return (
    <Part title="Certification à afficher">
      <div className="cert-pick">
        {own.map((b) => (
          <button key={b.id} type="button" aria-pressed={value === b.id} onClick={() => onChange(b.id)}>
            <CertBadge color={b.color} /> {b.name} · {b.boquette}
          </button>
        ))}
        <button type="button" aria-pressed={value === null} onClick={() => onChange(null)}>Aucune</button>
      </div>
    </Part>
  );
}

const NO_TAG = "Choisis au moins un tag : c'est lui qui permet aux autres de filtrer.";
const MAX_TAGS = 5;

/** Tags de la publication. Tant qu'on n'y touche pas : ceux des boquettes visées et de la certification. */
function useTags(initial: { tags?: Tag[] } | null, aud: Targets, boquette?: string) {
  const list = useTagList();
  const [picked, setPicked] = useState<string[] | null>(initial ? (initial.tags ?? []).map((t) => t.key) : null);
  const known = new Set(list?.associations.map((t) => t.key));
  const cert = boquette && list?.associations.find((t) => norm(t.label) === norm(boquette))?.key;
  const guess = [...new Set([...(cert ? [cert] : []), ...aud.targets.map((k) => ASSO + k).filter((k) => known.has(k))])].slice(0, MAX_TAGS);
  const value = picked ?? guess;
  // Un ancien tag retiré depuis reste affiché, sinon on ne pourrait pas l'enlever.
  const extra = (initial?.tags ?? []).filter((t) => list && ![...list.topics, ...list.associations].some((x) => x.key === t.key));
  return {
    list: list && { ...list, topics: [...list.topics, ...extra] }, value, set: setPicked, ready: !!list,
    missing: !!list && !value.length && aud.shown && !aud.targets.includes(ME),
  };
}

function TagField({ tags }: { tags: ReturnType<typeof useTags> }) {
  if (!tags.list) return null;
  return (
    <Part title="Tags" side={<span className="muted small">de quoi ça parle</span>}>
      <TagPicker list={tags.list} value={tags.value} onChange={tags.set} max={MAX_TAGS} />
    </Part>
  );
}

const ALL = "tous";
const ME = "moi"; // « moi seul » : visible par son auteur uniquement

type Targets = ReturnType<typeof useTargets>;

/** À qui on publie. « Moi seul » et « Tout le monde » vont seuls ; les prom's se cumulent entre elles,
 *  les boquettes entre elles, jamais les deux. Rien de coché revient à « Moi seul ».
 *  Proposés : les canaux de mes rôles, plus ceux déjà sur la publication modifiée. */
function useTargets(initial: { audiences?: Audience[]; only_author?: boolean } | null, audiences: Audience[], everyone: Everyone) {
  const before = initial?.audiences ?? [];
  const wasPublic = !!initial && !before.length && !initial.only_author;
  const [targets, setTargets] = useState<string[]>(before.length ? before.map((a) => a.key) : wasPublic ? [ALL] : [ME]);
  const offered = [...audiences, ...before.filter((a) => !audiences.some((b) => b.key === a.key))];
  const family = (k: string) => offered.find((a) => a.key === k)?.kind ?? k;
  const toggle = (key: string) => setTargets((t) => {
    const next = t.includes(key) ? t.filter((k) => k !== key) : [...t.filter((k) => family(k) === family(key)), key];
    return next.length ? next : [ME];
  });
  const modeOf = (key: string) => (key === ALL ? everyone : offered.find((a) => a.key === key)?.mode);
  const kept = (key: string) => (key === ALL ? wasPublic : before.some((a) => a.key === key));
  const proposing = targets.some((k) => !kept(k) && modeOf(k) === "propose");
  // Aucun droit de publier : pas de choix, l'événement reste perso.
  return { targets, toggle, offered, everyone, modeOf, proposing, shown: offered.length > 0 || !!everyone };
}

function AudienceBox({ aud, what }: { aud: Targets; what: "info" | "événement" }) {
  const [q, setQ] = useState("");
  const one = what === "info" ? "Cette infal'ss" : "Cet événement";
  if (!aud.shown) return <p className="muted small">{one} sera visible par toi seul.</p>;
  const row = (key: string, label: string) => (
    <label key={key} className="check aud-row">
      <input type="checkbox" checked={aud.targets.includes(key)} onChange={() => aud.toggle(key)} />
      <span>{label}</span>
      {aud.modeOf(key) === "propose" && <span className="aud-tag">à valider</span>}
    </label>
  );
  const group = (title: string, kind: Audience["kind"]) => {
    const found = aud.offered.filter((a) => a.kind === kind && (matches(q, a.label) || aud.targets.includes(a.key)));
    return found.length > 0 && <><p className="aud-h">{title}</p>{found.map((a) => row(a.key, a.label))}</>;
  };
  return (
    <Part title="Publier pour" side={aud.offered.length > 6 && <SearchBox value={q} onChange={setQ} placeholder="Chercher" label="Chercher une prom's ou une boquette" />}>
      <div className="aud-list">
        {row(ME, "Moi seul")}
        {aud.everyone && row(ALL, "Tout le monde")}
        {group("Prom'ss", "proms")}
        {group("Boquettes", "group")}
      </div>
      <p className="muted small">
        {aud.targets.includes(ME) ? `${one} ne sera visible que par toi.`
          : aud.targets.includes(ALL) ? "Visible par tous les PG."
            : `Seuls les PG cochés ${what === "info" ? "la voient et reçoivent la notification" : "le voient dans leur agenda"}.`}
        {aud.proposing && ` ${what === "info" ? "Elle sera publiée une fois validée" : "Il sera publié une fois validé"} par Com int, ou par le Zident pour sa boquette.`}
      </p>
    </Part>
  );
}
