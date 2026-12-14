"""Ligne de commande : analyse un fichier ou un dossier et écrit un rapport.

    python -m sdd.cli chemin/vers/dossier --out rapport.csv --json rapport.json
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .extract import IMAGE_EXT, TEXT_EXT
from .pipeline import DEFAULT_THRESHOLD, analyze_file

SUPPORTED = TEXT_EXT | IMAGE_EXT | {".pdf", ".eml", ".docx"}


def iter_files(target: Path):
    if target.is_file():
        yield target
    else:
        yield from sorted(p for p in target.rglob("*") if p.suffix.lower() in SUPPORTED)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Détecteur de données sensibles")
    ap.add_argument("cible", type=Path, help="fichier ou dossier à analyser")
    ap.add_argument("--out", type=Path, default=Path("rapport.csv"))
    ap.add_argument("--json", type=Path, help="rapport détaillé (entités + texte anonymisé)")
    ap.add_argument("--seuil", type=float, default=DEFAULT_THRESHOLD,
                    help="confiance minimale d'une détection (défaut 0.6)")
    ap.add_argument("--sans-ner", action="store_true", help="désactive spaCy")
    args = ap.parse_args(argv)

    results = []
    for path in iter_files(args.cible):
        r = analyze_file(path, args.seuil, not args.sans_ner)
        r.pop("texte", None)
        results.append(r)
        print(f"{r['niveau']}  {r['score']:5.1f}  {path.name}  {r['compte_entites']}")

    with args.out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["fichier", "niveau", "libelle", "score", "action_dlp", "methode", "entites"])
        for r in results:
            w.writerow([r["fichier"], r["niveau"], r["libelle"], r["score"], r["action_dlp"],
                        r["methode_extraction"], json.dumps(r["compte_entites"], ensure_ascii=False)])
    if args.json:
        args.json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{len(results)} fichier(s) analysé(s) -> {args.out}")


if __name__ == "__main__":
    main()
