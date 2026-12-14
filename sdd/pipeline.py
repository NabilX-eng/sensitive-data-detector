"""Assemblage : extraction -> détection -> score -> anonymisation."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from .extract import extract_text
from .ner import find_persons
from .patterns import Finding, find_keyword_signals, find_regex_entities
from .scoring import score_document

DEFAULT_THRESHOLD = 0.6


def detect(text: str, threshold: float = DEFAULT_THRESHOLD, use_ner: bool = True) -> list[Finding]:
    regex_findings = find_regex_entities(text)
    findings = list(regex_findings)
    if use_ner:
        findings += find_persons(text, regex_findings)
    return sorted((f for f in findings if f.confidence >= threshold), key=lambda f: f.start)


def anonymize(text: str, findings: list[Finding]) -> str:
    """Remplace chaque entité par une balise de son type, en partant de la fin."""
    out = text
    for f in sorted(findings, key=lambda f: f.start, reverse=True):
        out = out[: f.start] + f"[{f.type}]" + out[f.end:]
    return out


def analyze_text(text: str, threshold: float = DEFAULT_THRESHOLD, use_ner: bool = True) -> dict:
    findings = detect(text, threshold, use_ner)
    result = score_document(findings, find_keyword_signals(text))
    result["entites"] = [asdict(f) for f in findings]
    result["texte_anonymise"] = anonymize(text, findings)
    return result


def analyze_file(path: str | Path, threshold: float = DEFAULT_THRESHOLD, use_ner: bool = True) -> dict:
    ext = extract_text(path)
    result = analyze_text(ext.text, threshold, use_ner)
    result["fichier"] = str(path)
    result["methode_extraction"] = ext.method
    result["texte"] = ext.text
    return result
