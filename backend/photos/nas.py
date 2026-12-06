"""Client minimal de l'API File Station d'un NAS Synology, en lecture seule.

API documentée par Synology (« File Station API Guide ») : SYNO.API.Auth pour la session,
SYNO.FileStation.List pour lister un dossier, SYNO.FileStation.Download pour lire un
fichier. Aucune autre méthode n'est appelée : rien n'est créé, déplacé ni effacé.

Le mot de passe et la session (sid) ne sortent jamais de ce module ni des journaux.
"""
import logging
from dataclasses import dataclass

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter

log = logging.getLogger("kinapp.photos")

# Codes d'erreur Synology qui veulent dire « session expirée, se reconnecter ».
SESSION_ERRORS = {106, 107, 119}


class NasError(Exception):
    pass


@dataclass
class Entry:
    path: str
    name: str
    is_dir: bool
    size: int = 0
    mtime: int = 0


def conf():
    return settings.PHOTOS


def configured() -> bool:
    c = conf()
    return bool(c["NAS_URL"] and c["NAS_USER"] and c["NAS_PASSWORD"])


class _PinnedAdapter(HTTPAdapter):
    """https avec un certificat autosigné : on vérifie son empreinte SHA-256 à la place
    de la chaîne de confiance (urllib3 `assert_fingerprint`)."""

    def __init__(self, fingerprint: str, **kw):
        self._fp = fingerprint
        super().__init__(**kw)

    def init_poolmanager(self, *args, **kw):
        kw["assert_fingerprint"] = self._fp
        kw["cert_reqs"] = "CERT_NONE"
        kw["assert_hostname"] = False
        super().init_poolmanager(*args, **kw)


class Client:
    def __init__(self):
        if not configured():
            raise NasError("NAS non configuré")
        c = conf()
        self.base = c["NAS_URL"] + "/webapi/entry.cgi"
        self.timeout = c["TIMEOUT"]
        self.http = requests.Session()
        self.http.headers["User-Agent"] = "Kinapp-photos"
        if c["NAS_FINGERPRINT"]:
            self.http.mount("https://", _PinnedAdapter(c["NAS_FINGERPRINT"]))
            self.http.verify = False
        self.sid = None

    # --- session ---------------------------------------------------------------
    def login(self):
        c = conf()
        data = self._raw("SYNO.API.Auth", 6, "login", account=c["NAS_USER"], passwd=c["NAS_PASSWORD"],
                         session="FileStation", format="sid")
        self.sid = data.get("sid")
        if not self.sid:
            raise NasError("connexion au NAS refusée")

    def logout(self):
        if self.sid:
            try:
                self._raw("SYNO.API.Auth", 6, "logout", session="FileStation", _sid=self.sid)
            except Exception:
                pass
            self.sid = None

    def __enter__(self):
        self.login()
        return self

    def __exit__(self, *exc):
        self.logout()
        self.http.close()

    # --- appels -----------------------------------------------------------------
    def _raw(self, api, version, method, _sid=None, **params):
        q = {"api": api, "version": version, "method": method, **params}
        if _sid:
            q["_sid"] = _sid
        try:
            # POST : le mot de passe ne passe pas dans l'URL (ni dans les journaux du NAS).
            r = self.http.post(self.base, data=q, timeout=self.timeout)
            r.raise_for_status()
            body = r.json()
        except (requests.RequestException, ValueError) as e:
            raise NasError(f"NAS injoignable ({type(e).__name__})") from None
        if not body.get("success"):
            code = (body.get("error") or {}).get("code")
            raise NasError(f"erreur NAS {code}") if code not in SESSION_ERRORS else _SessionExpired(code)
        return body.get("data") or {}

    def call(self, api, version, method, **params):
        if not self.sid:
            self.login()
        try:
            return self._raw(api, version, method, _sid=self.sid, **params)
        except _SessionExpired:
            self.login()
            return self._raw(api, version, method, _sid=self.sid, **params)

    def list(self, folder: str, page: int = 1000):
        """Tous les éléments d'un dossier (dossiers et fichiers), page par page."""
        offset = 0
        while True:
            data = self.call("SYNO.FileStation.List", 2, "list", folder_path=folder, offset=offset, limit=page,
                             additional='["size","time"]', sort_by="name")
            files = data.get("files") or []
            for f in files:
                add = f.get("additional") or {}
                yield Entry(path=f.get("path", ""), name=f.get("name", ""), is_dir=bool(f.get("isdir")),
                            size=int(add.get("size") or 0), mtime=int((add.get("time") or {}).get("mtime") or 0))
            offset += len(files)
            if not files or offset >= int(data.get("total") or 0):
                return

    def download(self, path: str, chunk: int = 256 * 1024):
        """Contenu d'un fichier, par morceaux (générateur). Le flux est fermé à la fin."""
        if not self.sid:
            self.login()
        q = {"api": "SYNO.FileStation.Download", "version": 2, "method": "download", "path": path,
             "mode": "download", "_sid": self.sid}
        try:
            r = self.http.post(self.base, data=q, timeout=self.timeout, stream=True)
            r.raise_for_status()
        except requests.RequestException as e:
            raise NasError(f"NAS injoignable ({type(e).__name__})") from None
        if r.headers.get("Content-Type", "").startswith("application/json"):
            # Une erreur Synology arrive en JSON à la place du fichier.
            r.close()
            raise NasError("fichier illisible sur le NAS")
        try:
            yield from r.iter_content(chunk)
        finally:
            r.close()


class _SessionExpired(NasError):
    pass
