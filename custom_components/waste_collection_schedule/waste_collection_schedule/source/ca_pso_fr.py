import re
import unicodedata
from datetime import date
from io import BytesIO

import requests
from pdfminer.high_level import extract_pages, extract_text
from pdfminer.layout import LTChar, LTRect, LTTextLine
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]

TITLE = "Communauté d'Agglomération du Pays de Saint-Omer"
URL = "https://www.ca-pso.fr/quotidien/dechets/calendrier-2027/"
DESCRIPTION = "Source for ca-pso.fr ,  france."
YEAR_URL = {2027: "/wp-content/uploads/2026/11/CAL_2027-"}
TEST_CASES = {
    "CAMPAGNE-LES-W_WARDRECQUES": {"city": "CAMPAGNE-LES-W_WARDRECQUES", "year": 2027},
}
ICON_MAP = {
    "RECYCLING": Icons.RECYCLING,
    "GENERAL_WASTE": Icons.GENERAL_WASTE,
}
MOIS = {
    "JANVIER": 1,
    "FEVRIER": 2,
    "MARS": 3,
    "AVRIL": 4,
    "MAI": 5,
    "JUIN": 6,
    "JUILLET": 7,
    "AOUT": 8,
    "SEPTEMBRE": 9,
    "OCTOBRE": 10,
    "NOVEMBRE": 11,
    "DECEMBRE": 12,
}

# Couleurs identifiées dans le PDF (espace CMYK)
COULEURS = {(1.0, 0.918, 0.122): "RECYCLING", (0.58, 0.0, 0.87, 0.0): "GENERAL_WASTE"}


def normaliser(texte):
    texte = unicodedata.normalize("NFD", texte.upper())
    return "".join(c for c in texte if unicodedata.category(c) != "Mn").strip()


def parcourir(objet, rectangles, caracteres, lignes):
    for element in objet:
        if isinstance(element, LTRect):
            rectangles.append(element)

        elif isinstance(element, LTChar):
            caracteres.append(element)

        elif isinstance(element, LTTextLine):
            lignes.append(element)

        if hasattr(element, "__iter__") and not isinstance(element, (str, bytes)):
            parcourir(element, rectangles, caracteres, lignes)


def extraire(pdf):
    texte = extract_text(pdf)

    match = re.search(r"CALENDRIER\s+DE\s+COLLECTE\s+(\d{4})", texte, re.I)

    if not match:
        raise ValueError("Année introuvable")

    annee = int(match.group(1))
    collectes = []

    for page in extract_pages(pdf):
        rectangles, caracteres, lignes = [], [], []

        parcourir(page, rectangles, caracteres, lignes)

        # Repérage des mois
        mois_positions = []

        for ligne in lignes:
            nom = normaliser(ligne.get_text())

            if nom in MOIS:
                mois_positions.append(
                    {"mois": MOIS[nom], "x": (ligne.x0 + ligne.x1) / 2, "y": ligne.y0}
                )

        # Analyse des rectangles colorés
        for rect in rectangles:
            if not rect.fill or rect.non_stroking_color is None:
                continue

            couleur = tuple(round(v, 3) for v in rect.non_stroking_color)

            if couleur not in COULEURS:
                continue

            # Recherche du numéro dans le rectangle
            chars = [
                c
                for c in caracteres
                if rect.x0 - 1 <= (c.x0 + c.x1) / 2 <= rect.x1 + 1
                and rect.y0 - 1 <= (c.y0 + c.y1) / 2 <= rect.y1 + 1
                and c.get_text().strip().isdigit()
            ]

            numero = "".join(
                c.get_text().strip() for c in sorted(chars, key=lambda c: c.x0)
            )

            if not re.fullmatch(r"\d{1,2}", numero):
                continue

            jour = int(numero)

            # Recherche du mois correspondant au rectangle
            candidats = [
                m
                for m in mois_positions
                if abs(m["x"] - (rect.x0 + rect.x1) / 2) < 100 and m["y"] >= rect.y1
            ]

            if not candidats:
                continue

            mois = min(candidats, key=lambda m: m["y"] - rect.y1)["mois"]

            try:
                date_collecte = date(annee, mois, jour)
            except ValueError:
                continue

            collectes.append(
                Collection(
                    date=date_collecte,
                    t=COULEURS[couleur],
                    icon=ICON_MAP.get(COULEURS[couleur]),
                )
            )

    return collectes


class Source:
    def __init__(self, city):
        self._city = str(city)
        self._year = year

    def fetch(self):
        r = requests.get(URL)
        CITYHREF=  re.compile(f'<a href="([^"]*)" .*>{self._city}<\\/a>')
        match = CITYHREF.search(r.text)
        PDF_Url= match.group(1) if match else None
        if PDF_Url  is None:
            raise ValueError(f"PDF URL not found for city: {self._city}")
        r = requests.get(PDF_Url)
        r.raise_for_status()
        pdf_memory_file = BytesIO()
        pdf_memory_file.write(r.content)
        return extraire(pdf_memory_file)
