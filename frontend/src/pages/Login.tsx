import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth";
import Logo from "../components/Logo";

export default function Login() {
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username, password);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <form className="login-card" onSubmit={submit}>
        <Logo size={92} />
        <h1>Kinapp</h1>
        <p className="muted">L'appli de la rez</p>
        <label>
          Identifiant niki
          <input autoComplete="username" autoCapitalize="none" value={username}
            onChange={(e) => setUsername(e.target.value)} required />
        </label>
        <label>
          Mot de passe
          <input type="password" autoComplete="current-password" value={password}
            onChange={(e) => setPassword(e.target.value)} required />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="btn" disabled={busy}>{busy ? "Connexion…" : "Se connecter avec niki"}</button>
        <p className="muted small">Mêmes identifiants que le wifi. Mot de passe oublié : passe par niki.</p>
        <p className="muted small">
          <Link to="/confidentialite">Confidentialité</Link> · <Link to="/mentions-legales">Mentions légales</Link>
        </p>
        {import.meta.env.DEV && (
          <p className="dev-hint small">Dev : pg, comm, admin ou zikfet (nongadz : refusé), mot de passe « kinapp ».</p>
        )}
      </form>
    </div>
  );
}
