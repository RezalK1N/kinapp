import { useState, type FormEvent } from "react";
import { api, type EventItem, type News } from "../api";
import { fmtDay, fmtTime, toLocalInput } from "../format";
import { useApi } from "../hooks";

type Kind = "news" | "event";

export default function Publish() {
  const [kind, setKind] = useState<Kind>("news");
  const [editing, setEditing] = useState<News | EventItem | null>(null);
  const mineNews = useApi<News[]>("news?mine=1");
  const mineEvents = useApi<EventItem[]>("events?mine=1");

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
      <div className="seg" role="tablist">
        {(["news", "event"] as Kind[]).map((k) => (
          <button key={k} role="tab" aria-selected={kind === k} className={kind === k ? "on" : ""}
            onClick={() => { setKind(k); setEditing(null); }}>
            {k === "news" ? "Actu" : "Événement"}
          </button>
        ))}
      </div>

      {kind === "news" ? (
        <NewsForm key={editing?.id ?? "new-news"} initial={editing as News | null} onDone={done} />
      ) : (
        <EventForm key={editing?.id ?? "new-event"} initial={editing as EventItem | null} onDone={done} />
      )}

      <h2>Mes publications</h2>
      <div className="card">
        {(mineNews.data ?? []).map((n) => (
          <div key={`n${n.id}`} className="mine">
            <div><span className="chip">actu</span> {n.title}</div>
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
        {mineNews.data?.length === 0 && mineEvents.data?.length === 0 && <p className="muted">Rien publié pour l'instant.</p>}
      </div>
    </div>
  );
}

function NewsForm({ initial, onDone }: { initial: News | null; onDone: () => void }) {
  const [title, setTitle] = useState(initial?.title ?? "");
  const [body, setBody] = useState(initial?.body ?? "");
  const [pinned, setPinned] = useState(initial?.pinned ?? false);
  const [image, setImage] = useState<File | null>(null);
  const [removeImage, setRemoveImage] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const fd = new FormData();
    fd.append("title", title);
    fd.append("body", body);
    fd.append("pinned", pinned ? "true" : "false");
    if (image) fd.append("image", image);
    if (removeImage) fd.append("remove_image", "true");
    try {
      await api(initial ? `news/${initial.id}` : "news", { method: initial ? "PATCH" : "POST", body: fd });
      onDone();
      if (!initial) { setTitle(""); setBody(""); setPinned(false); setImage(null); }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="form card" onSubmit={submit}>
      <label>Titre<input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200} /></label>
      <label>Texte<textarea rows={5} value={body} onChange={(e) => setBody(e.target.value)} /></label>
      <label>Image
        <input type="file" accept="image/*" onChange={(e) => setImage(e.target.files?.[0] ?? null)} />
      </label>
      {initial?.image && (
        <label className="check"><input type="checkbox" checked={removeImage} onChange={(e) => setRemoveImage(e.target.checked)} /> Retirer l'image actuelle</label>
      )}
      <label className="check"><input type="checkbox" checked={pinned} onChange={(e) => setPinned(e.target.checked)} /> Épingler en haut de l'accueil</label>
      {error && <p className="error">{error}</p>}
      <div className="row">
        <button className="btn" disabled={busy}>{initial ? "Enregistrer" : "Publier"}</button>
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
