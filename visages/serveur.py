"""Service de calcul de « Mes photos » (docs/mes-photos.md), appelé par Kinapp sur le réseau interne de Docker.

Il ne garde rien et n'écrit rien : chaque demande apporte la photo et les empreintes des volontaires, et repart
avec des ressemblances. Les empreintes des autres personnes disparaissent avec la demande. Il n'a ni accès
à Internet, ni au NAS, ni à la base de Kinapp.

    GET  /sante
    POST /reference  {"image": base64}                        → {"faces": n, "ref": empreinte ou null}
    POST /recherche  {"image": base64, "people": {id: {"refs": [empreintes], "seeds": [empreintes] ou null}}}
         → {"faces": n, "scores": {id: {"score": x, "face": empreinte ou null}}}

`seeds` absent = première lecture : `face` est rendue quand le visage est reconnu avec certitude (SURE). Présent
(même vide) = deuxième lecture, précisée par ces visages sûrs, venus d'AUTRES photos.
Une empreinte = SFace puis MagFace, en float32, le tout en base64.
"""
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

from essai import SURE, embed, mixed, second_look
from visages import FILES, Detector, Embedder, load

PORT = 7747
PX = 2048  # comme aux essais : le seuil de Kinapp (0,36) en dépend
DIMS = {"sface": 128, "magface": 512}
MAX_BODY = 120 * 1024 * 1024


def pack(vectors) -> str:
    return base64.b64encode(np.concatenate([vectors[m] for m in FILES]).astype("<f4").tobytes()).decode()


def unpack(text) -> dict:
    v = np.frombuffer(base64.b64decode(text), "<f4")
    if v.size != sum(DIMS.values()):
        raise ValueError("empreinte illisible")
    return dict(zip(DIMS, np.split(v, [DIMS["sface"]])))


class Engine:
    def __init__(self):
        self.detect = Detector()
        self.models = {m: Embedder(m) for m in FILES}
        self.lock = threading.Lock()  # une photo à la fois : le processeur est le même pour tous

    def reference(self, data: bytes) -> dict:
        with self.lock:
            faces = self.detect(load(data, PX))
            faces = [f for f in faces if f.width > max(g.width for g in faces) / 2]  # pas les petits visages du fond
            ref = pack({m: e(faces)[0] for m, e in self.models.items()}) if len(faces) == 1 else None
        return {"faces": len(faces), "ref": ref}

    def search(self, data: bytes, people: dict) -> dict:
        refs, seeds = {}, {}
        for who, p in people.items():
            each = [unpack(t) for t in p["refs"]]
            refs[who] = {m: np.stack([e[m] for e in each]) for m in FILES}
            seeds[who] = None if p.get("seeds") is None else [(0, 0, unpack(t)) for t in p["seeds"]]
        scores = {who: {"score": 0.0, "face": None} for who in people}
        with self.lock:
            faces = self.detect(load(data, PX))
            if not faces or not refs:
                return {"faces": len(faces), "scores": scores}
            _, found = embed(faces, refs, self.models)
        for who in people if "magface" in found else []:
            sims = mixed(refs[who], found)
            if seeds[who] is not None:
                sims = second_look(sims, seeds[who], found, None)
            top = int(sims.argmax())
            scores[who]["score"] = round(float(sims[top]), 4)
            if seeds[who] is None and sims[top] >= SURE:
                scores[who]["face"] = pack({m: found[m][top] for m in FILES})
        return {"faces": len(faces), "scores": scores}


class Handler(BaseHTTPRequestHandler):
    engine = None

    def log_message(self, *a):
        pass

    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.reply(200 if self.path == "/sante" else 404, {"ok": self.path == "/sante"})

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 < size <= MAX_BODY:
            return self.reply(413, {"error": "taille"})
        raw = self.rfile.read(size)
        try:
            q = json.loads(raw)
            data = base64.b64decode(q["image"])
            if self.path == "/reference":
                return self.reply(200, self.engine.reference(data))
            if self.path == "/recherche":
                return self.reply(200, self.engine.search(data, q["people"]))
        except Exception as e:  # photo abîmée ou demande mal formée : Kinapp passe à la suivante
            return self.reply(422, {"error": type(e).__name__})
        return self.reply(404, {"error": "inconnu"})


if __name__ == "__main__":
    Handler.engine = Engine()
    print(f"prêt sur le port {PORT}", flush=True)
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()
