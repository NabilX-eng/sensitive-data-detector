"""Tableau de bord Streamlit : déposer des documents, voir leur niveau de
sensibilité, les entités détectées et la version anonymisée.

    streamlit run app.py
"""

import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from sdd.pipeline import DEFAULT_THRESHOLD, analyze_file

st.set_page_config(page_title="Détecteur de données sensibles", layout="wide")
st.title("Détecteur de données sensibles")
st.caption("Regex validées + NER spaCy + OCR Tesseract → score de sensibilité et action DLP")

with st.sidebar:
    seuil = st.slider("Seuil de confiance", 0.3, 0.9, DEFAULT_THRESHOLD, 0.05,
                      help="Plus haut : moins de faux positifs, mais plus d'oublis.")
    use_ner = st.checkbox("Détection des noms (spaCy)", value=True)

files = st.file_uploader("Documents (PDF, DOCX, EML, TXT, images)", accept_multiple_files=True,
                         type=["pdf", "docx", "eml", "txt", "png", "jpg", "jpeg"])

COULEURS = {"C0": "🟢", "C1": "🔵", "C2": "🟠", "C3": "🔴"}

if files:
    resultats = []
    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            path = Path(tmp) / f.name
            path.write_bytes(f.getvalue())
            r = analyze_file(path, seuil, use_ner)
            r["nom"] = f.name
            resultats.append(r)

    resume = pd.DataFrame([{
        "Fichier": r["nom"],
        "Niveau": f"{COULEURS[r['niveau']]} {r['niveau']} {r['libelle']}",
        "Score": r["score"],
        "Action DLP": r["action_dlp"],
        "Extraction": r["methode_extraction"],
        "Entités": ", ".join(f"{k}×{v}" for k, v in r["compte_entites"].items()),
    } for r in resultats]).sort_values("Score", ascending=False)

    c1, c2, c3 = st.columns(3)
    c1.metric("Documents analysés", len(resultats))
    c2.metric("À bloquer (C3)", sum(r["niveau"] == "C3" for r in resultats))
    c3.metric("Entités détectées", sum(len(r["entites"]) for r in resultats))
    st.dataframe(resume, use_container_width=True, hide_index=True)

    choix = st.selectbox("Détail d'un document", [r["nom"] for r in resultats])
    r = next(x for x in resultats if x["nom"] == choix)
    st.subheader(f"{COULEURS[r['niveau']]} {r['niveau']} {r['libelle']} — score {r['score']}")
    st.write(f"**Action recommandée :** {r['action_dlp']}")
    if r["signaux"]:
        st.write("**Signaux de contexte :** " + ", ".join(f"{k} ({v})" for k, v in r["signaux"].items()))
    if r["entites"]:
        st.dataframe(pd.DataFrame(r["entites"])[["type", "value", "confidence", "source"]],
                     use_container_width=True, hide_index=True)
    g, d = st.columns(2)
    g.text_area("Texte extrait", r["texte"], height=320)
    d.text_area("Texte anonymisé", r["texte_anonymise"], height=320)
else:
    st.info("Déposez un ou plusieurs documents pour lancer l'analyse.")
