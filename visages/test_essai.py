"""Tests sans modèle ni image de personne : `python -m unittest` dans ce dossier."""
import io
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs

import numpy as np
from PIL import Image

import essai
from nas import Nas, NasError
from visages import Face

TREE = {"/p/album": [("a.jpg", False), ("b.PNG", False), ("sous", True), ("@eaDir", True), ("notes.txt", False)],
        "/p/album/sous": [("c.jpeg", False)]}


def jpeg(color):
    out = io.BytesIO()
    Image.new("RGB", (80, 60), color).save(out, "JPEG")
    return out.getvalue()


class FakeNas(BaseHTTPRequestHandler):
    calls = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        q = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
        FakeNas.calls.append((q["api"], q["method"], self.path))
        kind, body = "application/json", {"success": True, "data": {}}
        if q["method"] == "login":
            body["data"] = {"sid": "S"}
        elif q.get("_sid") != "S":
            body = {"success": False, "error": {"code": 119}}
        elif q["method"] == "list":
            files = [{"name": n, "path": f"{q['folder_path']}/{n}", "isdir": d} for n, d in TREE[q["folder_path"]]]
            body["data"] = {"files": files, "total": len(files)}
        elif q["method"] == "download" and "b.PNG" in q["path"]:
            body = {"success": False, "error": {"code": 408}}
        elif q["method"] == "download":
            kind, body = "image/jpeg", jpeg("red")
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class NasTests(unittest.TestCase):
    def setUp(self):
        FakeNas.calls = []
        srv = HTTPServer(("127.0.0.1", 0), FakeNas)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.env = {"NAS_PHOTOS_URL": f"http://127.0.0.1:{srv.server_port}", "NAS_PHOTOS_USER": "u",
                    "NAS_PHOTOS_PASSWORD": "motdepasse"}

    def test_lists_photos_and_only_reads(self):
        with Nas(self.env) as nas:
            self.assertEqual(list(nas.photos("/p/album")), ["/p/album/a.jpg", "/p/album/b.PNG", "/p/album/sous/c.jpeg"])
            self.assertEqual(nas.read("/p/album/a.jpg"), jpeg("red"))
            with self.assertRaises(NasError):
                nas.read("/p/album/b.PNG")
        self.assertEqual({m for _, m, _ in FakeNas.calls}, {"login", "logout", "list", "download"})
        self.assertFalse([p for *_, p in FakeNas.calls if "motdepasse" in p])


class FakeSource:
    def photos(self, album):
        return ["1.jpg", "2.jpg", "3.jpg"]

    def read(self, path):
        return b"pas une image" if path == "3.jpg" else jpeg("red" if path == "1.jpg" else "blue")


def fake_detect(img):
    return [Face(50.0, img[:1, :1])]


def fake_embedder(name, threads=0):
    def embed(faces):
        v = np.array([f.crop.reshape(3) for f in faces], np.float32) + 1
        return v / np.linalg.norm(v, axis=1, keepdims=True)
    return embed


class EssaiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        (self.work / "selfies").mkdir()
        (self.work / "selfies/clio.jpg").write_bytes(jpeg("red"))

    def run_it(self, **kw):
        with mock.patch.object(essai, "Detector", lambda: fake_detect), \
                mock.patch.object(essai, "Embedder", fake_embedder):
            essai.analyse(FakeSource(), "/p/album", self.work, log=lambda *_: None, **kw)

    def test_full_run(self):
        self.run_it()
        raw = (self.work / "resultats.json").read_text()
        res = json.loads(raw)
        self.assertEqual([p["faces"] for p in res["photos"]], [1, 1, 0])
        self.assertIn("error", res["photos"][2])
        # Par photo : un nombre par volontaire, jamais une empreinte.
        self.assertEqual({type(v) for v in res["photos"][0]["scores"]["sface"].values()}, {float})
        self.assertIn("Pas encore de fichier", essai.summary(self.work))
        (self.work / "verite-clio.json").write_text(json.dumps({"name": "clio", "photos": [0]}))
        for k in ("sface", "mixte", "mixte2"):
            self.assertIn(f"| {k} | 0.55 | 1 | 1 | 0 (0 %) | 0 | 0 % |", essai.summary(self.work))
        (self.work / "verite-clio.json").write_text(json.dumps({"name": "clio", "photos": [1]}))
        self.assertIn("| sface | 0.55 | 1 | 0 | 1 (100 %) | 1 | 100 % |", essai.summary(self.work))
        (self.work / "bilan.md").write_text("x")
        essai.wipe(self.work)
        self.assertEqual([f.name for f in self.work.rglob("*") if f.is_file()], ["bilan.md"])

    def test_several_selfies_and_second_look(self):
        # Médiane : une référence ratée sur trois ne change rien.
        a, b = np.array([1, 0], np.float32), np.array([0, 1], np.float32)
        ref = {m: np.stack([a, a, b]) for m in essai.FILES}
        found = {m: np.stack([b, a]) for m in essai.FILES}
        self.assertEqual(essai.mixed(ref, found).tolist(), [0, 1])
        # MagFace ne voit que les visages proches d'un volontaire selon SFace, et rien s'il n'y en a pas.
        calls = []
        models = {"sface": lambda faces: np.stack(faces), "magface": lambda faces: calls.append(len(faces)) or np.stack(faces)}
        best, near = essai.embed([a, b], {"clio": {"sface": np.stack([a, a])}}, models)
        self.assertEqual((best, len(near["sface"]), calls), ({"clio": 1.0}, 1, [1]))
        best, near = essai.embed([b], {"clio": {"sface": np.stack([a, a])}}, models)
        self.assertEqual((best, "magface" in near, calls), ({"clio": 0.0}, False, [1]))
        # Un visage sûr ne se confirme pas lui-même, seulement les autres photos.
        first, seeds = np.array([0.2, 0.9]), [(0.9, 7, {m: b for m in essai.FILES})]
        self.assertEqual(essai.second_look(first, seeds, found, 7).tolist(), [0.2, 0.9])
        np.testing.assert_allclose(essai.second_look(first, seeds, found, 8), [0.6, 0.45])
        # Un dossier par volontaire ; tout s'efface, sous-dossiers compris.
        (self.work / "selfies/hibou").mkdir()
        for n in "12":
            (self.work / f"selfies/hibou/{n}.jpg").write_bytes(jpeg("blue"))
        self.run_it()
        res = json.loads((self.work / "resultats.json").read_text())
        self.assertEqual(res["names"], ["clio", "hibou"])
        self.assertGreater(res["photos"][1]["scores"]["mixte2"]["hibou"], 0.9)
        essai.wipe(self.work)
        self.assertEqual(list((self.work / "selfies").iterdir()), [])

    def test_refuses_more_than_one_album(self):
        with self.assertRaises(SystemExit):
            self.run_it(max_photos=2)


if __name__ == "__main__":
    unittest.main()
