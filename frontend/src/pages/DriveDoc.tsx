import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ApiError, type OfficeOpen } from "../api";
import { DriveLogin, downloadUrl } from "./Drive";

/** Éditeur de documents (ONLYOFFICE) pour un fichier du Drive : `/drive/doc?p=…`.
 *  Les modifications sont enregistrées sur le NAS quand tout le monde a fermé le document. */

type DocEditor = { destroyEditor: () => void };
declare global {
  interface Window {
    DocsAPI?: { DocEditor: new (id: string, config: Record<string, unknown>) => DocEditor };
  }
}

const scripts = new Map<string, Promise<void>>();
function loadScript(src: string): Promise<void> {
  if (window.DocsAPI) return Promise.resolve();
  if (!scripts.has(src)) {
    scripts.set(src, new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src;
      s.onload = () => resolve();
      s.onerror = () => {
        scripts.delete(src);
        reject(new Error("L'éditeur de documents ne répond pas."));
      };
      document.head.appendChild(s);
    }));
  }
  return scripts.get(src)!;
}

export default function DriveDoc() {
  const [params] = useSearchParams();
  const path = params.get("p") ?? "";
  const name = path.split("/").pop() ?? "";
  const folder = path.split("/").slice(0, -1).join("/");
  const [error, setError] = useState<string | null>(null);
  const [login, setLogin] = useState(false);
  const [info, setInfo] = useState<OfficeOpen | null>(null);
  const [tick, setTick] = useState(0);
  const editor = useRef<DocEditor | null>(null);

  const retry = useCallback(() => {
    setLogin(false);
    setTick((t) => t + 1);
  }, []);

  useEffect(() => {
    let alive = true;
    setError(null);
    const mobile = window.matchMedia("(max-width: 700px)").matches;
    api<OfficeOpen>("drive/office/open", { method: "POST", json: { path, mobile } })
      .then(async (d) => {
        await loadScript(d.api_js);
        if (!alive || !window.DocsAPI) return;
        setInfo(d);
        editor.current?.destroyEditor();
        editor.current = new window.DocsAPI.DocEditor("dd-editor", {
          ...d.config, width: "100%", height: "100%",
        });
      })
      .catch((e) => {
        if (!alive) return;
        if (e instanceof ApiError && e.status === 401) setLogin(true);
        else setError(e.message);
      });
    return () => {
      alive = false;
      editor.current?.destroyEditor();
      editor.current = null;
    };
  }, [path, tick]);

  return (
    <div className="page dd">
      <div className="dd-head">
        <Link to={`/drive?p=${encodeURIComponent(folder)}`} className="btn ghost sm">‹ Dossier</Link>
        <span className="dd-title" title={name}>{name}</span>
        <a className="btn ghost sm" href={downloadUrl(path)}>Télécharger</a>
      </div>
      {info && !info.can_edit && info.readonly_reason && <p className="muted small dd-note">{info.readonly_reason}</p>}
      {info?.can_edit && (
        <p className="muted small dd-note">
          Tes modifications sont enregistrées sur le NAS quelques secondes après que tout le monde a fermé le document.
        </p>
      )}
      {login && <DriveLogin onDone={retry} />}
      {error && <p className="error">{error}</p>}
      <div className="dd-frame no-swipe" hidden={login || !!error}>
        <div id="dd-editor" />
      </div>
    </div>
  );
}
