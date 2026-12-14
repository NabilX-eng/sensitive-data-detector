"""Détecteurs à base de regex, renforcés par des validations.

Une regex seule produit beaucoup de faux positifs (références de commande,
numéros de suivi...). Chaque détecteur combine donc :
  1. un motif large,
  2. une validation (checksum Luhn, modulo 97, longueur),
  3. un indice de contexte (mots-clés proches) qui module la confiance.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Finding:
    type: str
    value: str
    start: int
    end: int
    confidence: float
    source: str = "regex"
    meta: dict = field(default_factory=dict)


def digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def luhn_ok(number: str) -> bool:
    total, parity = 0, len(number) % 2
    for i, ch in enumerate(number):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def rib_ma_ok(rib: str) -> bool:
    """RIB marocain : 24 chiffres = banque(3) + ville(3) + compte(16) + clé(2).
    La clé vaut 97 - (banque+ville+compte x 100) mod 97, ce qui revient à
    exiger que le nombre complet soit divisible par 97."""
    return len(rib) == 24 and int(rib) % 97 == 0


def iban_ok(iban: str) -> bool:
    iban = iban.replace(" ", "").upper()
    rearranged = iban[4:] + iban[:4]
    as_digits = "".join(str(int(c, 36)) for c in rearranged)
    return int(as_digits) % 97 == 1


def _context(text: str, start: int, end: int, before: int = 45, after: int = 15) -> str:
    return text[max(0, start - before): min(len(text), end + after)].lower()


# --- Motifs -----------------------------------------------------------------
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?<![\d+])(?:\+212|00212|0)\s?[5-7](?:[\s.-]?\d){8}(?!\d)")
IBAN_RE = re.compile(r"\bMA\d{2}(?: ?\d){24}(?!\d)")
RIB_RE = re.compile(r"(?<![\d])(?:\d ?){23}\d(?!\d)")
CARD_RE = re.compile(r"(?<![\d])(?:\d[ -]?){12,18}\d(?![\d])")
CIN_RE = re.compile(r"\b[A-Z]{1,2}\s?\d{5,6}\b")

CIN_CONTEXT = ("cin", "cnie", "c.i.n", "carte nationale", "pièce d'identité",
               "piece d'identite", "carte d'identité", "n° d'identité")
CARD_CONTEXT = ("carte", "visa", "mastercard", "cb ", "paiement")
RIB_CONTEXT = ("rib", "relevé d'identité", "compte", "virement", "bancaire")
# Contexte qui signale un identifiant technique, pas une donnée personnelle
NEG_CONTEXT = ("suivi", "colis", "commande", "réf", "ref.", "référence", "lot n", "n° de série",
               "ticket", "facture n", "article", "sku", "tracking")


def _negative(text: str, start: int, end: int) -> bool:
    return any(k in _context(text, start, end, before=30, after=0) for k in NEG_CONTEXT)


def find_regex_entities(text: str) -> list[Finding]:
    found: list[Finding] = []

    for m in EMAIL_RE.finditer(text):
        found.append(Finding("EMAIL", m.group(), m.start(), m.end(), 0.95))

    for m in IBAN_RE.finditer(text):
        if iban_ok(m.group()):
            found.append(Finding("IBAN", m.group(), m.start(), m.end(), 0.99))

    for m in RIB_RE.finditer(text):
        num = digits(m.group())
        if rib_ma_ok(num):
            ctx = any(k in _context(text, m.start(), m.end()) for k in RIB_CONTEXT)
            conf = 0.99 if ctx else (0.4 if _negative(text, m.start(), m.end()) else 0.9)
            found.append(Finding("RIB", m.group(), m.start(), m.end(), conf))

    for m in CARD_RE.finditer(text):
        num = digits(m.group())
        if 13 <= len(num) <= 19 and luhn_ok(num):
            ctx = any(k in _context(text, m.start(), m.end()) for k in CARD_CONTEXT)
            conf = 0.97 if ctx else (0.35 if _negative(text, m.start(), m.end()) else 0.75)
            found.append(Finding("CARTE_BANCAIRE", m.group(), m.start(), m.end(), conf))

    for m in PHONE_RE.finditer(text):
        found.append(Finding("TELEPHONE", m.group(), m.start(), m.end(), 0.9))

    for m in CIN_RE.finditer(text):
        ctx = any(k in _context(text, m.start(), m.end()) for k in CIN_CONTEXT)
        # Sans contexte, "AB123456" peut être une référence produit : confiance basse.
        conf = 0.95 if ctx else (0.3 if _negative(text, m.start(), m.end()) else 0.55)
        found.append(Finding("CIN", m.group(), m.start(), m.end(), conf))

    return resolve_overlaps(found)


PRIORITY = {"IBAN": 6, "RIB": 5, "CARTE_BANCAIRE": 4, "EMAIL": 3, "CIN": 2, "TELEPHONE": 1}


def resolve_overlaps(findings: list[Finding]) -> list[Finding]:
    """Quand deux détections se chevauchent, garde la plus spécifique."""
    ordered = sorted(findings, key=lambda f: (-PRIORITY.get(f.type, 0), -(f.end - f.start)))
    kept: list[Finding] = []
    for f in ordered:
        if all(f.end <= k.start or f.start >= k.end for k in kept):
            kept.append(f)
    return sorted(kept, key=lambda f: f.start)


# --- Signaux de contexte (pas des entités, mais ils pèsent dans le score) ---
KEYWORD_SIGNALS = {
    "SANTE": ("diagnostic", "maladie", "arrêt de travail", "ordonnance", "pathologie",
              "certificat médical", "traitement médical", "hospitalisation"),
    "FINANCE": ("salaire", "net à payer", "solde", "rémunération", "prime annuelle",
                "découvert", "montant du prêt"),
    "SECRET": ("mot de passe", "password", "identifiants de connexion", "code d'accès"),
    "MENTION_CONFIDENTIEL": ("confidentiel", "strictement personnel", "diffusion restreinte"),
}


def find_keyword_signals(text: str) -> dict[str, int]:
    low = text.lower()
    out = {}
    for cat, words in KEYWORD_SIGNALS.items():
        n = sum(low.count(w) for w in words)
        if n:
            out[cat] = n
    return out
