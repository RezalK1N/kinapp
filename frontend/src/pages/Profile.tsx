import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth, useMe } from "../auth";

type InstallEvent = Event & { prompt: () => Promise<void> };

export default function Profile() {
  const me = useMe();
  const { logout, updateMe } = useAuth();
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
        <div className="avatar">{(me.bucque || me.username).slice(0, 1).toUpperCase()}</div>
        <div>
          <h1>{me.bucque || me.username}</h1>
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
        <p className="muted small">Ces infos viennent de niki et du LDAP, elles ne se modifient pas ici.</p>
      </section>

      <section className="card">
        <h2 className="h-small">Annuaire</h2>
        <label className="check">
          <input type="checkbox" checked={me.hide_phone} onChange={(e) => updateMe({ hide_phone: e.target.checked })} />
          Masquer mon numéro dans l'annuaire
        </label>
      </section>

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

      {me.is_admin && <a className="btn ghost" href="/admin/">Administration</a>}
      <button className="btn" onClick={() => logout().then(() => navigate("/", { replace: true }))}>Se déconnecter</button>
    </div>
  );
}
