"""Appels File Station au nom d'un PG (sa session NAS, son jeton). API documentée par
Synology (« File Station API Guide ») : Auth, List, Thumb, Download, Upload, CreateFolder,
Search. Rien d'autre : pas de suppression, de déplacement ni de partage en V1.

Le mot de passe ne sort pas de `login` ; ni lui ni le jeton n'apparaissent dans les journaux.
"""
from __future__ import annotations

import json
import logging
import os
import uuid
from urllib.parse import urlencode
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import caches

from photos.nas import _PinnedAdapter

log = logging.getLogger("kinapp.drive")

SESSION_ERRORS = {106, 107, 119}
# Réponses de SYNO.API.Auth login.
AUTH_BAD_PASSWORD = 400
AUTH_DISABLED = 401
AUTH_NO_PERMISSION = 402
AUTH_OTP_REQUIRED = 403
AUTH_OTP_FAILED = 404
AUTH_OTP_ENFORCED = 406
AUTH_IP_BLOCKED = 407
# File Station
NOT_PERMITTED = {105, 407, 411}
NOT_FOUND = {408, 599}
EXISTS = {414, 1805, 1101}

# Le NAS a bloqué l'adresse de Kinapp : plus aucun essai de connexion pendant ce temps.
BLOCK_KEY = "drive:nas-blocked"
BLOCK_SECONDS = 30 * 60


class NasError(Exception):
    def __init__(self, code=None, msg=""):
        self.code = code
        super().__init__(msg or f"erreur NAS {code}")


class SessionExpired(NasError):
    pass


class AuthRefused(NasError):
    pass


class Unreachable(NasError):
    pass


@dataclass
class Item:
    name: str
    path: str
    is_dir: bool
    size: int = 0
    mtime: int = 0
    writable: bool | None = None

    def json(self):
        d = {"name": self.name, "path": self.path, "dir": self.is_dir, "size": self.size, "mtime": self.mtime}
        if self.writable is not None:
            d["writable"] = self.writable
        return d


def conf():
    return settings.DRIVE


def configured() -> bool:
    c = conf()
    return bool(c["ENABLED"] and c["NAS_URL"])


def account_for(username: str) -> str:
    return username + conf()["ACCOUNT_SUFFIX"]


def nas_blocked() -> bool:
    return bool(caches["shared"].get(BLOCK_KEY))


def _session() -> requests.Session:
    c = conf()
    http = requests.Session()
    http.headers["User-Agent"] = "Kinapp-drive"
    if c["NAS_FINGERPRINT"]:
        http.mount("https://", _PinnedAdapter(c["NAS_FINGERPRINT"]))
        http.verify = False
    return http


def _entry() -> str:
    return conf()["NAS_URL"] + "/webapi/entry.cgi"


def _writable(add: dict) -> bool | None:
    acl = ((add or {}).get("perm") or {}).get("acl")
    if not isinstance(acl, dict):
        return None
    return bool(acl.get("write") or acl.get("append"))


def _item(f: dict) -> Item:
    add = f.get("additional") or {}
    return Item(name=f.get("name", ""), path=f.get("path", ""), is_dir=bool(f.get("isdir")),
                size=int(add.get("size") or 0), mtime=int((add.get("time") or {}).get("mtime") or 0),
                writable=_writable(add))


def login(account: str, password: str, otp: str = "") -> str:
    """Ouvre une session File Station ; renvoie le jeton (sid). AuthRefused(code) sinon."""
    if nas_blocked():
        raise AuthRefused(AUTH_IP_BLOCKED)
    q = {"api": "SYNO.API.Auth", "version": 6, "method": "login", "account": account, "passwd": password,
         "session": "FileStation", "format": "sid"}
    if otp:
        q["otp_code"] = otp
    http = _session()
    try:
        r = http.post(_entry(), data=q, timeout=conf()["TIMEOUT"])
        r.raise_for_status()
        body = r.json()
    except (requests.RequestException, ValueError) as e:
        raise Unreachable(msg=f"NAS injoignable ({type(e).__name__})") from None
    finally:
        http.close()
    if not body.get("success"):
        code = (body.get("error") or {}).get("code")
        if code == AUTH_IP_BLOCKED:
            caches["shared"].set(BLOCK_KEY, 1, BLOCK_SECONDS)
            log.error("le NAS bloque l'adresse de Kinapp : connexions au Drive suspendues %s min", BLOCK_SECONDS // 60)
        raise AuthRefused(code)
    sid = (body.get("data") or {}).get("sid")
    if not sid:
        raise AuthRefused(None)
    return sid


class MultipartFile:
    """Corps multipart/form-data lu au fil de l'eau (le fichier n'est jamais entièrement
    en mémoire). Le fichier est la dernière partie, comme l'exige File Station."""

    def __init__(self, fields: dict, filename: str, fileobj, size: int):
        self.boundary = "kinapp" + uuid.uuid4().hex
        b = self.boundary
        head = b"".join(
            f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items())
        safe = filename.replace('"', "'").replace("\r", " ").replace("\n", " ")
        head += (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{safe}"\r\n'
                 "Content-Type: application/octet-stream\r\n\r\n").encode()
        self._parts = [head, fileobj, f"\r\n--{b}--\r\n".encode()]
        self._len = len(head) + size + len(self._parts[2])
        self._i = 0
        self._buf = b""

    @property
    def content_type(self):
        return f"multipart/form-data; boundary={self.boundary}"

    def __len__(self):
        return self._len

    def read(self, n=-1):
        if n is None or n < 0:
            n = 1 << 20
        out = b""
        while len(out) < n and self._i < len(self._parts):
            part = self._parts[self._i]
            if isinstance(part, bytes):
                take = part[: n - len(out)]
                out += take
                rest = part[len(take):]
                if rest:
                    self._parts[self._i] = rest
                else:
                    self._i += 1
            else:
                chunk = part.read(n - len(out))
                if chunk:
                    out += chunk
                else:
                    self._i += 1
        return out


class Nas:
    """Client File Station sur le jeton d'un PG. SessionExpired = redemander le mot de passe."""

    def __init__(self, sid: str):
        self.sid = sid
        self.http = _session()
        self.timeout = conf()["TIMEOUT"]

    def close(self):
        self.http.close()

    def _check(self, body: dict):
        if not body.get("success"):
            code = (body.get("error") or {}).get("code")
            if code in SESSION_ERRORS:
                raise SessionExpired(code)
            raise NasError(code)
        return body.get("data") or {}

    def call(self, api, version, method, **params):
        q = {"api": api, "version": version, "method": method, "_sid": self.sid, **params}
        try:
            r = self.http.post(_entry(), data=q, timeout=self.timeout)
            r.raise_for_status()
            body = r.json()
        except (requests.RequestException, ValueError) as e:
            raise Unreachable(msg=f"NAS injoignable ({type(e).__name__})") from None
        return self._check(body)

    def logout(self):
        try:
            self.call("SYNO.API.Auth", 6, "logout", session="FileStation")
        except NasError:
            pass

    # --- lecture -----------------------------------------------------------------
    def shares(self) -> list[Item]:
        data = self.call("SYNO.FileStation.List", 2, "list_share", offset=0, limit=500, sort_by="name",
                         additional='["perm","time"]')
        return [_item({**s, "isdir": True}) for s in data.get("shares") or []]

    def list(self, folder: str, offset: int = 0, limit: int = 500) -> tuple[list[Item], int]:
        data = self.call("SYNO.FileStation.List", 2, "list", folder_path=folder, offset=offset, limit=limit,
                         sort_by="name", additional='["size","time","perm"]')
        return [_item(f) for f in data.get("files") or []], int(data.get("total") or 0)

    def info(self, path: str) -> Item:
        data = self.call("SYNO.FileStation.List", 2, "getinfo", path=json.dumps([path]),
                         additional='["size","time","perm"]')
        files = data.get("files") or []
        if not files or files[0].get("code"):
            raise NasError((files[0].get("code") if files else 408) or 408)
        return _item(files[0])

    def _stream(self, params: dict) -> requests.Response:
        q = {**params, "_sid": self.sid}
        try:
            r = self.http.post(_entry(), data=q, timeout=self.timeout, stream=True)
            r.raise_for_status()
        except requests.RequestException as e:
            raise Unreachable(msg=f"NAS injoignable ({type(e).__name__})") from None
        if r.headers.get("Content-Type", "").startswith(("application/json", "text/plain")):
            # Une erreur Synology arrive en JSON à la place du fichier.
            try:
                body = r.json()
            except ValueError:
                body = {"success": False, "error": {"code": 408}}
            r.close()
            self._check(body if not body.get("success") else {"success": False, "error": {"code": 408}})
        return r

    def thumb(self, path: str, size: str = "small") -> requests.Response:
        return self._stream({"api": "SYNO.FileStation.Thumb", "version": 2, "method": "get", "path": path,
                             "size": size})

    def download(self, path: str) -> requests.Response:
        return self._stream({"api": "SYNO.FileStation.Download", "version": 2, "method": "download",
                             "path": path, "mode": "download"})

    def search(self, folder: str, pattern: str, limit: int = 200, wait: float = 6.0) -> list[Item]:
        import time

        data = self.call("SYNO.FileStation.Search", 2, "start", folder_path=json.dumps([folder]), recursive="true",
                         pattern=pattern)
        task = data.get("taskid")
        if not task:
            return []
        found, deadline = [], time.monotonic() + wait
        try:
            while True:
                res = self.call("SYNO.FileStation.Search", 2, "list", taskid=task, offset=0, limit=limit,
                                additional='["size","time"]')
                found = res.get("files") or []
                if res.get("finished") or len(found) >= limit or time.monotonic() > deadline:
                    break
                time.sleep(0.4)
        finally:
            for m in ("stop", "clean"):
                try:
                    self.call("SYNO.FileStation.Search", 2, m, taskid=task)
                except NasError:
                    pass
        return [_item(f) for f in found[:limit]]

    # --- écriture (dans les dossiers où le NAS donne le droit au PG) -----------------
    def mkdir(self, folder: str, name: str) -> Item:
        data = self.call("SYNO.FileStation.CreateFolder", 2, "create", folder_path=json.dumps([folder]),
                         name=json.dumps([name]), force_parent="false", additional='["time","perm"]')
        folders = data.get("folders") or []
        return _item({**(folders[0] if folders else {"name": name, "path": f"{folder}/{name}"}), "isdir": True})

    def upload(self, folder: str, name: str, fileobj, size: int, overwrite: bool = False):
        body = MultipartFile({"api": "SYNO.FileStation.Upload", "version": 2, "method": "upload",
                              "path": folder, "create_parents": "false",
                              "overwrite": "true" if overwrite else "false", "_sid": self.sid},
                             name, fileobj, size)
        # DSM lit le jeton de l'envoi dans l'adresse, pas dans le formulaire (sinon 119 « session
        # inconnue », ce qui déconnectait le PG du Drive à chaque dépôt). Requête serveur à serveur :
        # l'adresse ne passe par aucun navigateur ni journal de Kinapp.
        query = urlencode({"api": "SYNO.FileStation.Upload", "version": 2, "method": "upload",
                           "_sid": self.sid})
        try:
            r = self.http.post(f"{_entry()}?{query}",
                               data=body, headers={"Content-Type": body.content_type},
                               timeout=max(self.timeout, 300))
            r.raise_for_status()
            res = r.json()
        except (requests.RequestException, ValueError) as e:
            raise Unreachable(msg=f"NAS injoignable ({type(e).__name__})") from None
        self._check(res)


def split_name(name: str) -> tuple[str, str]:
    stem, ext = os.path.splitext(name)
    if not stem:  # « .bashrc »
        return name, ""
    return stem, ext
