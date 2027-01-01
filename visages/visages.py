"""Détection et empreinte des visages, sur processeur, sans service extérieur.

Modèles (licences vérifiées le 2026-12-31, voir docs/mes-photos.md) :
- YuNet (OpenCV Zoo, licence MIT) : trouve les visages ;
- SFace (OpenCV Zoo) et MagFace iResNet50 (Meng et al., CVPR 2021), licence Apache 2.0 : empreinte.
Les deux ensemble se trompent moins que chacun seul. Les modèles d'InsightFace (buffalo,
antelopev2, SCRFD…) sont réservés à la recherche non commerciale : ne pas les utiliser.
"""
import io
import os
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

# Aucun envoi à l'extérieur : à fixer avant l'import, si une version >= 1.29 est installée un jour.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
import onnxruntime as ort  # noqa: E402
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 120_000_000
MODELS = Path(os.environ.get("VISAGES_MODELES", "/modeles"))
FILES = {"sface": "face_recognition_sface_2021dec.onnx", "magface": "magface_iresnet50.onnx"}
# Position des yeux, du nez et des coins de la bouche attendue par les deux modèles (112 x 112).
TEMPLATE = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                     [41.5493, 92.3655], [70.7299, 92.2041]], np.float32)


@dataclass
class Face:
    width: float
    crop: np.ndarray


def load(data: bytes, px: int) -> np.ndarray:
    """Image BGR, orientation EXIF appliquée, côté long réduit à `px`."""
    with Image.open(io.BytesIO(data)) as img:
        img.draft("RGB", (px, px))  # JPEG : décodage directement à taille réduite
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((px, px), Image.BILINEAR)
        return np.asarray(img)[..., ::-1].copy()


class Detector:
    """YuNet voit mal un visage de plus de 300 px (selfie, gros plan) : il le rate ou le compte
    plusieurs fois. L'image est donc relue en petit, et les grands visages viennent de là."""
    SMALL, BIG = 1 / 4, 250

    def __init__(self, score=0.5, min_width=30):
        self.min_width = min_width
        self.net = cv2.FaceDetectorYN.create(str(MODELS / "face_detection_yunet_2023mar.onnx"), "", (320, 320),
                                             score, 0.3, 5000)

    def boxes(self, img):
        """Cadre (x, y, largeur, hauteur) puis 5 points de chaque visage."""
        self.net.setInputSize((img.shape[1], img.shape[0]))
        found = self.net.detect(img)[1]
        return [] if found is None else list(found[:, :14])

    def __call__(self, img) -> list[Face]:
        k = self.SMALL
        small = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        big = [f for f in self.boxes(small) if f[2] >= self.BIG * k * 0.8]
        rest = [f for f in self.boxes(img)
                if self.min_width <= f[2] <= self.BIG and all(overlap(f * k, g) < 0.3 for g in big)]
        out = []
        for f, source, scale in [*((f, small, k) for f in big), *((f, img, 1) for f in rest)]:
            m, _ = cv2.estimateAffinePartial2D(f[4:14].reshape(5, 2).astype(np.float32), TEMPLATE, method=cv2.LMEDS)
            if m is not None:
                out.append(Face(float(f[2] / scale), cv2.warpAffine(source, m, (112, 112))))
        return out


def overlap(a, b) -> float:
    """Part commune de deux cadres (0 = aucune, 1 = identiques)."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    common = max(0, w) * max(0, h)
    return common / (a[2] * a[3] + b[2] * b[3] - common)


class Embedder:
    """Une empreinte (vecteur normé) par visage : somme du visage et de son miroir, un peu plus
    sûre que le visage seul. `a @ b` = ressemblance, de -1 à 1."""

    def __init__(self, name: str, threads: int = 0):
        o = ort.SessionOptions()
        o.intra_op_num_threads = threads  # 0 = tous les cœurs
        o.log_severity_level = 3
        self.name = name
        self.net = ort.InferenceSession(str(MODELS / FILES[name]), o, providers=["CPUExecutionProvider"])
        self.input = self.net.get_inputs()[0].name

    def prepare(self, crop):
        """SFace : RVB de 0 à 255 ; MagFace : BVR de 0 à 1 (comme leurs auteurs)."""
        x = crop[None, ..., ::-1] if self.name == "sface" else crop[None] / 255
        return x.transpose(0, 3, 1, 2).astype(np.float32)

    def __call__(self, faces: list[Face]) -> np.ndarray:
        out = []
        for f in faces:
            e = sum(self.net.run(None, {self.input: self.prepare(c)})[0][0] for c in (f.crop, f.crop[:, ::-1]))
            out.append(e / np.linalg.norm(e))
        return np.array(out, np.float32)
