import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth, useMe } from "../auth";

type InstallEvent = Event & { prompt: () => Promise<void> };

export default function Profile() {
  const me = useMe();
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [install, setInstall] = useState<InstallEvent | null>(null);
  const standalone = window.matchMedia("(display-mode: standalone)").matches;

  useEffect(() => {
    const onPrompt = (e: Event) => {
      e.preventDefault();
      setInstall(e as InstallEvent);
    };
    window.addEventListener("beforeinstallprompt", onPrompt);
    return () => window.removeEventListener("beforeinstallprompt", onPrompt);
  }, []);

  return (
    <div className="page narrow">
      <header className="profile-head">
        <div className="avatar">{me.display_name.slice(0, 1).toUpperCase()}</div>
        <div>
          <h1>{me.display_name}</h1>
          <p className="muted">{me.first_name} {me.last_name}</p>
        </div>
      </header>

      <dl className="card facts">
        <div><dt>Fam's</dt><dd>{me.fams || "–"}</dd></div>
        <div><dt>Prom's</dt><dd>{me.proms || "–"}</dd></div>
        <div><dt>Identifiant niki</dt><dd>{me.username}</dd></div>
      </dl>

      <section className="card">
        <h2 className="h-small">Mes droits</h2>
        <div>{me.role_labels.map((r) => <span key={r} className="chip">{r}</span>)}</div>
        <p className="muted small">Tes droits viennent du LDAP, ils ne se modifient pas ici.</p>
      </section>

      <DirectoryForm />

      <section className="card soon">
        <h2 className="h-small">Solde Kfet</h2>
        <p className="muted">Bientôt dans l'appli.</p>
      </section>

      {!standalone && (
        <section className="card">
          <h2 className="h-small">Installer l'appli</h2>
          {install ? (
            <button className="btn ghost" onClick={() => install.prompt()}>Ajouter à l'écran d'accueil</button>
          ) : (
            <p className="muted small">
              Sur iPhone : bouton Partager puis « Sur l'écran d'accueil ». Sur Android : menu ⋮ puis « Installer l'application ».
            </p>
          )}
        </section>
      )}

      {me.can_access_admin && <a className="btn ghost" href="/admin/">Administration</a>}
      <button className="btn" onClick={() => logout().then(() => navigate("/", { replace: true }))}>Se déconnecter</button>
    </div>
  );
}

/** Ce que le PG renseigne lui-même pour l'annuaire (stocké dans Kinapp, pas dans niki). */
function DirectoryForm() {
  const me = useMe();
  const { updateMe } = useAuth();
  const [bucque, setBucque] = useState(me.bucque);
  const [kgibs, setKgibs] = useState(me.kgibs);
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);
  const dirty = bucque.trim() !== me.bucque || kgibs.trim() !== me.kgibs;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setState("saving");
    setError(null);
    try {
      // Bucque identique à celle de niki : on n'enregistre rien de spécial.
      await updateMe({ custom_bucque: bucque.trim() === me.niki_bucque ? "" : bucque.trim(), kgibs: kgibs.trim() });
      setState("saved");
    } catch (err) {
      setError((err as Error).message);
      setState("idle");
    }
  }

  return (
    <form className="card form" onSubmit={submit}>
      <h2 className="h-small">Mes infos dans l'annuaire</h2>
      <div className="row">
        <label>Bucque<input value={bucque} maxLength={46} placeholder={me.niki_bucque || "ta bucque"}
          onChange={(e) => { setBucque(e.target.value); setState("idle"); }} /></label>
        <label>Kgib's<input value={kgibs} maxLength={20} placeholder="n° de chambre"
          onChange={(e) => { setKgibs(e.target.value); setState("idle"); }} /></label>
      </div>
      <label className="check">
        <input type="checkbox" checked={me.hide_phone} onChange={(e) => updateMe({ hide_phone: e.target.checked })} />
        Masquer mon numéro dans l'annuaire
      </label>
      {error && <p className="error">{error}</p>}
      <div className="row" style={{ alignItems: "center" }}>
        <button className="btn" disabled={!dirty || state === "saving"}>Enregistrer</button>
        {state === "saved" && !dirty && <span className="muted small">Enregistré.</span>}
      </div>
    </form>
  );
}
