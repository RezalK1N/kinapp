import { useState } from "react";
import { api } from "../api";
import { post, useCaisse, usePoll } from "./lib";
import { Empty, Modal } from "./ui";

type Text = { id: number; title: string; period: string; body: string; order: number; author: string };

export default function Story() {
  const { session, say } = useCaisse();
  const texts = usePoll<Text[]>("histoire");
  const [edit, setEdit] = useState<Partial<Text> | null>(null);
  const done = (m: string) => { setEdit(null); texts.reload(); say(m); };
  return (
    <div className="ks-story">
      <div className="ks-title"><h1>Histoire</h1>{session.is_admin && <button className="btn sm" onClick={() => setEdit({ order: (texts.data?.at(-1)?.order ?? 0) + 10 })}>Ajouter un texte</button>}</div>
      {texts.data?.length === 0 && <Empty>L'histoire de la Kfet reste à écrire.</Empty>}
      {texts.data?.map((t) => (
        <article key={t.id}>
          {t.period && <p className="muted small">{t.period}</p>}
          <h2>{t.title}</h2>
          <p className="ks-text">{t.body}</p>
          {session.is_admin && <button className="link" onClick={() => setEdit(t)}>Modifier</button>}
        </article>
      ))}
      {edit && (
        <Modal title={edit.id ? "Modifier le texte" : "Ajouter un texte"} action="Enregistrer" wide onClose={() => setEdit(null)} onSubmit={async () => {
          const json = { title: edit.title ?? "", period: edit.period ?? "", body: edit.body ?? "", order: edit.order ?? 0 };
          if (edit.id) await api(`caisse/histoire/${edit.id}`, { method: "PATCH", json });
          else await post("histoire", json);
          done("Texte enregistré.");
        }}>
          <div className="ks-two">
            <label>Titre<input autoFocus required maxLength={120} value={edit.title ?? ""} onChange={(e) => setEdit({ ...edit, title: e.target.value })} /></label>
            <label>Époque<input maxLength={40} value={edit.period ?? ""} onChange={(e) => setEdit({ ...edit, period: e.target.value })} placeholder="2012" /></label>
          </div>
          <label>Texte<textarea required rows={10} maxLength={20000} value={edit.body ?? ""} onChange={(e) => setEdit({ ...edit, body: e.target.value })} /></label>
          <label>Ordre d'affichage<input type="number" value={edit.order ?? 0} onChange={(e) => setEdit({ ...edit, order: Number(e.target.value) })} /></label>
          {edit.id && <button type="button" className="link danger" onClick={() => api(`caisse/histoire/${edit.id}`, { method: "DELETE" }).then(() => done("Texte supprimé."))}>Supprimer ce texte</button>}
        </Modal>
      )}
    </div>
  );
}
