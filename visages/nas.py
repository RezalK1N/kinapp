"""Lecture seule du NAS (API File Station de Synology), sans Django.

Mêmes appels que `backend/photos/nas.py` : Auth, List, Download, rien d'autre. Les photos
arrivent en mémoire et ne sont jamais écrites sur le disque de la VM.
"""
import os
from pathlib import PurePosixPath

import requests
from requests.adapters import HTTPAdapter

EXCLUDE = {"#recycle", "@eaDir", "#snapshot"}
EXTENSIONS = {".jpg", ".jpeg", ".png"}
MAX_BYTES = 80 * 1024 * 1024


class NasError(Exception):
    pass


class _Pinned(HTTPAdapter):
    """Certificat autosigné : on vérifie son empreinte SHA-256."""

    def __init__(self, fingerprint):
        self._fp = fingerprint
        super().__init__()

    def init_poolmanager(self, *a, **kw):
        kw.update(assert_fingerprint=self._fp, cert_reqs="CERT_NONE", assert_hostname=False)
        super().init_poolmanager(*a, **kw)


class Nas:
    def __init__(self, env=os.environ):
        try:
            self.url = env["NAS_PHOTOS_URL"].rstrip("/") + "/webapi/entry.cgi"
            self.user, self.password = env["NAS_PHOTOS_USER"], env["NAS_PHOTOS_PASSWORD"]
        except KeyError as e:
            raise NasError(f"réglage manquant : {e.args[0]}") from None
        self.http = requests.Session()
        self.http.trust_env = False  # jamais par un proxy : le NAS est sur le réseau local
        fp = env.get("NAS_PHOTOS_FINGERPRINT", "").replace(":", "").lower()
        if fp:
            self.http.mount("https://", _Pinned(fp))
            self.http.verify = False
        self.sid = None

    def __enter__(self):
        self.sid = self._call("SYNO.API.Auth", 6, "login", account=self.user, passwd=self.password,
                              session="FileStation", format="sid")["sid"]
        return self

    def __exit__(self, *exc):
        try:
            self._call("SYNO.API.Auth", 6, "logout", session="FileStation")
        except NasError:
            pass
        self.http.close()

    def _post(self, stream=False, **q):
        if self.sid:
            q["_sid"] = self.sid
        try:
            r = self.http.post(self.url, data=q, timeout=30, stream=stream)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            raise NasError(f"NAS injoignable ({type(e).__name__})") from None

    def _call(self, api, version, method, **params):
        try:
            body = self._post(api=api, version=version, method=method, **params).json()
        except ValueError:
            raise NasError("réponse du NAS illisible") from None
        if not body.get("success"):
            raise NasError(f"erreur NAS {(body.get('error') or {}).get('code')}")
        return body.get("data") or {}

    def photos(self, folder):
        """Chemins des photos d'un dossier et de ses sous-dossiers, triés."""
        offset = 0
        while True:
            d = self._call("SYNO.FileStation.List", 2, "list", folder_path=folder, offset=offset, limit=1000,
                           sort_by="name")
            files = d.get("files") or []
            for f in files:
                name = f.get("name", "")
                if name.startswith(("@", ".")) or name in EXCLUDE:
                    continue
                if f.get("isdir"):
                    yield from self.photos(f["path"])
                elif PurePosixPath(name).suffix.lower() in EXTENSIONS:
                    yield f["path"]
            offset += len(files)
            if not files or offset >= int(d.get("total") or 0):
                return

    def read(self, path) -> bytes:
        with self._post(stream=True, api="SYNO.FileStation.Download", version=2, method="download",
                        path=path, mode="download") as r:
            if r.headers.get("Content-Type", "").startswith("application/json"):
                raise NasError("fichier illisible sur le NAS")
            out = bytearray()
            for chunk in r.iter_content(256 * 1024):
                out += chunk
                if len(out) > MAX_BYTES:
                    raise NasError("fichier trop gros")
            return bytes(out)
