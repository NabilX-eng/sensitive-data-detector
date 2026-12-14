"""Reconnaissance des personnes : spaCy + règles adaptées aux noms marocains."""

from __future__ import annotations

import re
import warnings
from functools import lru_cache

from .patterns import Finding

MODEL = "fr_core_news_md"
CIVILITES = re.compile(
    r"^(?:(?:m\.|mr\.?|mme\.?|mlle\.?|monsieur|madame|mademoiselle|dr\.?|pr\.?)(?:\s*/\s*)?\s*)+",
    re.IGNORECASE)
SALUTATIONS = re.compile(r"^(?:bonjour|bonsoir|salut|cher|chère|hello)\s+", re.IGNORECASE)
# Particules des noms marocains que spaCy coupe souvent : "Adil El | Amrani"
PARTICULES = {"el", "ben", "ait", "aït", "ibn", "bou", "ould", "al"}
STOP_PER = {"objet", "cordialement", "bonjour", "madame", "monsieur", "signature",
            "direction", "service", "fiche", "contrat", "attestation", "client"}
# Personnes annoncées par une étiquette ("Salarié : Prénom Nom")
LABEL_RE = re.compile(
    r"(?:salarié|salariée|patient|patiente|contact[\w ]{0,15}|participants?)\s*:\s*"
    r"((?:[A-ZÉÈ][a-zéèëïî]+(?:[ -](?:El|Ben|Ait|Ibn|Bou))?[ -]){1,3}[A-ZÉÈ][a-zéèëïî]+)",
    re.IGNORECASE)
NAME_RE = re.compile(r"[A-ZÉÈ][a-zéèëïî]+")


@lru_cache(maxsize=1)
def get_nlp():
    """Charge spaCy si possible. Sinon (installation bloquée, modèle absent),
    on continue avec les seules règles : moins de noms trouvés, mais pas de plantage."""
    try:
        import spacy
        return spacy.load(MODEL, disable=["lemmatizer"])
    except Exception as exc:  # ImportError, DLL bloquée, OSError modèle manquant...
        warnings.warn(f"spaCy indisponible ({exc.__class__.__name__}) : "
                      "détection des noms par règles uniquement.", stacklevel=2)
        return None


def clean_person(name: str) -> str:
    name = SALUTATIONS.sub("", CIVILITES.sub("", name.strip()))
    name = CIVILITES.sub("", name)
    return re.sub(r"\s+", " ", name).strip(" ,.;:-")


def _extend_particle(text: str, start: int, end: int) -> int:
    """Si l'entité finit par une particule (El, Ben...), rattache le mot suivant."""
    last = text[start:end].split()[-1].lower() if text[start:end].split() else ""
    if last in PARTICULES:
        m = NAME_RE.match(text, end + 1) if end < len(text) and text[end] == " " else None
        if m:
            return m.end()
    return end


def _candidates(text: str):
    nlp = get_nlp()
    if nlp is not None:
        for ent in nlp(text).ents:
            if ent.label_ == "PER":
                yield ent.start_char, ent.end_char, "ner"
    for m in LABEL_RE.finditer(text):
        yield m.start(1), m.end(1), "regle"


def find_persons(text: str, taken: list[Finding]) -> list[Finding]:
    out: list[Finding] = []
    for start, end, src in _candidates(text):
        end = _extend_particle(text, start, end)
        raw = text[start:end]
        # Un écart de mise en page (2 espaces ou plus, retour ligne) sépare deux champs :
        # on ne garde que le premier segment.
        seg = re.split(r"\s{2,}|\n", raw)[0]
        end = start + len(seg)
        if any(not (end <= t.start or start >= t.end) for t in taken):
            continue
        name = clean_person(seg)
        tokens = name.split()
        if not tokens or name.lower() in STOP_PER or any(c.isdigit() for c in name):
            continue
        if not all(t[0].isupper() for t in tokens):
            continue
        conf = (0.8 if src == "ner" else 0.75) if len(tokens) >= 2 else 0.5
        # Les doublons (même nom détecté deux fois au même endroit) sont fusionnés
        if any(not (end <= f.start or start >= f.end) for f in out):
            continue
        out.append(Finding("PERSONNE", name, start, end, conf, source=src))
    return out
