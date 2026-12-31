"""Essai de « Mes photos » sur UN album, avec quelques volontaires. Rien ne va dans Kinapp.

    essai.py analyser --album "/drive photss/…"   lit l'album, compare aux selfies
    essai.py bilan                                erreurs, oublis et temps, après correction
    essai.py effacer                              supprime selfies, résultats et miniatures

Dossier de travail (/donnees) : `selfies/<nom>/*.jpg` (3 ou 4 photos de face, une seule personne
par fichier ; `selfies/<nom>.jpg` marche aussi avec une seule), puis
`resultats.json`, `correction.html`, `verite-<nom>.json`, `bilan.md`.

Vie privée : les empreintes (volontaires comme inconnus) n'existent qu'en mémoire. Pour
chaque photo on garde le nombre de visages et, par volontaire, la meilleure ressemblance.
Seules les empreintes des selfies, et des visages reconnus avec certitude comme un volontaire,
restent en mémoire jusqu'à la fin ; les autres disparaissent avec leur photo.

Quatre réglages sont comparés : `sface` et `magface` seuls, `mixte` (moyenne des deux) et `mixte2`
(deuxième lecture de l'album, où les visages sûrs de la première servent de références de plus).
"""
import argparse
import base64
import html
import io
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from nas import Nas, NasError
from visages import FILES, Detector, Embedder, load

SURE = 0.42  # ressemblance `mixte` à partir de laquelle un visage sert de référence (moins d'1 erreur sur 100 000)
MAX_SURE = 12  # par volontaire
SETTINGS = (*FILES, "mixte", "mixte2")
SIZES = (5_000, 15_000, 20_000)
MAX_ALBUM = 1500  # garde-fou : l'essai porte sur un album, pas sur tout le NAS


def selfies(folder: Path, detect, models, px):
    """{nom: {modèle: une empreinte par photo de référence}}"""
    faces_of = {}
    for f in sorted([*folder.glob("*"), *folder.glob("*/*")]):
        if f.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
            continue
        faces = detect(load(f.read_bytes(), px))
        faces = [x for x in faces if x.width > max(y.width for y in faces) / 2]  # pas les petits visages du fond
        if len(faces) != 1:
            sys.exit(f"{f.name} : {len(faces)} visage(s) trouvé(s), il en faut exactement un. Refaire ce selfie.")
        faces_of.setdefault(f.stem if f.parent == folder else f.parent.name, []).extend(faces)
    if not faces_of:
        sys.exit(f"Aucun selfie dans {folder}")
    return {name: {m: e(faces) for m, e in models.items()} for name, faces in faces_of.items()}


def compare(ref, found) -> dict:
    """Ressemblance de chaque visage d'une photo avec un volontaire : médiane sur ses références
    (une référence ratée ne compte pas), puis moyenne des modèles."""
    out = {m: np.median(ref[m] @ found[m].T, axis=0) for m in FILES}
    return {**out, "mixte": np.mean(list(out.values()), axis=0)}


def second_look(first, seeds, found, n):
    """`mixte2` : moyenne de la première ressemblance et de celle avec les visages sûrs des AUTRES photos."""
    others = [e for score, k, e in seeds if k != n]
    if not others:
        return first
    return (first + np.mean([np.mean([e[m] @ found[m].T for e in others], axis=0) for m in FILES], axis=0)) / 2


def thumb(data: bytes) -> str:
    with Image.open(io.BytesIO(data)) as img:
        img.draft("RGB", (600, 600))
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((600, 600))
        out = io.BytesIO()
        img.save(out, "WEBP", quality=70)
    return base64.b64encode(out.getvalue()).decode()


def analyse(source, album, work: Path, px=2048, max_photos=MAX_ALBUM, log=print):
    detect = Detector()
    models = {m: Embedder(m) for m in FILES}
    refs = selfies(work / "selfies", detect, models, px)
    names = list(refs)
    paths = list(source.photos(album))
    if not paths:
        sys.exit("Aucune photo dans cet album.")
    if len(paths) > max_photos:
        sys.exit(f"{len(paths)} photos : trop pour un essai (maximum {max_photos}). Choisir un seul album.")
    log(f"{len(paths)} photos, {len(names)} volontaires")
    rows, thumbs, seeds = [], [], {v: [] for v in names}
    for n, path in enumerate(paths, 1):
        row = {"path": path, "faces": 0, "ms": {}, "scores": {}}
        t = time.perf_counter()

        def lap(key):
            nonlocal t
            now = time.perf_counter()
            row["ms"][key] = round((now - t) * 1000, 1)
            t = now
        try:
            data = source.read(path)
            lap("nas")
            img = load(data, px)
            lap("ouvrir")
            faces = detect(img)
            lap("visages")
            found = {}
            for m, embed in models.items():
                if faces:
                    found[m] = embed(faces)
                lap(m)
            if faces:
                row["scores"] = {k: {} for k in SETTINGS}
                for v in names:
                    sims = compare(refs[v], found)
                    for k, s in sims.items():
                        row["scores"][k][v] = round(float(s.max()), 4)
                    row["scores"]["mixte2"][v] = row["scores"]["mixte"][v]  # précisé par la deuxième lecture
                    best = int(sims["mixte"].argmax())
                    if sims["mixte"][best] >= SURE:
                        seeds[v].append((float(sims["mixte"][best]), n, {m: found[m][best] for m in FILES}))
                        seeds[v] = sorted(seeds[v], key=lambda s: -s[0])[:MAX_SURE]
            row["faces"] = len(faces)
            thumbs.append(thumb(data))
            del data, img, faces, found
        except NasError:
            raise
        except Exception as e:  # photo abîmée : comptée, pas bloquante
            row["error"] = type(e).__name__
            thumbs.append("")
        rows.append(row)
        if n % 50 == 0:
            log(f"{n}/{len(paths)}")
    log("Deuxième lecture : " + ", ".join(f"{v} {len(seeds[v])} visage(s) sûr(s)" for v in names))
    for n, row in enumerate(rows, 1):
        if not row["faces"]:
            continue
        t = time.perf_counter()
        try:
            faces = detect(load(source.read(row["path"]), px))
        except NasError:  # NAS coupé entre-temps : les résultats de la première lecture restent
            log("Le NAS ne répond plus : `mixte2` = `mixte` pour la suite.")
            break
        found = {m: e(faces) for m, e in models.items()}
        for v in names:
            s = second_look(compare(refs[v], found)["mixte"], seeds[v], found, n)
            row["scores"]["mixte2"][v] = round(float(s.max()), 4)
        row["ms"]["relecture"] = round((time.perf_counter() - t) * 1000, 1)
        del faces, found
        if n % 50 == 0:
            log(f"{n}/{len(rows)}")
    (work / "resultats.json").write_text(json.dumps({"album": album, "px": px, "names": names, "photos": rows}))
    (work / "correction.html").write_text(page(names, thumbs))
    log("Fini. Chaque volontaire ouvre correction.html, coche ses photos et rend son fichier verite-….json.")


def page(names, thumbs) -> str:
    """Page autonome : chacun coche les photos où il se voit, sans connaître le résultat."""
    opts = "".join(f"<option>{html.escape(n)}</option>" for n in names)
    cells = "".join(f'<label><input type="checkbox" value="{i}"><img loading="lazy" src="data:image/webp;base64,{t}">'
                    f"<b>{i + 1}</b></label>" for i, t in enumerate(thumbs) if t)
    return f"""<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Où es-tu ?</title><style>
body{{font:16px system-ui;margin:0;background:#081426;color:#fff}}header{{position:sticky;top:0;background:#081426;padding:12px;z-index:1}}
main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:6px;padding:6px}}
label{{position:relative;display:block}}img{{width:100%;display:block}}input{{position:absolute;top:8px;left:8px;width:28px;height:28px}}
label:has(:checked){{outline:4px solid #4be39a}}b{{position:absolute;bottom:4px;right:8px;text-shadow:0 0 4px #000}}select,button{{font:inherit;padding:8px}}
</style><header>Je suis <select id="n"><option value="">…</option>{opts}</select>
<button id="s">Enregistrer mes réponses</button> <span id="c">0 cochée</span><br>
<small>Coche toutes les photos où tu te vois, même de loin ou de profil.</small></header><main>{cells}</main><script>
const on=()=>[...document.querySelectorAll("main input:checked")].map(x=>+x.value);
document.querySelector("main").onchange=()=>c.textContent=on().length+" cochée(s)";
s.onclick=()=>{{if(!n.value){{c.textContent="Choisis ton nom d'abord.";return}}
const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([JSON.stringify({{name:n.value,photos:on()}})]));
a.download="verite-"+n.value+".json";a.click()}};</script></html>"""


def summary(work: Path) -> str:
    res = json.loads((work / "resultats.json").read_text())
    truth = {}
    for f in sorted(work.glob("verite-*.json")):
        d = json.loads(f.read_text())
        if d["name"] in res["names"]:
            truth[d["name"]] = set(d["photos"])
    photos = [p for p in res["photos"] if "error" not in p]
    n = len(photos)
    if not n:
        sys.exit("Aucune photo lisible dans cet essai.")

    def ms(*keys):
        return sum(p["ms"].get(k, 0) for p in photos for k in keys) / n
    out = [f"# Bilan de l'essai : {res['album']}", "",
           f"{len(res['photos'])} photos, dont {len(res['photos']) - n} illisibles ; "
           f"{sum(p['faces'] for p in photos)} visages ({sum(p['faces'] for p in photos) / n:.1f} par photo) ; "
           f"image analysée en {res['px']} px.", "", "## Temps", "",
           "| Réglage | Par photo | " + " | ".join(f"{s:,} photos".replace(",", " ") for s in SIZES) + " |",
           "| --- | --- |" + " --- |" * len(SIZES)]
    for m in SETTINGS:
        used = [m] if m in FILES else [*FILES, *(["relecture"] if m == "mixte2" else [])]
        t = ms("nas", "ouvrir", "visages", *used)
        out.append(f"| {m} | {t:.0f} ms | " + " | ".join(f"{t * s / 3.6e6:.1f} h" for s in SIZES) + " |")
    out += ["", f"Détail : NAS {ms('nas'):.0f} ms, ouverture {ms('ouvrir'):.0f} ms, recherche des visages "
            f"{ms('visages'):.0f} ms.", "", "## Erreurs et oublis", ""]
    if not truth:
        return "\n".join(out + ["Pas encore de fichier `verite-….json` : corrections à rendre par les volontaires.", ""])
    missing = [v for v in res["names"] if v not in truth]
    out += [f"Corrigé par {len(truth)} volontaire(s) sur {len(res['names'])}"
            + (f" (manque : {', '.join(missing)})." if missing else "."), "",
            "Oubli = photo cochée par la personne et pas retrouvée. Erreur = photo proposée où elle n'est pas.", "",
            "| Réglage | Seuil | Photos à trouver | Trouvées | Oublis | Erreurs | Erreurs parmi les proposées |",
            "| --- | --- | --- | --- | --- | --- | --- |"]
    for m in SETTINGS:
        for th in (0.30, 0.34, 0.36, 0.38, 0.40, 0.42, 0.45, 0.50, 0.55):
            tp = fn = fp = 0
            for i, p in enumerate(res["photos"]):
                if "error" in p:
                    continue
                for v, t in truth.items():
                    hit = p["scores"].get(m, {}).get(v, -1) >= th
                    tp += hit and i in t
                    fn += (not hit) and i in t
                    fp += hit and i not in t
            out.append(f"| {m} | {th:.2f} | {tp + fn} | {tp} | {fn} ({100 * fn / max(1, tp + fn):.0f} %) | {fp} | "
                       f"{100 * fp / max(1, tp + fp):.0f} % |")
    return "\n".join(out + [""])


def wipe(work: Path):
    n = 0
    for pattern in ("selfies/*/*", "selfies/*", "resultats.json", "correction.html", "verite-*.json"):
        for f in work.glob(pattern):
            if f.is_dir():
                f.rmdir()
            else:
                f.unlink()
                n += 1
    print(f"{n} fichier(s) supprimé(s). Le bilan (sans donnée biométrique) est gardé.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dossier", type=Path, default=Path("/donnees"))
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyser")
    a.add_argument("--album", required=True)
    a.add_argument("--px", type=int, default=2048, help="côté long de l'image analysée")
    sub.add_parser("bilan")
    sub.add_parser("effacer")
    args = p.parse_args()
    if args.cmd == "analyser":
        try:
            with Nas() as nas:
                analyse(nas, args.album, args.dossier, args.px)
        except NasError as e:
            sys.exit(str(e))
    elif args.cmd == "bilan":
        text = summary(args.dossier)
        (args.dossier / "bilan.md").write_text(text)
        print(text)
    else:
        wipe(args.dossier)


if __name__ == "__main__":
    main()
