import { useState, type FormEvent } from "react";
import { api, type Audience, type EventItem, type News } from "../api";
import { useMe } from "../auth";
import { fmtDay, fmtTime, toLocalInput } from "../format";
import { useApi } from "../hooks";

type Kind = "news" | "event";

export default function Publish() {
  const me = useMe();
  const kinds: Kind[] = [...(me.can_post_info ? ["news" as Kind] : []), ...(me.can_publish ? ["event" as Kind] : [])];
  const [kind, setKind] = useState<Kind>(kinds[0] ?? "news");
  const [editing, setEditing] = useState<News | EventItem | null>(null);
  const mineNews = useApi<News[]>(me.can_post_info ? "news?mine=1" : null);
  const mineEvents = useApi<EventItem[]>(me.can_publish ? "events?mine=1" : null);

  const done = () => {
    setEditing(null);
    mineNews.reload();
    mineEvents.reload();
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
      {kinds.length > 1 && <div className="seg" role="tablist">
        {kinds.map((k) => (
          <button key={k} role="tab" aria-selected={kind === k} className={kind === k ? "on" : ""}
            onClick={() => { setKind(k); setEditing(null); }}>
            {k === "news" ? "Info" : "Événement"}
          </button>
        ))}
      </div>}

      {kind === "news" ? (
        <NewsForm key={editing?.id ?? "new-news"} initial={editing as News | null} onDone={done} canPin={me.can_pin_info}
          everyone={me.can_post_info_everyone} audiences={me.info_audiences ?? []} />
      ) : (
        <EventForm key={editing?.id ?? "new-event"} initial={editing as EventItem | null} onDone={done} />
      )}

      <h2>Mes publications</h2>
      <div className="card">
        {(mineNews.data ?? []).map((n) => (
          <div key={`n${n.id}`} className="mine">
            <div><span className="chip">{n.pinned ? "info épinglée" : "info"}</span> {n.title}
              {n.audiences?.length > 0 && <span className="muted small"> · pour {n.audiences.map((a) => a.label).join(", ")}</span>}</div>
            <div className="mine-actions">
              <button className="link" onClick={() => startEdit("news", n)}>modifier</button>
              <button className="link danger" onClick={() => remove("news", n.id)}>supprimer</button>
            </div>
          </div>
        ))}
        {(mineEvents.data ?? []).map((e) => (
          <div key={`e${e.id}`} className="mine">
            <div><span className="chip">événement</span> {e.title} <span className="muted small">{fmtDay(e.start)} {fmtTime(e.start)}</span></div>
            <div className="mine-actions">
              <button className="link" onClick={() => startEdit("event", e)}>modifier</button>
              <button className="link danger" onClick={() => remove("event", e.id as number)}>supprimer</button>
            </div>
          </div>
        ))}
        {!mineNews.data?.length && !mineEvents.data?.length && <p className="muted">Rien publié pour l'instant.</p>}
      </div>
    </div>
  );
}

function NewsForm({ initial, onDone, canPin, everyone, audiences }: {
  initial: News | null; onDone: () => void; canPin: boolean; everyone: boolean; audiences: Audience[];
}) {
  const [title, setTitle] = useState(initial?.title ?? "");
  // Audiences cochées ; aucune = tout le monde (si le rôle le permet).
  const [targets, setTargets] = useState<string[]>(initial?.audiences?.map((a) => a.key) ?? []);
  // Proposées : celles du rôle, plus celles déjà sur l'info modifiée.
  const offered = [...audiences, ...(initial?.audiences ?? []).filter((a) => !audiences.some((b) => b.key === a.key))];
  const toggle = (key: string) => setTargets((t) => (t.includes(key) ? t.filter((k) => k !== key) : [...t, key]));
  const missingTarget = !everyone && targets.length === 0;
  const [body, setBody] = useState(initial?.body ?? "");
  const [pinned, setPinned] = useState(initial?.pinned ?? false);
  const [until, setUntil] = useState("");
  const [renew, setRenew] = useState(false);
  const [image, setImage] = useState<File | null>(null);
  const [removeImage, setRemoveImage] = useState(false);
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
    if (offered.length || targets.length) {
      if (targets.length) targets.forEach((k) => fd.append("audiences", k));
      else fd.append("audiences", "");
    }
    // On n'envoie l'épinglage que s'il change : modifier le texte ne relance pas les 7 jours.
    const pinChanged = pinned !== (initial?.pinned ?? false) || renew || (pinned && until !== "");
    if (canPin && pinChanged) {
      fd.append("pinned", pinned ? "true" : "false");
      if (pinned && until) fd.append("pinned_until", new Date(until).toISOString());
    }
    if (image) fd.append("image", image);
    if (removeImage) fd.append("remove_image", "true");
    try {
      await api(initial ? `news/${initial.id}` : "news", { method: initial ? "PATCH" : "POST", body: fd });
      onDone();
      if (!initial) { setTitle(""); setBody(""); setPinned(false); setUntil(""); setImage(null); setTargets([]); }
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
      {offered.length > 0 && (
        <fieldset className="pin-box aud-box">
          <legend>Publier pour</legend>
          {everyone && (
            <label className="check"><input type="checkbox" checked={targets.length === 0} onChange={() => setTargets([])} /> Tout le monde</label>
          )}
          {offered.map((a) => (
            <label key={a.key} className="check">
              <input type="checkbox" checked={targets.includes(a.key)} onChange={() => toggle(a.key)} /> {a.label}
            </label>
          ))}
          <p className="muted small">
            {targets.length === 0
              ? (everyone ? "Visible par tous les PG." : "Coche au moins une case.")
              : "Seuls les PG des cases cochées voient cette info et reçoivent sa notification. Les deux prom's = bi-prom's."}
          </p>
        </fieldset>
      )}
      <label>Image (optionnel)
        <input type="file" accept="image/*" onChange={(e) => setImage(e.target.files?.[0] ?? null)} />
      </label>
      {initial?.image && (
        <label className="check"><input type="checkbox" checked={removeImage} onChange={(e) => setRemoveImage(e.target.checked)} /> Retirer l'image actuelle</label>
      )}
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
                <input type="datetime-local" value={until} max={maxUntil} onChange={(e) => setUntil(e.target.value)} />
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
        <button className="btn" disabled={busy || missingTarget}>{initial ? "Enregistrer" : "Publier"}</button>
        {initial && <button type="button" className="btn ghost" onClick={onDone}>Annuler</button>}
      </div>
    </form>
  );
}

function EventForm({ initial, onDone }: { initial: EventItem | null; onDone: () => void }) {
  const [title, setTitle] = useState(initial?.title ?? "");
  const [start, setStart] = useState(toLocalInput(initial?.start ?? null));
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
    };
    try {
      await api(initial ? `events/${initial.id}` : "events", { method: initial ? "PATCH" : "POST", json });
      onDone();
      if (!initial) { setTitle(""); setStart(""); setEnd(""); setLocation(""); setDescription(""); }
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
        <label>Début<input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} required /></label>
        <label>Fin (optionnel)<input type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} /></label>
      </div>
      <label>Lieu<input value={location} onChange={(e) => setLocation(e.target.value)} placeholder="Kfet, Biffute, Foyer…" /></label>
      <label>Description<textarea rows={4} value={description} onChange={(e) => setDescription(e.target.value)} /></label>
      {error && <p className="error">{error}</p>}
      <div className="row">
        <button className="btn" disabled={busy}>{initial ? "Enregistrer" : "Publier"}</button>
        {initial && <button type="button" className="btn ghost" onClick={onDone}>Annuler</button>}
      </div>
    </form>
  );
}
