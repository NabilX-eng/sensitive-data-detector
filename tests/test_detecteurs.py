import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sdd.patterns import find_regex_entities, iban_ok, luhn_ok, rib_ma_ok  # noqa: E402
from sdd.pipeline import analyze_text  # noqa: E402


def types(text, seuil=0.6):
    return sorted(f.type for f in find_regex_entities(text) if f.confidence >= seuil)


def test_luhn():
    assert luhn_ok("4111111111111111")
    assert not luhn_ok("4111111111111112")


def test_rib_marocain():
    base = "011780" + "0000123456789012"
    rib = base + f"{97 - int(base + '00') % 97:02d}"
    assert rib_ma_ok(rib)
    assert not rib_ma_ok(rib[:-1] + str((int(rib[-1]) + 1) % 10))


def test_iban():
    rib = "011780" + "0000123456789012"
    rib += f"{97 - int(rib + '00') % 97:02d}"
    cle = 98 - int(rib + "2210" + "00") % 97  # M=22, A=10
    iban = f"MA{cle:02d}{rib}"
    assert iban_ok(iban)
    assert not iban_ok(iban[:-1] + str((int(iban[-1]) + 1) % 10))


def test_cin_avec_et_sans_contexte():
    assert types("titulaire de la CIN BK345678") == ["CIN"]
    assert types("Article réf. BK345678") == []          # piège : référence produit
    assert types("le modèle BK345678 est livré") == []    # pas de contexte : confiance basse


def test_telephone_formats():
    for tel in ("+212 6 61 23 45 67", "0661234567", "06.61.23.45.67"):
        assert types(f"Tél : {tel}") == ["TELEPHONE"]


def test_carte_en_contexte_commande_ignoree():
    assert types("Carte Visa 4111 1111 1111 1111") == ["CARTE_BANCAIRE"]
    assert types("N° de commande 4111111111111111") == []


def test_document_public_reste_public():
    r = analyze_text("Fenêtre de maintenance samedi de 22 h à 2 h. Aucune action requise.")
    assert r["niveau"] == "C0"


def test_anonymisation():
    r = analyze_text("Mot de passe envoyé à salma.idrissi@gmail.com, CIN BK345678.")
    assert "salma.idrissi" not in r["texte_anonymise"]
    assert "[EMAIL]" in r["texte_anonymise"] and "[CIN]" in r["texte_anonymise"]
    assert r["niveau"] == "C3"
