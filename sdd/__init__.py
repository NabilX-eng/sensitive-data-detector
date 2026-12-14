"""Sensitive Data Detector : découverte et classification de données sensibles.

Pipeline : extraction multi-format (texte natif ou OCR) -> détecteurs regex
validés par checksum -> NER spaCy -> score de sensibilité -> niveau de
classification et action DLP recommandée.
"""

from .pipeline import analyze_file, analyze_text

__all__ = ["analyze_file", "analyze_text"]
__version__ = "0.1.0"
