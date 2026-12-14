"""Score de sensibilité (0-100), taxonomie et action DLP recommandée."""

from __future__ import annotations

import math
from collections import Counter

from .patterns import Finding

# Poids d'une première occurrence ; les suivantes comptent de façon décroissante.
ENTITY_WEIGHTS = {
    "CARTE_BANCAIRE": 45,
    "IBAN": 40,
    "RIB": 40,
    "CIN": 35,
    "TELEPHONE": 15,
    "PERSONNE": 8,
    "EMAIL": 6,
}
SIGNAL_WEIGHTS = {"SECRET": 60, "SANTE": 35, "FINANCE": 20, "MENTION_CONFIDENTIEL": 15}

# Une identité associée à une donnée financière ou de santé est plus grave
# que la somme des deux : bonus de combinaison.
IDENTITY = {"PERSONNE", "CIN"}
COMBO_BONUS = 20

LEVELS = [  # (seuil minimal, code, libellé, action DLP)
    (70, "C3", "Restreint", "Bloquer l'envoi externe et alerter l'équipe sécurité"),
    (40, "C2", "Confidentiel", "Avertir l'utilisateur et journaliser"),
    (15, "C1", "Interne", "Autoriser en interne, journaliser les envois externes"),
    (0, "C0", "Public", "Autoriser"),
]


def score_document(findings: list[Finding], signals: dict[str, int]) -> dict:
    counts = Counter(f.type for f in findings)
    raw = 0.0
    for t, n in counts.items():
        raw += ENTITY_WEIGHTS.get(t, 5) * (1 + math.log(n))
    for s, n in signals.items():
        raw += SIGNAL_WEIGHTS.get(s, 10) * (1 + 0.3 * math.log(n))

    has_identity = bool(IDENTITY & counts.keys())
    has_financial = bool({"RIB", "IBAN", "CARTE_BANCAIRE"} & counts.keys()) or "FINANCE" in signals
    has_health = "SANTE" in signals
    if has_identity and (has_financial or has_health):
        raw += COMBO_BONUS

    score = round(min(100.0, raw), 1)
    for threshold, code, label, action in LEVELS:
        if score >= threshold:
            return {"score": score, "niveau": code, "libelle": label, "action_dlp": action,
                    "compte_entites": dict(counts), "signaux": signals}
    raise AssertionError("unreachable")
