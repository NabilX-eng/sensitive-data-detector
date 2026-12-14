# Détecteur de données sensibles (regex + NER + OCR)

Moteur hybride qui **découvre, classe et anonymise les données personnelles et financières** dans des documents d'entreprise (PDF natifs ou scannés, Word, e-mails, images), puis attribue à chaque document un **score de sensibilité**, un **niveau de classification** (C0 à C3) et une **action DLP recommandée**.

Il est conçu pour les données marocaines : CIN, RIB à 24 chiffres, IBAN MA, numéros +212, et noms à particule (El, Ben, Ait…).

## Résultats

Évaluation sur un **corpus de test synthétique de 168 documents (537 entités annotées)**, jamais utilisé pendant les réglages. Les réglages ont été faits sur un corpus de développement séparé de 84 documents.

| Mesure (seuil de confiance 0,6) | Valeur |
|---|---|
| F1 global (entités) | **0,981** (précision 0,983, rappel 0,980) |
| F1 sur texte natif / sur OCR | 0,991 / 0,960 |
| Documents sensibles (C2-C3) détectés | **98 %** (rappel), précision 100 % |
| Faux positifs DLP (document public ou interne classé sensible) | **0 %** |
| Exactitude du niveau C0-C3 | 98,8 % |

| Entité | Précision | Rappel | F1 | n |
|---|---|---|---|---|
| Carte bancaire (Luhn) | 1,000 | 1,000 | 1,000 | 14 |
| IBAN (mod 97) | 1,000 | 1,000 | 1,000 | 14 |
| RIB marocain (clé mod 97) | 1,000 | 1,000 | 1,000 | 42 |
| CIN | 1,000 | 0,894 | 0,944 | 47 |
| Téléphone | 1,000 | 1,000 | 1,000 | 42 |
| E-mail | 1,000 | 0,993 | 0,996 | 140 |
| Personne (spaCy + règles) | 0,963 | 0,979 | 0,971 | 238 |

### Le compromis précision / rappel

| Seuil | Précision | Rappel | F1 | Faux positifs DLP |
|---|---|---|---|---|
| 0,3 | 0,840 | 0,987 | 0,908 | 40 % |
| 0,5 | 0,928 | 0,987 | 0,957 | 0 % |
| **0,6 (défaut)** | **0,983** | **0,980** | **0,981** | **0 %** |
| 0,8 | 0,983 | 0,965 | 0,974 | 0 % |

À 0,3, les références produit (`réf. AB123456`) et les numéros de suivi sont pris pour des CIN ou des RIB : 40 % des documents non sensibles seraient bloqués, et un outil DLP qui bloque à tort finit désactivé par les utilisateurs. Le seuil 0,6 sacrifie un peu de rappel sur les CIN écrites **sans mot-clé autour** (rappel CIN 0,894 au lieu de 0,979 à 0,5) pour éliminer ces faux positifs.

### Limites (à lire avant de citer les chiffres)

- **Le corpus est synthétique** : documents générés à partir de 12 modèles, avec des noms et numéros fictifs. Les modèles de test sont les mêmes que ceux de développement (seules les valeurs changent), donc ces scores sont **optimistes**. Sur de vrais documents, plus variés, il faut s'attendre à des résultats plus bas, surtout pour les noms et l'OCR.
- Les niveaux attendus (C0-C3) sont fixés par type de document, selon une politique que j'ai définie. Une vraie entreprise aurait sa propre politique de classification.
- Erreurs restantes observées : CIN sans contexte, deux mots de tableau pris pour un nom (« Analyste Ancienneté »), fautes d'OCR (`atias` au lieu de `atlas`), quelques noms non reconnus par spaCy.

## Architecture

```
document ──► extraction ──► détection ──────────────► score ──► niveau + action DLP
             (sdd/extract)   regex validées (patterns)   (scoring)     C0 Public      → Autoriser
             texte natif     + NER spaCy (ner)                         C1 Interne     → Journaliser
             ou OCR          + signaux de contexte                     C2 Confidentiel→ Avertir
                                     │                                 C3 Restreint   → Bloquer
                                     └──► anonymisation ([CIN], [RIB]…)
```

- **Extraction** (`sdd/extract.py`) : PDF natif avec pdfplumber ; page sans texte → rendu à 300 dpi puis OCR Tesseract (français). Images, `.docx`, `.eml`, `.txt`.
- **Regex validées** (`sdd/patterns.py`) : chaque motif est vérifié (Luhn pour les cartes, modulo 97 pour RIB et IBAN). La confiance monte si un mot-clé est proche (`CIN`, `RIB`, `Visa`…) et baisse si le contexte indique un identifiant technique (`réf.`, `commande`, `suivi`…).
- **Noms** (`sdd/ner.py`) : spaCy `fr_core_news_md`, plus trois règles ajoutées après analyse des erreurs : rattacher les particules (« Adil El | Amrani »), couper aux séparations de mise en page, et détecter les noms annoncés par une étiquette (« Salarié : … »).
- **Score** (`sdd/scoring.py`) : poids par type d'entité (rendements décroissants), signaux de contexte (santé, salaire, mot de passe, mention « confidentiel »), et bonus quand une identité est associée à une donnée financière ou de santé.

## Utilisation

```bash
pip install -r requirements.txt
python -m spacy download fr_core_news_md
# Tesseract avec le français : apt install tesseract-ocr tesseract-ocr-fra

# Analyser un dossier
python -m sdd.cli mes_documents/ --out rapport.csv --json rapport.json

# Tableau de bord
streamlit run app.py

# Reproduire l'évaluation
python scripts/generate_corpus.py --split dev  --n 84  --seed 1
python scripts/generate_corpus.py --split test --n 168 --seed 2
python scripts/evaluate.py --split test

# Tests unitaires
python -m pytest tests
```

`results/` contient les métriques complètes (`metrics_test.json`), la liste des erreurs (`erreurs_test.json`) et un exemple de rapport.

## Pistes d'amélioration

- Évaluer sur de vrais documents anonymisés, plus variés que les 12 modèles.
- Ajouter un classifieur par embeddings ou un LLM local pour les cas ambigus (CIN sans contexte, documents de santé sans mot-clé).
- Exporter les règles au format d'un outil DLP du marché (dictionnaires, expressions régulières, seuils).
- Ajouter un RAG sur la politique de sécurité interne pour expliquer chaque décision de classification.
