"""Évalue le détecteur sur un corpus annoté.

Mesures :
  - par type d'entité : précision, rappel, F1 (comparaison des valeurs normalisées) ;
  - par mode d'extraction : texte natif vs OCR ;
  - par seuil de confiance : compromis précision / rappel ;
  - au niveau document : exactitude du niveau C0-C3, et détection des documents
    sensibles (C2-C3), avec le taux de faux positifs côté DLP.

    python scripts/evaluate.py --split test
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sdd.extract import extract_text  # noqa: E402
from sdd.ner import clean_person  # noqa: E402
from sdd.patterns import find_keyword_signals  # noqa: E402
from sdd.pipeline import detect  # noqa: E402
from sdd.scoring import score_document  # noqa: E402

THRESHOLDS = [0.3, 0.5, 0.6, 0.8]
DEFAULT = 0.6
TYPES = ["CARTE_BANCAIRE", "IBAN", "RIB", "CIN", "TELEPHONE", "EMAIL", "PERSONNE"]
SENSITIVE = {"C2", "C3"}


def norm(t: str, v: str) -> str:
    if t in {"RIB", "CARTE_BANCAIRE"}:
        return re.sub(r"\D", "", v)
    if t == "TELEPHONE":
        d = re.sub(r"\D", "", v)
        return d[-9:]  # +212 6xx et 06xx désignent le même numéro
    if t in {"IBAN", "CIN"}:
        return re.sub(r"\s", "", v).upper()
    if t == "EMAIL":
        return v.lower()
    return clean_person(v).lower()


def person_match(pred: str, gold: str) -> bool:
    if pred == gold:
        return True
    short, long_ = sorted([pred, gold], key=len)
    return short in long_ and len(short) / len(long_) >= 0.6


def match(t, preds: set, golds: set):
    """Renvoie (vrais positifs, faux positifs, faux négatifs) pour un type, un document."""
    if t != "PERSONNE":
        tp = len(preds & golds)
        return tp, len(preds - golds), len(golds - preds)
    used, tp = set(), 0
    for g in golds:
        hit = next((p for p in preds if p not in used and person_match(p, g)), None)
        if hit:
            used.add(hit)
            tp += 1
    return tp, len(preds - used), len(golds) - tp


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return round(p, 3), round(r, 3), round(f, 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="test")
    ap.add_argument("--data", type=Path, default=Path("data"))
    ap.add_argument("--out", type=Path, default=Path("results"))
    args = ap.parse_args()

    folder = args.data / args.split
    manifest = json.loads((folder / "verite_terrain.json").read_text(encoding="utf-8"))
    args.out.mkdir(exist_ok=True)

    # Extraction et détection une seule fois (seuil 0), puis filtrage par seuil
    docs = []
    for i, d in enumerate(manifest, 1):
        ext = extract_text(folder / d["fichier"])
        findings = detect(ext.text, threshold=0.0)
        docs.append((d, ext, findings, find_keyword_signals(ext.text)))
        print(f"\r{i}/{len(manifest)} documents traités", end="", flush=True)
    print()

    report = {"split": args.split, "documents": len(docs),
              "entites_attendues": sum(len(d["entites"]) for d, *_ in docs)}
    sweep, errors = {}, []
    for th in THRESHOLDS:
        counts = defaultdict(lambda: [0, 0, 0])
        by_method = defaultdict(lambda: [0, 0, 0])
        lvl_true, lvl_pred = [], []
        for d, ext, findings, signals in docs:
            kept = [f for f in findings if f.confidence >= th]
            method = "ocr" if ext.method != "texte" else "texte"
            for t in TYPES:
                preds = {norm(t, f.value) for f in kept if f.type == t}
                golds = {norm(t, e["valeur"]) for e in d["entites"] if e["type"] == t}
                tp, fp, fn = match(t, preds, golds)
                for k, v in enumerate((tp, fp, fn)):
                    counts[t][k] += v
                    by_method[method][k] += v
                if th == DEFAULT and (fp or fn):
                    errors.append({"fichier": d["fichier"], "type": t, "faux_positifs": fp,
                                   "faux_negatifs": fn, "predit": sorted(preds),
                                   "attendu": sorted(golds)})
            lvl_true.append(d["niveau_attendu"])
            lvl_pred.append(score_document(kept, signals)["niveau"])

        tot = [sum(c[k] for c in counts.values()) for k in range(3)]
        entry = {"global": dict(zip(("precision", "rappel", "f1"), prf(*tot))),
                 "vp_fp_fn": tot,
                 "par_type": {t: dict(zip(("precision", "rappel", "f1"), prf(*counts[t])),
                                      support=counts[t][0] + counts[t][2]) for t in TYPES},
                 "par_extraction": {m: dict(zip(("precision", "rappel", "f1"), prf(*c)))
                                    for m, c in by_method.items()}}
        acc = sum(a == b for a, b in zip(lvl_true, lvl_pred)) / len(lvl_true)
        s_tp = sum(a in SENSITIVE and b in SENSITIVE for a, b in zip(lvl_true, lvl_pred))
        s_fp = sum(a not in SENSITIVE and b in SENSITIVE for a, b in zip(lvl_true, lvl_pred))
        s_fn = sum(a in SENSITIVE and b not in SENSITIVE for a, b in zip(lvl_true, lvl_pred))
        neg = sum(a not in SENSITIVE for a in lvl_true)
        p, r, f = prf(s_tp, s_fp, s_fn)
        entry["documents"] = {
            "exactitude_niveau": round(acc, 3),
            "sensibles_precision": p, "sensibles_rappel": r, "sensibles_f1": f,
            "taux_faux_positifs_dlp": round(s_fp / neg, 3) if neg else 0.0,
            "matrice_confusion": {f"{a}->{b}": n for (a, b), n in
                                  sorted(Counter(zip(lvl_true, lvl_pred)).items())},
        }
        sweep[str(th)] = entry

    report["seuils"] = sweep
    (args.out / f"metrics_{args.split}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.out / f"erreurs_{args.split}.json").write_text(
        json.dumps(errors, ensure_ascii=False, indent=2), encoding="utf-8")

    m = sweep[str(DEFAULT)]
    print(f"\n=== {args.split} : {len(docs)} documents, {report['entites_attendues']} entités ===")
    print(f"Seuil {DEFAULT} - global : {m['global']}")
    for t, v in m["par_type"].items():
        print(f"  {t:15s} P={v['precision']:.3f}  R={v['rappel']:.3f}  F1={v['f1']:.3f}  (n={v['support']})")
    print(f"  Par extraction : {m['par_extraction']}")
    print(f"  Documents : {m['documents']}")
    print("\nCompromis selon le seuil :")
    for th, v in sweep.items():
        print(f"  seuil {th}: P={v['global']['precision']:.3f} R={v['global']['rappel']:.3f} "
              f"F1={v['global']['f1']:.3f} | FP DLP={v['documents']['taux_faux_positifs_dlp']:.3f}")


if __name__ == "__main__":
    main()
