"""Détection et empreinte des visages, sur processeur, sans service extérieur.

Modèles (licences vérifiées le 2026-12-31, voir docs/mes-photos.md) :
- YuNet (OpenCV Zoo, licence MIT) : trouve les visages ;
- SFace (OpenCV Zoo, licence Apache 2.0) et AuraFace v1 (fal, licence Apache 2.0) : empreinte.
Les modèles d'InsightFace (buffalo, antelopev2, SCRFD…) sont réservés à la recherche non
commerciale : ne pas les utiliser. Le dépôt d'AuraFace en contient des copies (scrfd_10g_bnkps,
1k3d68, 2d106det, genderage) : seul son fichier `glintr100.onnx` est pris ici.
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
FILES = {"sface": "face_recognition_sface_2021dec.onnx", "auraface": "glintr100.onnx"}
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
    def __init__(self, score=0.7, min_width=30):
        self.min_width = min_width
        self.net = cv2.FaceDetectorYN.create(str(MODELS / "face_detection_yunet_2023mar.onnx"), "", (320, 320),
                                             score, 0.3, 5000)

    def __call__(self, img) -> list[Face]:
        self.net.setInputSize((img.shape[1], img.shape[0]))
        found = self.net.detect(img)[1]
        out = []
        for f in found if found is not None else []:
            if f[2] < self.min_width:
                continue
            m, _ = cv2.estimateAffinePartial2D(f[4:14].reshape(5, 2).astype(np.float32), TEMPLATE, method=cv2.LMEDS)
            if m is not None:
                out.append(Face(float(f[2]), cv2.warpAffine(img, m, (112, 112))))
        return out


class Embedder:
    """Une empreinte (vecteur normé) par visage. `a @ b` = ressemblance, de -1 à 1."""

    def __init__(self, name: str, threads: int = 0):
        o = ort.SessionOptions()
        o.intra_op_num_threads = threads  # 0 = tous les cœurs
        o.log_severity_level = 3
        self.scale = name == "auraface"
        self.net = ort.InferenceSession(str(MODELS / FILES[name]), o, providers=["CPUExecutionProvider"])
        self.input = self.net.get_inputs()[0].name

    def __call__(self, faces: list[Face]) -> np.ndarray:
        out = []
        for f in faces:
            x = f.crop[None, ..., ::-1].transpose(0, 3, 1, 2).astype(np.float32)
            if self.scale:
                x = (x - 127.5) / 127.5
            e = self.net.run(None, {self.input: x})[0][0]
            out.append(e / np.linalg.norm(e))
        return np.array(out, np.float32)
