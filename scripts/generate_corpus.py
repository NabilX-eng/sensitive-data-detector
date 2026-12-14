"""Génère un corpus SYNTHÉTIQUE annoté (aucune donnée réelle).

Chaque document est produit à partir d'un modèle (contrat, fiche de paie,
e-mail...), avec :
  - la liste exacte des entités sensibles qu'il contient (vérité terrain),
  - un niveau de classification attendu (C0 à C3), fixé par type de document,
  - des PIÈGES : références produit, numéros de suivi, numéros de commande
    qui ressemblent à des CIN, RIB ou cartes mais n'en sont pas.

Les documents sont rendus dans plusieurs formats : .txt, .docx, .eml,
PDF natif, image scannée (.png) et PDF scanné, pour tester l'OCR.

    python scripts/generate_corpus.py --split dev --n 80 --seed 1
    python scripts/generate_corpus.py --split test --n 160 --seed 2
"""

from __future__ import annotations

import argparse
import json
import random
from email.message import EmailMessage
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

PRENOMS = ["Youssef", "Salma", "Karim", "Imane", "Omar", "Khadija", "Mehdi", "Fatima Zahra",
           "Hamza", "Nadia", "Anas", "Sara", "Reda", "Meryem", "Ayoub", "Hiba", "Othmane",
           "Asmae", "Ilyas", "Ghita", "Mohamed", "Zineb", "Adil", "Loubna", "Soufiane", "Houda"]
NOMS = ["Benali", "El Idrissi", "Alaoui", "Bennani", "Tazi", "Chraibi", "El Amrani", "Berrada",
        "Ouazzani", "Lahlou", "Kettani", "Benjelloun", "Sqalli", "El Fassi", "Naciri", "Haddad",
        "Bouzidi", "Rami", "Mansouri", "Zerouali", "Amrani", "Squalli", "Filali", "Tahiri"]
VILLES = ["Casablanca", "Rabat", "Marrakech", "Tanger", "Fès", "Agadir", "Oujda", "Kénitra"]
SOCIETES = ["Atlas Distribution SARL", "Maghreb Logistique SA", "Nova Conseil", "Sahara Tech",
            "Oasis Services", "Medina Digital", "Riad Industries", "Cap Sud Télécom"]
BANQUES = [("007", "Banque Atlas"), ("011", "Banque du Maghreb"), ("022", "Crédit du Sud"),
           ("145", "Banque des Remparts"), ("230", "Banque des Oasis")]
DIAGNOSTICS = ["lombalgie aiguë", "entorse de la cheville", "bronchite", "hypertension artérielle",
               "fracture du poignet", "gastro-entérite"]


class Gen:
    def __init__(self, rng: random.Random):
        self.r = rng

    def personne(self):
        return f"{self.r.choice(PRENOMS)} {self.r.choice(NOMS)}"

    def email_de(self, nom, domaine=None):
        p = nom.lower().replace(" ", "").replace("é", "e").replace("è", "e").replace("ï", "i")
        prenom, *rest = nom.lower().split(" ", 1)
        local = f"{prenom.replace(' ', '')}.{rest[0].replace(' ', '')}" if rest else p
        local = local.replace("é", "e").replace("è", "e")
        domaine = domaine or self.r.choice(["gmail.com", "outlook.fr", "yahoo.fr", "menara.ma"])
        return f"{local}@{domaine}"

    def telephone(self):
        n = f"{self.r.choice('67')}{self.r.randint(0, 99999999):08d}"
        fmt = self.r.choice(["+212 {0} {1}{2} {3}{4} {5}{6} {7}{8}", "0{0}{1}{2}{3}{4}{5}{6}{7}{8}",
                             "0{0}.{1}{2}.{3}{4}.{5}{6}.{7}{8}", "+212{0}{1}{2}{3}{4}{5}{6}{7}{8}"])
        return fmt.format(*n)

    def cin(self):
        lettres = "".join(self.r.choice("ABCDEFGHJKLMNPRSTUWXZ") for _ in range(self.r.choice([1, 2])))
        return f"{lettres}{self.r.randint(10000, 999999):d}"

    def rib(self, code_banque=None):
        base = (code_banque or self.r.choice(BANQUES)[0]) + f"{self.r.randint(100, 999)}" \
               + f"{self.r.randint(0, 10**16 - 1):016d}"
        cle = 97 - (int(base + "00") % 97)
        full = base + f"{cle:02d}"
        return f"{full[:3]} {full[3:6]} {full[6:22]} {full[22:]}", full

    def iban_depuis_rib(self, rib_digits):
        check = 98 - (int(rib_digits + "2210" + "00") % 97)  # M=22, A=10
        iban = f"MA{check:02d}{rib_digits}"
        return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))

    def carte(self):
        prefix = self.r.choice(["4", "51", "53", "55"])
        body = prefix + "".join(str(self.r.randint(0, 9)) for _ in range(15 - len(prefix)))
        # chiffre de contrôle Luhn
        for d in range(10):
            cand = body + str(d)
            tot = sum((int(c) * 2 - 9 if int(c) * 2 > 9 else int(c) * 2) if i % 2 == 0 else int(c)
                      for i, c in enumerate(cand))
            if tot % 10 == 0:
                return " ".join(cand[i:i + 4] for i in range(0, 16, 4))
        raise AssertionError

    # --- pièges : ressemblent à des données sensibles, n'en sont pas ---
    def piege_reference(self):
        return f"{''.join(self.r.choice('ABCDEFGHKLMNPRSTXZ') for _ in range(2))}{self.r.randint(100000, 999999)}"

    def piege_suivi(self):
        return "".join(str(self.r.randint(0, 9)) for _ in range(24))

    def piege_commande(self):
        return "".join(str(self.r.randint(0, 9)) for _ in range(16))

    def montant(self, a, b):
        return f"{self.r.randint(a, b):,}".replace(",", " ")


# --- Modèles de documents -------------------------------------------------
# Chaque modèle renvoie (texte, entités, niveau attendu, est_email)

def contrat_travail(g: Gen):
    emp, drh = g.personne(), g.personne()
    soc, ville = g.r.choice(SOCIETES), g.r.choice(VILLES)
    cin, tel = g.cin(), g.telephone()
    rib_fmt, _ = g.rib()
    mail = g.email_de(emp)
    t = f"""CONFIDENTIEL
CONTRAT DE TRAVAIL À DURÉE INDÉTERMINÉE

Entre la société {soc}, sise à {ville}, représentée par M. {drh}, Directeur des Ressources Humaines,
et Mme/M. {emp}, titulaire de la CIN n° {cin}, demeurant à {g.r.choice(VILLES)}.

Article 1 - Fonction : le salarié est engagé en qualité de chargé de projet.
Article 2 - Rémunération : le salaire mensuel brut est fixé à {g.montant(9000, 30000)} MAD.
Le salaire sera versé par virement sur le compte bancaire RIB : {rib_fmt}.
Article 3 - Coordonnées du salarié : téléphone {tel}, e-mail {mail}.

Fait à {ville}, en deux exemplaires.
Signature : {emp}                         Pour la société : {drh}
"""
    ents = [("PERSONNE", emp), ("PERSONNE", drh), ("CIN", cin), ("RIB", rib_fmt),
            ("TELEPHONE", tel), ("EMAIL", mail)]
    return t, ents, "C3", False


def fiche_paie(g: Gen):
    emp = g.personne()
    soc = g.r.choice(SOCIETES)
    cin = g.cin()
    rib_fmt, _ = g.rib()
    net = g.montant(6000, 25000)
    t = f"""{soc} - BULLETIN DE PAIE - Période : {g.r.choice(['janvier', 'mars', 'juin', 'octobre'])} 2026

Salarié : {emp}
N° CIN : {cin}          Matricule : MAT-{g.r.randint(100, 999)}
Emploi : Analyste          Ancienneté : {g.r.randint(1, 12)} ans

Salaire de base ............ {g.montant(8000, 30000)} MAD
Prime d'ancienneté ......... {g.montant(300, 2000)} MAD
CNSS / AMO ................. -{g.montant(300, 900)} MAD
IR ......................... -{g.montant(500, 4000)} MAD
NET À PAYER ................ {net} MAD

Paiement par virement - RIB : {rib_fmt}
"""
    return t, [("PERSONNE", emp), ("CIN", cin), ("RIB", rib_fmt)], "C3", False


def attestation_bancaire(g: Gen):
    client, conseiller = g.personne(), g.personne()
    code, banque = g.r.choice(BANQUES)
    rib_fmt, rib_digits = g.rib(code)
    iban = g.iban_depuis_rib(rib_digits)
    cin = g.cin()
    t = f"""{banque.upper()}
ATTESTATION DE RELEVÉ D'IDENTITÉ BANCAIRE

Nous soussignés, {banque}, attestons que {client}, titulaire de la carte nationale
d'identité n° {cin}, est titulaire du compte suivant dans nos livres :

RIB  : {rib_fmt}
IBAN : {iban}
Agence : {g.r.choice(VILLES)} Centre

Cette attestation est délivrée à la demande de l'intéressé(e) pour servir et valoir ce que de droit.
Le conseiller clientèle, {conseiller}
"""
    ents = [("PERSONNE", client), ("PERSONNE", conseiller), ("CIN", cin), ("RIB", rib_fmt),
            ("IBAN", iban)]
    return t, ents, "C3", False


def certificat_medical(g: Gen):
    medecin, patient = g.personne(), g.personne()
    jours = g.r.randint(2, 21)
    t = f"""Cabinet médical - Dr {medecin}
{g.r.choice(VILLES)}, le {g.r.randint(1, 28)}/{g.r.randint(1, 12)}/2026

CERTIFICAT MÉDICAL

Je soussigné, Dr {medecin}, certifie avoir examiné ce jour {patient}.
Diagnostic : {g.r.choice(DIAGNOSTICS)}.
L'état de santé du patient nécessite un arrêt de travail de {jours} jours.

Certificat remis en main propre à l'intéressé(e) pour faire valoir ce que de droit.
"""
    return t, [("PERSONNE", medecin), ("PERSONNE", patient)], "C3", False


def email_rh(g: Gen):
    a, b, cand = g.personne(), g.personne(), g.personne()
    ma, mb = g.email_de(a, "nova-conseil.ma"), g.email_de(b, "nova-conseil.ma")
    tel = g.telephone()
    cin = g.cin()
    ents = [("PERSONNE", a), ("PERSONNE", cand), ("EMAIL", ma), ("EMAIL", mb),
            ("TELEPHONE", tel)]
    # Cas difficile : une CIN donnée sans mot-clé explicite autour
    if g.r.random() < 0.5:
        ligne_id = f"Pour son dossier d'embauche, voici son numéro : {cin}."
        ents.append(("CIN", cin))
    else:
        ligne_id = "Son dossier d'embauche est complet."
    t = f"""De : {ma}
À : {mb}
Objet : Arrivée de {cand} lundi prochain

Bonjour {b.split()[0]},

{cand} rejoint l'équipe lundi. {ligne_id}
Tu peux le/la joindre au {tel} pour organiser son accueil.

Cordialement,
{a}
"""
    return t, ents, "C2", True


def email_identifiants(g: Gen):
    admin, user = g.personne(), g.personne()
    ma, mu = g.email_de(admin, "medina-digital.ma"), g.email_de(user, "medina-digital.ma")
    t = f"""De : {ma}
À : {mu}
Objet : Vos accès au serveur de production

Bonjour {user},

Voici vos identifiants de connexion au portail interne :
Utilisateur : {user.split()[0].lower()}.{g.r.randint(10, 99)}
Mot de passe : {''.join(g.r.choice('AbCdEfGh23456789!#') for _ in range(12))}

Merci de le changer dès la première connexion.
{admin}
"""
    return t, [("PERSONNE", admin), ("PERSONNE", user), ("EMAIL", ma), ("EMAIL", mu)], "C3", True


def email_logistique(g: Gen):
    a, b = g.personne(), g.personne()
    ma, mb = g.email_de(a, "maghreb-logistique.ma"), g.email_de(b, "atlas-distribution.ma")
    t = f"""De : {ma}
À : {mb}
Objet : Expédition de la commande

Bonjour,

La commande n° {g.piege_commande()} a été expédiée ce matin.
Numéro de suivi colis : {g.piege_suivi()}
Article concerné : réf. {g.piege_reference()}, quantité {g.r.randint(2, 50)}.
Livraison prévue à {g.r.choice(VILLES)} sous 48 h.

Bien à vous,
{a}
"""
    return t, [("PERSONNE", a), ("EMAIL", ma), ("EMAIL", mb)], "C1", True


def compte_rendu(g: Gen):
    p = [g.personne() for _ in range(3)]
    t = f"""COMPTE RENDU DE RÉUNION - Projet migration du CRM
Participants : {p[0]}, {p[1]}, {p[2]}

1. Avancement : la phase de recette est terminée à {g.r.randint(60, 95)} %.
2. Risques : le connecteur de facturation (ticket INC-{g.r.randint(1000, 9999)}) reste instable.
3. Décisions : {p[0]} pilotera la bascule ; {p[1]} prépare la note de communication.

Prochaine réunion dans deux semaines.
"""
    return t, [("PERSONNE", x) for x in p], "C1", False


def communique_presse(g: Gen):
    soc, ville = g.r.choice(SOCIETES), g.r.choice(VILLES)
    contact = f"presse@{soc.split()[0].lower()}.ma"
    t = f"""COMMUNIQUÉ DE PRESSE - {ville}

{soc} annonce l'ouverture d'un nouveau centre de services à {ville}, qui créera
{g.r.randint(50, 400)} emplois d'ici 2028. L'investissement s'élève à {g.r.randint(20, 300)} millions de dirhams.
Le nouveau site accueillera des équipes data, cloud et support client.

Contact presse : {contact}
"""
    return t, [("EMAIL", contact)], "C0", False


def facture(g: Gen):
    contact = g.personne()
    soc_a, soc_b = g.r.sample(SOCIETES, 2)
    mail = g.email_de(contact, soc_a.split()[0].lower() + ".ma")
    tel = g.telephone()
    t = f"""FACTURE N° F-2026-{g.r.randint(1000, 9999)}
Fournisseur : {soc_a}        Client : {soc_b}

Article réf. {g.piege_reference()}  - Licence logicielle annuelle ....... {g.montant(5000, 90000)} MAD
Article réf. {g.piege_reference()}  - Maintenance ....................... {g.montant(1000, 20000)} MAD
N° de commande client : {g.piege_commande()}

Contact facturation : {contact} - {mail} - {tel}
Paiement à 30 jours.
"""
    return t, [("PERSONNE", contact), ("EMAIL", mail), ("TELEPHONE", tel)], "C1", False


def note_technique(g: Gen):
    t = f"""NOTE TECHNIQUE - Mise à jour du parc serveurs

Les serveurs du lot n° {g.piege_reference()} passent en version {g.r.randint(2, 9)}.{g.r.randint(0, 20)}.
Numéro de série du contrôleur : {g.piege_commande()}.
Le ticket de suivi {g.piege_suivi()} regroupe les incidents de la migration.
Fenêtre de maintenance : samedi de 22 h à 2 h. Aucune action n'est requise des utilisateurs.
"""
    return t, [], "C0", False


def paiement_carte(g: Gen):
    client = g.personne()
    carte = g.carte()
    mail = g.email_de(client)
    t = f"""Confirmation de réservation - Hôtel {g.r.choice(['Atlas', 'Palmeraie', 'Océan'])}

Client : {client}
E-mail : {mail}
Garantie de la réservation par carte Visa n° {carte}, expiration {g.r.randint(1, 12):02d}/{g.r.randint(27, 31)}.
Séjour du {g.r.randint(1, 20)} au {g.r.randint(21, 28)} décembre 2026, {g.r.randint(1, 4)} personne(s).
"""
    return t, [("PERSONNE", client), ("EMAIL", mail), ("CARTE_BANCAIRE", carte)], "C3", False


TEMPLATES = [contrat_travail, fiche_paie, attestation_bancaire, certificat_medical, email_rh,
             email_identifiants, email_logistique, compte_rendu, communique_presse, facture,
             note_technique, paiement_carte]


# --- Rendus ------------------------------------------------------------------

def render_image(text: str, rng: random.Random) -> Image.Image:
    font = ImageFont.truetype(FONT, 24)
    lines = text.splitlines()
    W, H = 1500, 120 + 36 * len(lines)
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        d.text((60, 60 + 36 * i), line, fill=rng.randint(0, 50), font=font)
    # Imperfections de scan : légère rotation, flou, bruit
    img = img.rotate(rng.uniform(-1.2, 1.2), expand=True, fillcolor=255)
    img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 0.9)))
    noise = Image.effect_noise(img.size, rng.uniform(8, 20))
    img = Image.blend(img, noise, 0.08)
    return img


def render_pdf(text: str, path: Path):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    if "DejaVu" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("DejaVu", FONT))
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("DejaVu", 9)
    y = A4[1] - 50
    for line in text.splitlines():
        c.drawString(40, y, line)
        y -= 13
    c.save()


def render_docx(text: str, path: Path):
    import docx

    d = docx.Document()
    for line in text.splitlines():
        d.add_paragraph(line)
    d.save(str(path))


def render_eml(text: str, path: Path):
    head, _, body = text.partition("\n\n")
    hdr = dict(line.split(" : ", 1) for line in head.splitlines() if " : " in line)
    msg = EmailMessage()
    msg["From"] = hdr.get("De", "")
    msg["To"] = hdr.get("À", "")
    msg["Subject"] = hdr.get("Objet", "")
    msg.set_content(body)
    path.write_bytes(bytes(msg))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True)
    ap.add_argument("--n", type=int, default=80)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, default=Path("data"))
    args = ap.parse_args()

    rng = random.Random(args.seed)
    g = Gen(rng)
    out = args.out / args.split
    out.mkdir(parents=True, exist_ok=True)
    manifest = []
    for i in range(args.n):
        tpl = TEMPLATES[i % len(TEMPLATES)]
        text, ents, level, is_mail = tpl(g)
        if is_mail:
            fmt = rng.choices(["eml", "png"], weights=[0.7, 0.3])[0]
        else:
            fmt = rng.choice(["txt", "docx", "pdf", "png", "pdf_scan"])
        name = f"{i:03d}_{tpl.__name__}"
        if fmt == "txt":
            path = out / f"{name}.txt"
            path.write_text(text, encoding="utf-8")
        elif fmt == "docx":
            path = out / f"{name}.docx"
            render_docx(text, path)
        elif fmt == "eml":
            path = out / f"{name}.eml"
            render_eml(text, path)
        elif fmt == "pdf":
            path = out / f"{name}.pdf"
            render_pdf(text, path)
        elif fmt == "png":
            path = out / f"{name}.png"
            render_image(text, rng).save(path)
        else:  # PDF scanné : une image dans un PDF, sans couche texte
            path = out / f"{name}.pdf"
            render_image(text, rng).convert("RGB").save(path, "PDF", resolution=150)
        manifest.append({"fichier": path.name, "modele": tpl.__name__, "format": fmt,
                         "niveau_attendu": level,
                         "entites": [{"type": t, "valeur": v} for t, v in ents]})
    (out / "verite_terrain.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                             encoding="utf-8")
    print(f"{len(manifest)} documents -> {out}")


if __name__ == "__main__":
    main()
