import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, ApiError, driveUpload, type DriveItem, type DriveListing, type DriveStatus } from "../api";
import Icon from "../components/Icon";

/** Onglet Drive : les dossiers d'équipe du NAS, vus avec le compte du PG.
 *  `/drive` = ses espaces, `/drive?p=/drive rezal/…` = un dossier. */

const WORD_EXT = ["docx", "docm", "dotx", "doc", "odt", "rtf", "txt", "pdf"];
const SHEET_EXT = ["xlsx", "xlsm", "xlsb", "xltx", "xltm", "xls", "ods", "csv"];
const SLIDE_EXT = ["pptx", "pptm", "ppsx", "potx", "ppt", "odp"];
// Même liste que drive/office.py (TYPES).
const OFFICE_EXT = new Set([...WORD_EXT, ...SHEET_EXT, ...SLIDE_EXT]);
const IMAGE_EXT = new Set(["jpg", "jpeg", "png", "gif", "webp", "heic", "bmp"]);

export const ext = (name: string) => (name.includes(".") ? name.split(".").pop()!.toLowerCase() : "");

function iconFor(it: DriveItem): string {
  if (it.dir) return "folder";
  const e = ext(it.name);
  if (WORD_EXT.includes(e)) return "doc";
  if (SHEET_EXT.includes(e)) return "sheet";
  if (SLIDE_EXT.includes(e)) return "slides";
  if (IMAGE_EXT.has(e)) return "photo";
  return "file";
}

export function fmtSize(n: number): string {
  if (n < 1024) return `${n} o`;
  if (n < 1024 ** 2) return `${Math.round(n / 1024)} Ko`;
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(n < 10 * 1024 ** 2 ? 1 : 0).replace(".", ",")} Mo`;
  return `${(n / 1024 ** 3).toFixed(1).replace(".", ",")} Go`;
}

const fmtDate = (s: number) =>
  s ? new Date(s * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" }) : "";

const q = (path: string) => encodeURIComponent(path);
export const downloadUrl = (path: string) => `/api/drive/download?path=${q(path)}`;
const thumbUrl = (path: string, size = "small") => `/api/drive/thumb?path=${q(path)}&size=${size}`;
const isLogin = (e: unknown) => e instanceof ApiError && e.status === 401;

/** Nom d'un espace : « drive rezal » → « rezal », « For_PG » → « For PG ». */
export const spaceLabel = (name: string) => name.replace(/^drive\s+/i, "").replace(/_/g, " ");

export default function Drive() {
  const [status, setStatus] = useState<DriveStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [params] = useSearchParams();
  const path = params.get("p");

  const load = useCallback(() => {
    api<DriveStatus>("drive/status").then(setStatus).catch((e: Error) => setError(e.message));
  }, []);
  useEffect(load, [load]);
  const needLogin = useCallback(() => setStatus((s) => (s ? { ...s, connected: false } : s)), []);

  return (
    <div className="page dv">
      <h1>Drive</h1>
      {error && <p className="error">{error}</p>}
      {status && !status.available && (
        <p className="cv-note small">
          Le Drive n'est pas encore branché dans Kinapp. En attendant :{" "}
          <a href="https://drive.rezal.fr" target="_blank" rel="noreferrer">drive.rezal.fr</a>.
        </p>
      )}
      {status?.available && !status.connected && <DriveLogin onDone={load} />}
      {status?.available && status.connected &&
        (path ? <Folder path={path} status={status} onLogin={needLogin} /> : <Spaces onLogin={needLogin} />)}
      {status?.available && status.connected && <DriveFooter status={status} onOut={load} />}
    </div>
  );
}

export function DriveLogin({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [otp, setOtp] = useState("");
  const [needOtp, setNeedOtp] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("drive/connect", { method: "POST", json: { password, otp } });
      setPassword("");
      onDone();
    } catch (err) {
      const code = err instanceof ApiError ? (err.data as { code?: string } | null)?.code : undefined;
      if (code === "otp_required") setNeedOtp(true);
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card dv-login" onSubmit={submit}>
      <Icon name="drive" size={30} />
      <h2>Ouvre ton Drive</h2>
      <p className="muted small">
        Redonne ton mot de passe niki. Kinapp le vérifie, ouvre ta session sur le NAS de la rez puis l'oublie :
        il ne garde qu'un jeton de connexion, 7 jours. Tu vois les mêmes dossiers que sur drive.rezal.fr.
      </p>
      <label>
        Mot de passe
        <input type="password" autoComplete="current-password" value={password} required
          onChange={(e) => setPassword(e.target.value)} />
      </label>
      {needOtp && (
        <label>
          Code de double authentification
          <input inputMode="numeric" autoComplete="one-time-code" value={otp} onChange={(e) => setOtp(e.target.value)} />
        </label>
      )}
      {error && <p className="error small">{error}</p>}
      <button className="btn" disabled={busy || !password}>{busy ? "Connexion…" : "Ouvrir le Drive"}</button>
    </form>
  );
}

function Spaces({ onLogin }: { onLogin: () => void }) {
  const [spaces, setSpaces] = useState<DriveItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<{ spaces: DriveItem[] }>("drive/spaces")
      .then((d) => setSpaces(d.spaces))
      .catch((e) => (isLogin(e) ? onLogin() : setError(e.message)));
  }, [onLogin]);
  if (error) return <p className="error">{error}</p>;
  if (!spaces) return <p className="muted">Chargement…</p>;
  if (spaces.length === 0) return <p className="muted">Aucun dossier ne t'est ouvert sur le NAS.</p>;
  return (
    <>
      <p className="muted small">Les dossiers que le NAS t'ouvre, selon tes groupes (boquettes, prom's…).</p>
      <ul className="dv-spaces">
        {spaces.map((s) => (
          <li key={s.path}>
            <Link to={`/drive?p=${q(s.path)}`} className="card dv-space">
              <Icon name="folder" size={28} />
              <span className="dv-space-name">{spaceLabel(s.name)}</span>
              {s.writable === false && <span className="chip">lecture seule</span>}
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

type Upload = { id: number; name: string; progress: number; error?: string; done?: boolean };

function Folder({ path, status, onLogin }: { path: string; status: DriveStatus; onLogin: () => void }) {
  const navigate = useNavigate();
  const [data, setData] = useState<DriveListing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<DriveItem[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [newDir, setNewDir] = useState<string | null>(null);
  const [preview, setPreview] = useState<DriveItem | null>(null);
  const [drag, setDrag] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const uploadId = useRef(0);

  const fail = useCallback((e: unknown) => (isLogin(e) ? onLogin() : setError((e as Error).message)), [onLogin]);

  useEffect(() => {
    let alive = true;
    setError(null);
    api<DriveListing>(`drive/list?path=${q(path)}`)
      .then((d) => alive && setData(d))
      .catch((e) => alive && fail(e));
    return () => {
      alive = false;
    };
  }, [path, tick, fail]);

  useEffect(() => {
    setQuery("");
    setFound(null);
    setPreview(null);
  }, [path]);

  const parts = path.split("/").filter(Boolean);
  const crumbs = parts.map((p, i) => ({ name: i === 0 ? spaceLabel(p) : p, path: "/" + parts.slice(0, i + 1).join("/") }));
  const maxMb = status.upload_max_mb ?? 95;

  async function sendFiles(files: FileList | File[]) {
    const list = Array.from(files);
    const queued = list.map((f) => ({ id: ++uploadId.current, name: f.name, progress: 0 }));
    setUploads((u) => [...u.filter((x) => !x.done), ...queued]);
    for (const [i, f] of list.entries()) {
      const id = queued[i].id;
      const set = (patch: Partial<Upload>) => setUploads((u) => u.map((x) => (x.id === id ? { ...x, ...patch } : x)));
      if (f.size > maxMb * 1024 * 1024) {
        set({ error: `trop lourd (${maxMb} Mo au plus)` });
        continue;
      }
      try {
        const item = await driveUpload(path, f, (p) => set({ progress: p }));
        set({ progress: 1, done: true, name: item.name });
      } catch (e) {
        if (isLogin(e)) return onLogin();
        set({ error: (e as Error).message });
      }
    }
    setTick((t) => t + 1);
  }

  async function makeDir(e: FormEvent) {
    e.preventDefault();
    if (!newDir?.trim()) return;
    try {
      await api("drive/mkdir", { method: "POST", json: { path, name: newDir.trim() } });
      setNewDir(null);
      setTick((t) => t + 1);
    } catch (err) {
      fail(err);
    }
  }

  async function search(e: FormEvent) {
    e.preventDefault();
    if (query.trim().length < 2) return setFound(null);
    setSearching(true);
    try {
      const d = await api<{ items: DriveItem[] }>(`drive/search?path=${q(path)}&q=${encodeURIComponent(query.trim())}`);
      setFound(d.items);
    } catch (err) {
      fail(err);
    } finally {
      setSearching(false);
    }
  }

  function open(it: DriveItem) {
    if (it.dir) return navigate(`/drive?p=${q(it.path)}`);
    const e = ext(it.name);
    if (status.office && OFFICE_EXT.has(e)) return navigate(`/drive/doc?p=${q(it.path)}`);
    if (IMAGE_EXT.has(e)) return setPreview(it);
    window.location.href = downloadUrl(it.path);
  }

  const items = found ?? data?.items ?? [];
  const writable = !!data?.writable;

  return (
    <div
      className={`dv-folder${drag ? " drag" : ""}`}
      onDragOver={(e) => {
        if (!writable || !e.dataTransfer.types.includes("Files")) return;
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={(e) => e.currentTarget === e.target && setDrag(false)}
      onDrop={(e) => {
        if (!writable) return;
        e.preventDefault();
        setDrag(false);
        if (e.dataTransfer.files.length) sendFiles(e.dataTransfer.files);
      }}
    >
      <nav className="dv-trail small" aria-label="Dossiers">
        <Link to="/drive">Drive</Link>
        {crumbs.map((c, i) => (
          <span key={c.path}>
            {" › "}
            {i === crumbs.length - 1 ? <strong>{c.name}</strong> : <Link to={`/drive?p=${q(c.path)}`}>{c.name}</Link>}
          </span>
        ))}
      </nav>

      <div className="dv-bar">
        <form className="dv-search" onSubmit={search} role="search">
          <Icon name="search" size={18} />
          <input type="search" placeholder="Chercher dans ce dossier" value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              if (!e.target.value) setFound(null);
            }} />
        </form>
        {writable && (
          <>
            <button className="btn sm" onClick={() => fileInput.current?.click()}>
              <Icon name="upload" size={16} /> Déposer
            </button>
            <button className="btn ghost sm" onClick={() => setNewDir(newDir === null ? "" : null)}>+ Dossier</button>
            <input ref={fileInput} type="file" multiple hidden
              onChange={(e) => {
                if (e.target.files?.length) sendFiles(e.target.files);
                e.target.value = "";
              }} />
          </>
        )}
      </div>

      {newDir !== null && (
        <form className="dv-newdir" onSubmit={makeDir}>
          <input autoFocus placeholder="Nom du dossier" value={newDir} maxLength={200} onChange={(e) => setNewDir(e.target.value)} />
          <button className="btn sm" disabled={!newDir.trim()}>Créer</button>
          <button type="button" className="btn ghost sm" onClick={() => setNewDir(null)}>Annuler</button>
        </form>
      )}

      {uploads.length > 0 && (
        <ul className="dv-uploads small">
          {uploads.map((u) => (
            <li key={u.id} className={u.error ? "err" : u.done ? "ok" : ""}>
              <span className="dv-up-name">{u.name}</span>
              {u.error ? <span className="error">{u.error}</span> : u.done ? <span>envoyé</span> :
                <progress max={1} value={u.progress} />}
            </li>
          ))}
          {uploads.every((u) => u.done || u.error) && (
            <li><button className="btn ghost sm" onClick={() => setUploads([])}>Fermer</button></li>
          )}
        </ul>
      )}

      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Chargement…</p>}
      {searching && <p className="muted small">Recherche…</p>}
      {found && <p className="muted small">{found.length} résultat{found.length > 1 ? "s" : ""} pour « {query} ».</p>}
      {data && !writable && !found && <p className="muted small">Lecture seule : le NAS ne te donne pas le droit d'écrire ici.</p>}

      {data && items.length === 0 && !found && (
        <p className="muted dv-empty">{writable ? "Dossier vide. Dépose des fichiers avec le bouton ou en les glissant ici." : "Dossier vide."}</p>
      )}

      <ul className="dv-list">
        {items.map((it) => (
          <li key={it.path} className="dv-row">
            <button className="dv-open" onClick={() => open(it)}>
              {!it.dir && IMAGE_EXT.has(ext(it.name)) ? (
                <img className="dv-thumb" src={thumbUrl(it.path)} alt="" loading="lazy"
                  onError={(e) => ((e.target as HTMLImageElement).style.visibility = "hidden")} />
              ) : (
                <span className={`dv-ico ${iconFor(it)}`}><Icon name={iconFor(it)} size={22} /></span>
              )}
              <span className="dv-name">
                <span className="dv-title">{it.name}</span>
                <span className="muted small">
                  {found ? it.path.split("/").slice(1, -1).map(spaceLabel).join(" › ") : [it.dir ? "" : fmtSize(it.size), fmtDate(it.mtime)].filter(Boolean).join(" · ")}
                </span>
              </span>
            </button>
            {!it.dir && (
              <a className="dv-dl" href={downloadUrl(it.path)} aria-label={`Télécharger ${it.name}`} title="Télécharger">
                <Icon name="download" size={18} />
              </a>
            )}
          </li>
        ))}
      </ul>
      {data?.next != null && <p className="muted small">Seuls les 500 premiers éléments sont affichés.</p>}
      {drag && <div className="dv-drop">Lâche pour déposer dans « {crumbs[crumbs.length - 1]?.name} »</div>}

      {preview && (
        <div className="dv-viewer" role="dialog" aria-label={preview.name} onClick={() => setPreview(null)}>
          <div className="dv-viewer-bar" onClick={(e) => e.stopPropagation()}>
            <span className="dv-title">{preview.name}</span>
            <a className="btn sm" href={downloadUrl(preview.path)}>Télécharger</a>
            <button className="btn ghost sm" onClick={() => setPreview(null)} aria-label="Fermer">✕</button>
          </div>
          <img src={thumbUrl(preview.path, "large")} alt={preview.name} />
        </div>
      )}
    </div>
  );
}

function DriveFooter({ status, onOut }: { status: DriveStatus; onOut: () => void }) {
  const until = status.expires
    ? new Date(status.expires).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" })
    : "";
  return (
    <p className="dv-foot muted small">
      Connecté au NAS en tant que <strong>{status.account}</strong>{until && ` jusqu'au ${until}`}.{" "}
      <button className="linklike" onClick={() => api("drive/disconnect", { method: "POST" }).finally(onOut)}>
        Déconnecter le Drive
      </button>
      <br />
      Renommer, déplacer ou supprimer : pour l'instant sur{" "}
      <a href="https://drive.rezal.fr" target="_blank" rel="noreferrer">drive.rezal.fr</a>.
    </p>
  );
}
