#!/usr/bin/env python3
import json
import re
import time
import uuid
from collections import Counter, OrderedDict
from datetime import date, datetime
from typing import TYPE_CHECKING
from urllib.parse import unquote_plus

import requests
from bs4 import BeautifulSoup, Tag

from ..exceptions import SourceArgumentRequired
from ..parsers import Parser
from ..retrievers import RetrieverFunc

if TYPE_CHECKING:
    from ..base_source import BaseSource

# --------------------------------------------------------------------------- #
# Pipeline components (BaseSource architecture)
#
# "Apps by Abfall+" is a live-discovery platform: there is no static registry of
# regions. Each app walks a server-side wizard (init for a token, then a
# Bundesland -> Landkreis -> Kommune -> (Bezirk) -> Straße -> (Hausnummer)
# cascade), selects every waste type, validates, and finally downloads a
# struktur.xml.zip holding the categories and pickup dates.
#
# That stateful acquisition belongs to the platform, so it lives here:
#
#     retrieve = AppAbfallplusRetriever()
#     parse    = AppAbfallplusParser()
#
# AppAbfallplusRetriever runs the whole wizard on the shared session, stashes
# the AppAbfallplusDe client on the source (the parser needs the subtitle hints
# it gathered while walking), and returns the raw struktur response.
# AppAbfallplusParser interprets that XML into (category, date) records; the
# source then maps each German category name onto a canonical WasteType via the
# shared multilingual vocabulary. ``discover_choices`` replays the same cascade
# to enumerate one level's options for the config flow
# (config_params.cascading_select).
# --------------------------------------------------------------------------- #

# Discovery seed: the AbfallPlus app ids known to use this platform. Used by the
# offline ``generate_supported_services`` tooling, not at runtime.
SUPPORTED_APPS = [
    "abfallH.ucom.de",
    "de.abfallplus.abfallappv",
    "de.abfallplus.abfallappver",
    "de.abfallplus.abfallappwt",
    "de.abfallplus.abfalllkrw",
    "de.abfallplus.bodenseekreis",
    "de.abfallplus.gfaabfallinfo",
    "de.abfallplus.sbazv",
    "de.abfallplus.tbrapp",
    "de.abfallwecker",
    "de.ahrweiler.meinawb",
    "de.albagroup.app",
    "de.biberach.abfallapp",
    "de.cmcitymedia.hokwaste",
    "de.cmcitymedia.shawaste",
    "de.data_at_work.aws",
    "de.drekopf.abfallplaner",
    "de.edg.abfallapp",
    "de.gimik.apps.muellwecker_neuwied",
    "de.idcontor.abfalllu",
    "de.idcontor.abfallwbd",
    "de.k4systems.abfallapp",
    "de.k4systems.abfallappbb",
    "de.k4systems.abfallappbh",
    "de.k4systems.abfallappbk",
    "de.k4systems.abfallappclp",
    "de.k4systems.abfallappcux",
    "de.k4systems.abfallappes",
    "de.k4systems.abfallappfds",
    "de.k4systems.abfallappfuerth",
    "de.k4systems.abfallappgap",
    "de.k4systems.abfallappgib",
    "de.k4systems.abfallappik",
    "de.k4systems.abfallappka",
    "de.k4systems.abfallappla",
    "de.k4systems.abfallapploe",
    "de.k4systems.abfallappmetz",
    "de.k4systems.abfallappmil",
    "de.k4systems.abfallappmol",
    "de.k4systems.abfallappmyk",
    "de.k4systems.abfallappnf",
    "de.k4systems.abfallappno",
    "de.k4systems.abfallappoal",
    "de.k4systems.abfallappog",
    "de.k4systems.abfallappol",
    "de.k4systems.abfallapprv",
    "de.k4systems.abfallappsig",
    "de.k4systems.abfallappts",
    "de.k4systems.abfallappvivo",
    "de.k4systems.abfallappvorue",
    "de.k4systems.abfallappwug",
    "de.k4systems.abfallappzak",
    "de.k4systems.abfallhr",
    "de.k4systems.abfallinfoapp",
    "de.k4systems.abfallinfocw",
    "de.k4systems.abfallkreisrt",
    "de.k4systems.abfalllkbt",
    "de.k4systems.abfalllkbz",
    "de.k4systems.abfalllkswp",
    "de.k4systems.abfallmsp",
    "de.k4systems.abfallsbk",
    "de.k4systems.abfallscout",
    "de.k4systems.abfallslk",
    "de.k4systems.abfallwelt",
    "de.k4systems.abfallzak",
    "de.k4systems.aevapp",
    "de.k4systems.asf",
    "de.k4systems.asoapp",
    "de.k4systems.athosmobil",
    "de.k4systems.avea",
    "de.k4systems.avlserviceplus",
    "de.k4systems.awa",
    "de.k4systems.awbemsland",
    "de.k4systems.awbgp",
    "de.k4systems.awbrastatt",
    "de.k4systems.awgbassum",
    "de.k4systems.awistasta",
    "de.k4systems.awrplus",
    "de.k4systems.awvapp",
    "de.k4systems.bawnapp",
    "de.k4systems.bonnorange",
    "de.k4systems.egst",
    "de.k4systems.hebhagen",
    "de.k4systems.kufiapp",
    "de.k4systems.landshutlk",
    "de.k4systems.leipziglk",
    "de.k4systems.lkemmendingen",
    "de.k4systems.lkgoettingen",
    "de.k4systems.lkgr",
    "de.k4systems.lkmabfallplus",
    "de.k4systems.lkruelzen",
    "de.k4systems.llabfallapp",
    "de.k4systems.meinawblm",
    "de.k4systems.muellalarm",
    "de.k4systems.neustadtaisch",
    "de.k4systems.regioentsorgung",
    "de.k4systems.teamorange",
    "de.k4systems.udb",
    "de.k4systems.unterallgaeu",
    "de.k4systems.wabapp",
    "de.k4systems.willkommen",
    "de.k4systems.wuerzburg",
    "de.k4systems.zakb",
    "de.k4systems.zawdw",
    "de.remondis.rheinland",
    "de.ucom.abfallavr",
    "de.ucom.abfallebe",
    "de.zawsr",
]

# The provider registry for the source's listings. Each app id maps to the
# region name(s) it serves (collected offline by ``generate_supported_services``
# and curated here). The source turns these into discoverable Region listings.
SUPPORTED_SERVICES = {
    "abfallH.ucom.de": ["Kreis Heilbronn"],
    "de.abfallplus.abfallappv": ["Vogtlandkreis"],
    "de.abfallplus.abfallappver": ["Kreis Verden"],
    "de.abfallplus.abfallappwt": ["Kreis Waldshut"],
    "de.abfallplus.abfalllkrw": ["Kreis Rottweil"],
    "de.abfallplus.bodenseekreis": ["Bodenseekreis"],
    "de.abfallplus.gfaabfallinfo": ["Kreis Lüneburg"],
    "de.abfallplus.sbazv": ["Südbrandenburg"],
    "de.abfallplus.tbrapp": ["Reutlingen"],
    "de.abfallwecker": ["Tuttlingen", "Prignitz", "Osterode am Harz", "Nordsachsen"],
    "de.ahrweiler.meinawb": ["Kreis Ahrweiler"],
    "de.albagroup.app": [
        "Berlin",
        "Braunschweig",
        "Havelland",
        "Oberhavel",
        "Ostprignitz-Ruppin",
        "Tübingen",
    ],
    "de.biberach.abfallapp": ["Kreis Biberach"],
    "de.cmcitymedia.hokwaste": ["Hohenlohekreis"],
    "de.cmcitymedia.shawaste": ["Kreis Schwäbisch-Hall"],
    "de.data_at_work.aws": ["Kreis Schaumburg"],
    "de.drekopf.abfallplaner": ["Hamminkeln"],
    "de.edg.abfallapp": ["Dortmund"],
    "de.gimik.apps.muellwecker_neuwied": ["Kreis Neuwied"],
    "de.idcontor.abfalllu": ["Ludwigshafen"],
    "de.idcontor.abfallwbd": ["Duisburg"],
    "de.k4systems.abfallapp": ["Kreis Augsburg"],
    "de.k4systems.abfallappbb": ["Landkreis Böblingen"],
    "de.k4systems.abfallappbh": ["Kreis Breisgau-Hochschwarzwald"],
    "de.k4systems.abfallappbk": ["Bad Kissingen"],
    "de.k4systems.abfallappclp": ["Kreis Cloppenburg"],
    "de.k4systems.abfallappcux": ["Kreis Cuxhaven"],
    "de.k4systems.abfallappes": ["Landkreis Esslingen"],
    "de.k4systems.abfallappfds": ["Kreis Freudenstadt"],
    "de.k4systems.abfallappfuerth": ["Kreis Fürth"],
    "de.k4systems.abfallappgap": ["Kreis Garmisch-Partenkirchen"],
    "de.k4systems.abfallappgib": ["Kreis Wesermarsch"],
    "de.k4systems.abfallappik": ["Ilm-Kreis"],
    "de.k4systems.abfallappka": ["Kreis Karlsruhe"],
    "de.k4systems.abfallappla": ["Landshut"],
    "de.k4systems.abfallapploe": ["Kreis Lörrach"],
    "de.k4systems.abfallappmetz": ["Metzingen"],
    "de.k4systems.abfallappmil": ["Kreis Miltenberg"],
    "de.k4systems.abfallappmol": ["Kreis Märkisch-Oderland"],
    "de.k4systems.abfallappmyk": ["Kreis Mayen-Koblenz"],
    "de.k4systems.abfallappnf": ["Kreis Nordfriesland"],
    "de.k4systems.abfallappno": ["Neckar-Odenwald-Kreis"],
    "de.k4systems.abfallappoal": ["Kreis Ostallgäu"],
    "de.k4systems.abfallappog": ["Ortenaukreis"],
    "de.k4systems.abfallappol": ["Oldenburg"],
    "de.k4systems.abfallapprv": ["Kreis Ravensburg"],
    "de.k4systems.abfallappsig": ["Kreis Sigmaringen"],
    "de.k4systems.abfallappts": ["Kreis Traunstein"],
    "de.k4systems.abfallappvivo": ["Kreis Miesbach"],
    "de.k4systems.abfallappvorue": ["Kreis Vorpommern-Rügen"],
    "de.k4systems.abfallappwug": ["Kreis Weißenburg-Gunzenhausen"],
    "de.k4systems.abfallappzak": ["ZAK Kempten"],
    "de.k4systems.abfallhr": ["ALF Lahn-Fulda"],
    "de.k4systems.abfallinfoapp": [
        "Bad Münstereifel",
        "Dahlem",
        "Hellenthal",
        "Kall",
        "Mechernich",
        "Schleiden",
        "Weilerswist",
        "Zülpich",
    ],
    "de.k4systems.abfallinfocw": ["Kreis Calw"],
    "de.k4systems.abfallkreisrt": ["Kreis Reutlingen"],
    "de.k4systems.abfalllkbt": ["Kreis Bayreuth"],
    "de.k4systems.abfalllkbz": ["Kreis Bautzen"],
    "de.k4systems.abfalllkswp": ["Kreis Südwestpfalz"],
    "de.k4systems.abfallmsp": ["Landkreis Main-Spessart"],
    "de.k4systems.abfallsbk": ["Schwarzwald-Baar-Kreis"],
    "de.k4systems.abfallscout": ["Kreis Bad Kissingen"],
    "de.k4systems.abfallslk": ["Salzlandkreis"],
    "de.k4systems.abfallwelt": ["Kreis Kitzingen"],
    "de.k4systems.abfallzak": ["Zollernalbkreis"],
    "de.k4systems.aevapp": ["Schwarze Elster"],
    "de.k4systems.asf": ["Freiburg im Breisgau"],
    "de.k4systems.asoapp": ["Kreis Osterholz"],
    "de.k4systems.athosmobil": ["ATHOS GmbH"],
    "de.k4systems.avea": ["Leverkusen"],
    "de.k4systems.avlserviceplus": ["Kreis Ludwigsburg"],
    "de.k4systems.awa": ["Augsburg"],
    "de.k4systems.awbemsland": ["Kreis Emsland"],
    "de.k4systems.awbgp": ["Kreis Göppingen"],
    "de.k4systems.awbrastatt": ["Kreis Rastatt"],
    "de.k4systems.awgbassum": ["Kreis Diepholz"],
    "de.k4systems.awistasta": ["Kreis Starnberg"],
    "de.k4systems.awrplus": ["Kreis Rotenburg (Wümme)"],
    "de.k4systems.awvapp": ["Kreis Vechta"],
    "de.k4systems.bawnapp": ["Kreis Nienburg / Weser"],
    "de.k4systems.bonnorange": ["Bonn"],
    "de.k4systems.egst": ["Kreis Steinfurt"],
    "de.k4systems.hebhagen": ["Hagen"],
    "de.k4systems.kufiapp": ["Landkreis Wunsiedel im Fichtelgebirge"],
    "de.k4systems.landshutlk": ["Kreis Landshut"],
    "de.k4systems.leipziglk": ["Landkreis Leipzig"],
    "de.k4systems.lkemmendingen": ["Kreis Emmendingen"],
    "de.k4systems.lkgoettingen": ["Kreis Göttingen"],
    "de.k4systems.lkgr": ["Landkreis Görlitz"],
    "de.k4systems.lkmabfallplus": ["München Landkreis"],
    "de.k4systems.lkruelzen": ["Kreis Uelzen"],
    "de.k4systems.llabfallapp": ["Kreis Landsberg am Lech"],
    "de.k4systems.meinawblm": ["Kreis Limburg-Weilburg"],
    "de.k4systems.muellalarm": [
        "Aldenhoven",
        "Alpen",
        "Bad Münstereifel",
        "Bedburg-Hau",
        "Blankenheim",
        "Brüggen",
        "Dahlem",
        "Emmerich am Rhein",
        "Erkelenz",
        "Euskirchen",
        "Gangelt",
        "Geldern",
        "Goch",
        "Grevenbroich",
        "Heinsberg",
        "Hellenthal",
        "Hückelhoven",
        "Issum",
        "Jüchen",
        "Kaarst",
        "Kalkar",
        "Kall",
        "Kempen",
        "Kerken",
        "Kerpen",
        "Kevelaer",
        "Korschenbroich",
        "Krefeld",
        "Mechernich",
        "Meerbusch",
        "Merzenich",
        "Nettersheim",
        "Neukirchen-Vluyn",
        "Rees",
        "Rheurdt",
        "Rommerskirchen",
        "Schleiden",
        "Selfkant",
        "Sonsbeck",
        "Straelen",
        "Uedem",
        "Viersen",
        "Voerde",
        "Weeze",
        "Wegberg",
        "Weilerswist",
        "Xanten",
        "Zülpich",
        "Übach-Palenberg",
    ],
    "de.k4systems.neustadtaisch": ["Kreis Neustadt/Aisch-Bad Windsheim"],
    "de.k4systems.regioentsorgung": [
        "Alsdorf",
        "Baesweiler",
        "Eschweiler",
        "Heimbach",
        "Herzogenrath",
        "Inden",
        "Langerwehe",
        "Linnich",
        "Monschau",
        "Nideggen",
        "Niederzier",
        "Nörvenich",
        "Roetgen",
        "Simmerath",
        "Stolberg",
        "Vettweiß",
        "Würselen",
    ],
    "de.k4systems.teamorange": ["Kreis Würzburg"],
    "de.k4systems.udb": ["Burgenland (Landkreis)"],
    "de.k4systems.unterallgaeu": ["Kreis Unterallgäu"],
    "de.k4systems.wabapp": ["Westerwaldkreis"],
    # "de.k4systems.willkommen": [], # requires login so does not work anymore
    "de.k4systems.wuerzburg": ["Würzburg"],
    "de.k4systems.zakb": ["Kreis Bergstraße"],
    "de.k4systems.zawdw": ["AWG Donau-Wald"],
    "de.remondis.rheinland": [
        "Albaching",
        "Amerang",
        "Attendorn",
        "Babensham",
        "Bad Aibling",
        "Bad Feilnbach",
        "Bergheim",
        "Brannenburg",
        "Bruckmühl",
        "Drolshagen",
        "Edling",
        "Eiselfing",
        "Erftstadt",
        "Eslohe",
        "Feldkirchen-Westerham",
        "Finnentrop",
        "Flintsbach",
        "Frasdorf",
        "Freudenberg",
        "Griesstätt",
        "Großkarolinenfeld",
        "Halfing",
        "Herscheid",
        "Höslwang",
        "Kiefersfelden",
        "Kirchhundem",
        "Kolbermoor",
        "Kreuztal",
        "Lennestadt",
        "Neubeuern",
        "Neuenrade",
        "Nußdorf",
        "Oberaudorf",
        "Odenthal",
        "Olpe",
        "Pfaffing",
        "Prutting",
        "Pulheim",
        "Ramerberg",
        "Raubling",
        "Riedering",
        "Rohrdorf",
        "Rosenheim",
        "Rott",
        "Samerberg",
        "Schechen",
        "Schmallenberg",
        "Schonstett",
        "Soyen",
        "Stephanskirchen",
        "Sundern",
        "Söchtenau",
        "Tuntenhausen",
        "Vogtareuth",
        "Wasserburg",
        "Wenden",
        "Wesseling",
        "Wilnsdorf",
    ],
    "de.ucom.abfallavr": ["Rhein-Neckar-Kreis"],
    "de.ucom.abfallebe": ["Essen"],
    "de.zawsr": ["ZAW-SR"],
}

MAP_APP_USERAGENTS = {
    "abfallH.ucom.de": "Landkreis HN",
    "abfallMA.ucom.de": "Abfall-Ma",
    "de.ahrweiler.meinawb": "Abfall App",
    "de.abfallwecker": "ABFALL+",
    "de.abfallplus.ahe": "AHE",
    "de.albagroup.app": "Abfuhrtermine",
    "de.biberach.abfallapp": "Abfall App",
    "de.cmcitymedia.hokwaste": "Abfallinfo HOK",
    "de.data_at_work.aws": "aws Schaumburg",
    "de.drekopf.abfallplaner": "Abfallplaner",
    "de.edg.abfallapp": "Abfall App",
    "de.gimik.apps.muellwecker_neuwied": "Müllwecker",
    "de.idcontor.abfalllu": "Abfall LU",
    "de.idcontor.abfallwbd": "WBD App",
    "de.k4systems.abfallappart": "ART App",
    "de.k4systems.abfallappbb": "Abfall-App",
    "de.k4systems.abfallappbh": "Abfall App",
    "de.k4systems.abfallappbk": "AbfallApp BK",
    "de.k4systems.abfallappclp": "Abfall App CLP",
    "de.k4systems.abfallappcux": "Abfall LK Cux",
    "de.k4systems.abfallappes": "Abfall-App",
    "de.k4systems.abfallappfds": "Abfall App FDS",
    "de.k4systems.abfallappfuerth": "Abfall-App",
    "de.k4systems.abfallappgap": "Abfall App",
    "de.k4systems.abfallappgib": "Abfall App",
    "de.k4systems.abfallappik": "AbfallApp IK",
    "de.k4systems.abfallappka": "Abfall App KA",
    "de.k4systems.abfallappla": "Abfall App",
    "de.k4systems.abfallapploe": "Abfall-App",
    "de.k4systems.abfallappmetz": "Abfall App",
    "de.k4systems.abfallappmil": "AbfallApp MIL",
    "de.k4systems.abfallappmol": "AbfallApp MOL",
    "de.k4systems.abfallappmyk": "AbfallApp Myk",
    "de.k4systems.abfallappnf": "Abfall-AppNF",
    "de.k4systems.abfallappno": "Abfall-App",
    "de.k4systems.abfallappoal": "Ostallgäu",
    "de.k4systems.abfallappog": "Ortenaukreis",
    "de.k4systems.abfallappol": "Abfall App OL",
    "de.k4systems.abfallapp": "AbfallApp",
    "de.k4systems.abfallapprv": "Abfall App RV",
    "de.k4systems.abfallappsig": "AbfallSIG",
    "de.k4systems.abfallappts": "AbfallApp TS",
    "de.k4systems.abfallappvivo": "Abfall App",
    "de.k4systems.abfallappvorue": "Abfall App",
    "de.k4systems.abfallappwug": "AbfallApp WUG",
    "de.k4systems.abfallappzak": "Abfall App",
    "de.k4systems.abfallhr": "Abfall HR",
    "de.k4systems.abfallinfoapp": "Abfallinfoapp",
    "de.k4systems.abfallinfocw": "AbfallinfoCW",
    "de.k4systems.abfallkreisrt": "AbfallKreisRT",
    "de.k4systems.abfalllkbt": "Abfall LK BT",
    "de.k4systems.abfalllkbz": "Abfall LK BZ",
    "de.k4systems.abfalllkswp": "Abfall LKSWP",
    "de.k4systems.abfallmsp": "Abfall MSP",
    "de.k4systems.abfallsbk": "Abfall SBK",
    "de.k4systems.abfallscout": "Abfall-Scout",
    "de.k4systems.abfallslk": "Abfall SLK",
    "de.k4systems.abfallwelt": "abfallwelt",
    "de.k4systems.abfallzak": "Abfall ZAK",
    "de.k4systems.aevapp": "AEV-App",
    "de.k4systems.asf": "ASF",
    "de.k4systems.asoapp": "ASO-App",
    "de.k4systems.athosmobil": "ATHOS mobil",
    "de.k4systems.avea": "AVEA-App",
    "de.k4systems.avlserviceplus": "AVL Service+",
    "de.k4systems.awa": "Abfallplaner",
    "de.k4systems.awbemsland": "AWB Emsland",
    "de.k4systems.awbgp": "AWB-GP",
    "de.k4systems.awbrastatt": "AWB Rastatt",
    "de.k4systems.awgbassum": "AWG Bassum",
    "de.k4systems.awistasta": "Awista-STA",
    "de.k4systems.awrplus": "AWR+",
    "de.k4systems.awvapp": "AWV App",
    "de.k4systems.bawnapp": "BAWNapp",
    "de.k4systems.bonnorange": "Abfallplaner",
    "de.k4systems.egst": "EGST",
    "de.k4systems.hebhagen": "HEB Hagen",
    "de.k4systems.kufiapp": "KUFI App",
    "de.k4systems.landshutlk": "Abfall App",
    "de.k4systems.leipziglk": "LK Leipzig",
    "de.k4systems.lkemmendingen": "LK Emmendingen",
    "de.k4systems.lkgoettingen": "LK Göttingen",
    "de.k4systems.lkgr": "LK GR",
    "de.k4systems.lkruelzen": "Abfall App",
    "de.k4systems.lkmabfallplus": "Abfall App",
    "de.k4systems.llabfallapp": "LL Abfall App",
    "de.k4systems.meinawblm": "Mein AWB LM",
    "de.k4systems.muellalarm": "MüllALARM",
    "de.k4systems.neustadtaisch": "Abfall-App",
    "de.k4systems.regioentsorgung": "RE-entsorgt",
    "de.k4systems.teamorange": "team orange",
    "de.k4systems.udb": "Müllabfuhr",
    "de.k4systems.unterallgaeu": "Unterallgaeu",
    "de.k4systems.wabapp": "WAB-App",
    "de.k4systems.willkommen": "Will Kommen",
    "de.k4systems.wuerzburg": "Stadtreiniger",
    "de.k4systems.zakb": "zakb",
    "de.k4systems.zawdw": "ZAW DW",
    "de.ucom.abfallavr": "AVR Abfall",
    "de.ucom.abfallebe": "Wir räumen ab!",
    "de.zawsr": "ZAW-SR",
}


def get_extra_info():
    for app, services in SUPPORTED_SERVICES.items():
        for service in services:
            app_name = app.split(".")[-1]
            if app_name == "abfallapp" or app_name == "app":
                app_name = app.split(".")[-2]
            if app_name == "abfallapp" or app_name == "app":
                app_name = ""
            yield {
                "title": service,
                "url": "Abfall+ App" + (": " + app.split(".")[-1]) if app_name else "",
                "country": "de",
                "default_params": {"app_id": app},
            }


API_BASE = "https://app.abfallplus.de/{}"
API_ASSISTANT = API_BASE.format("assistent/{}")  # codespell:ignore assistent
USER_AGENT = "Android / {} 8.1.1 (1915081010) / DM=unknown;DT=vbox86p;SN=Google;SV=8.1.0 (27);MF=unknown"
USER_AGENT_ASSISTANT = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36 Abfallwecker"
ABFALLARTEN_H2_SKIP = ["Sondermüll", "Giftmobil"]
VERIFY_SSL = True


def extract_onclicks(
    data: "BeautifulSoup | str | requests.Response", hnr=False
) -> list[list]:
    if isinstance(data, requests.Response):
        data = data.text
    if isinstance(data, str):
        data = BeautifulSoup(data, features="html.parser")

    to_return = []
    for a in data.find_all("a"):
        onclick: str = a.attrs["onclick"].replace("('#f_ueberspringen').val('0')", "")
        start = onclick.find("(") + 1
        end = onclick.find("})") + 1
        if end == 0:
            end = onclick.find(')"')

        string = (
            ("[" + onclick[start:end] + "]")
            .replace('"', '\\"')
            .replace("'", '"')
            .replace("\t", "")
            .replace("\r\n", "")
            .replace("\n", "")
        )
        try:
            to_return.append(json.loads(string))
        except json.decoder.JSONDecodeError:
            raise Exception(
                f"Failed to parse '{string}', onclick: '{onclick}'"
            ) from None
        if hnr:
            res = re.search(r"\.val\([0-9]+\)", onclick)
            if res:
                to_return[-1].append(res.group()[5:-1])
    return to_return


def compare(a, b, remove_space=False):
    if remove_space:
        a = a.replace(" ", "")
        b = b.replace(" ", "")
    return a.lower().strip() == b.lower().strip()


def _new_client_id() -> str:
    """A fresh client identity for one AbfallPlus wizard session.

    Kept as its own seam so offline replay can hand back the recorded identity
    without patching ``uuid.uuid4`` process-wide.
    """
    return str(uuid.uuid4())


class StreetSearchRequired(SourceArgumentRequired):
    """The streets cannot be listed, the user has to name one to search for."""


class AppAbfallplusDe:
    def __init__(
        self,
        app_id,
        strasse=None,
        hnr=None,
        bezirk=None,
        kommune=None,
        bundesland=None,
        landkreis=None,
        bundesland_id=None,
        landkreis_id=None,
        kommune_id=None,
        bezirk_id="",
        strasse_id=None,
        hnr_id=None,
        session=None,
    ):
        self._client = _new_client_id()

        self._app_id = app_id
        # Run on the shared source.session when one is provided (BaseSource
        # pipeline); fall back to a private requests.Session for the offline
        # discovery tooling at the bottom of this module.
        self._session = session if session is not None else requests.Session()
        self._bundesland_search = bundesland
        self._landkreis_search = landkreis
        self._region_search = kommune
        self._strasse_search = strasse
        self._hnr_search = hnr
        self._bezirk_search = bezirk

        self._hnr = hnr_id
        self._hnrs: bool = False
        self._bundesland_id = bundesland_id
        self._landkreis_id = landkreis_id
        self._kommune_id = kommune_id
        self._bezirk_id = bezirk_id
        self._strasse_id = strasse_id

        self._needs_subtitle: list[str] = []
        # every street entry with the selected name (the provider can split one street by house number)
        self._street_matches: list[dict] = []
        self._ids_before_street = (kommune_id, bezirk_id)

    def _request(
        self,
        url_ending,
        base=API_ASSISTANT,
        data=None,
        params=None,
        method="post",
        headers=None,
    ):
        if headers is None:
            headers = OrderedDict({})

        if base == API_ASSISTANT:
            headers["User-Agent"] = USER_AGENT_ASSISTANT
            headers["Accept"] = "*/*"
            headers["Origin"] = "https://app.abfallplus.de"
            headers["X-Requested-With"] = "XMLHttpRequest"
            headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
            headers["Referer"] = "https://app.abfallplus.de/login/"
            headers["Accept-Encoding"] = "gzip, deflate, br"
            headers["Accept-Language"] = "de-DE,de;q=0.9"

        else:
            # Send the app name (e.g. "MüllALARM") UTF-8 encoded; as a str,
            # requests would send it Latin-1 encoded, which the API rejects.
            headers["User-Agent"] = USER_AGENT.format(
                MAP_APP_USERAGENTS.get(self._app_id, "%")
            ).encode("utf-8")
            headers["x-abfallplus-client"] = self._client
            headers["x-abfallplus-appid"] = self._app_id

        if "config.xml" in url_ending:
            headers["Accept-Encoding"] = "gzip, deflate, br"
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            time.sleep(1)

        if method not in ("get", "post"):
            raise Exception(f"Method {method} not supported.")
        if method == "get":
            r = self._session.get(
                base.format(url_ending),
                params=params,
                headers=headers,
                verify=VERIFY_SSL,
            )
        elif method == "post":
            req = requests.Request(
                method="POST",
                url=base.format(url_ending),
                data=data,
                params=params,
                headers=headers,
                cookies=self._session.cookies,
            )
            prepped = req.prepare()

            r = self._session.send(
                prepped,
                verify=VERIFY_SSL,
            )
        return r

    def get_kom_or_lk_name(self) -> "str | bool":
        """Get the landkreis or kommune name if the app is designed for a specific one."""
        if self._kommune_id and "|" in self._kommune_id:
            if self._kommune_id.split("|")[0] != "0":
                return self._kommune_id.split("|")[-1]

        if self._landkreis_id and "|" in self._landkreis_id:
            if self._landkreis_id and "|" in self._landkreis_id:
                if self._landkreis_id.split("|")[0] != "0":
                    return self._landkreis_id.split("|")[-1]
        return False

    def init_connection(self):
        data = {
            "client": self._client,
            "app_id": self._app_id,
        }
        self._request("config.xml", base=API_BASE, data=data).raise_for_status()
        r = self._request("login/", base=API_BASE, data=data)
        r.raise_for_status()
        # Some apps (e.g. de.k4systems.muellalarm) now show a privacy-consent page
        # before the location setup. Accept it and reload the login page.
        if 'name="f_datenschutz"' in r.text and 'name="f_id_landkreis"' not in r.text:
            if consent := re.search(r'awk-data-value="\|([0-9]+)"', r.text):
                self._request(
                    "login/", base=API_BASE, data={"f_datenschutz": consent.group(1)}
                ).raise_for_status()
                r = self._request("login/", base=API_BASE, data=data)
                r.raise_for_status()
        soup = BeautifulSoup(r.text, features="html.parser")
        if not (inputs := soup.find_all("input")):
            return None
        for input in inputs:
            if input.attrs["name"] == "f_id_bundesland":
                self._bundesland_id = input.attrs["value"]
            elif input.attrs["name"] == "f_id_landkreis":
                self._landkreis_id = input.attrs["value"]
            elif input.attrs["name"] == "f_id_kommune":
                self._kommune_id = input.attrs["value"]
        to_request = [
            a["href"].split("#awk_assistent_step_standort_")[1]
            for a in soup.find_all(
                "a", href=re.compile(r"#awk_assistent_step_standort_[a-z]*")
            )
        ]
        self._bezirk_needed = False

        if "bezirk" in to_request:
            self._bezirk_needed = True
        return to_request

    def get_bundeslaender(self):
        r = self._request("bundesland/", method="get")
        r.raise_for_status()
        bundeslaender = []
        for a in extract_onclicks(r):
            bundeslaender.append(
                {
                    "id": a[0],
                    "name": a[1],
                }
            )
        return bundeslaender

    def select_bundesland(self, bundesland=None):
        if bundesland:
            self._bundesland_search = bundesland
        for bundesland in self.get_bundeslaender():
            if compare(bundesland["name"], self._bundesland_search):
                self._bundesland_id = bundesland["id"]
                return

    def get_landkreise(self, region_key_name="landkreis"):
        data = {}
        if self._bundesland_id:
            data["id_bundesland"] = self._bundesland_id
        r = self._request(f"{region_key_name}/", data=data)
        r.raise_for_status()
        landkreise = []
        for a in extract_onclicks(r):
            landkreise.append(
                {
                    "id": a[0],
                    "name": a[1],
                }
            )
            for element in a:
                if isinstance(element, dict):
                    if "set_id_bundesland" in a[5]:
                        self._bundesland_id = a[5]["set_id_bundesland"]
                    if "set_id_landkreis" in a[5]:
                        self._landkreis_id = a[5]["set_id_landkreis"]

        if region_key_name == "landkreis" and landkreise == []:
            return self.get_landkreise(region_key_name="region")
        return landkreise

    def select_landkreis(self, landkreis=None):
        if landkreis:
            self._landkreis_search = landkreis
        for landkreis in self.get_landkreise():
            if compare(landkreis["name"], self._landkreis_search):
                self._landkreis_id = landkreis["id"]
                return

    def get_kommunen(self, region_key_name="kommune") -> list:
        data = {}
        if self._bundesland_id:
            data["id_bundesland"] = self._bundesland_id
        if self._landkreis_id:
            data["id_landkreis"] = self._landkreis_id
        r = self._request(region_key_name + "/", data=data)
        r.raise_for_status()
        regions = []
        for a in extract_onclicks(r):
            regions.append(
                {
                    "id": a[0],
                    "name": a[1],
                    "bundesland_id": a[5].get("set_id_bundesland"),
                    "landkreis_id": a[5].get("set_id_landkreis"),
                    "kommune_id": a[5].get("set_id_kommune"),
                }
            )
        if region_key_name == "kommune" and regions == []:
            return self.get_kommunen("region")
        return regions

    def select_kommune(self, kommune=None):
        from waste_collection_schedule.exceptions import SourceArgumentNotFound

        if kommune:
            self._region_search = kommune

        regions = self.get_kommunen()
        for region in regions:
            if compare(region["name"], self._region_search):
                if region["bundesland_id"] is not None:
                    self._bundesland_id = region["bundesland_id"]
                if region["landkreis_id"] is not None:
                    self._landkreis_id = region["landkreis_id"]
                self._region_id = region["id"]
                self._kommune_id = (
                    region["kommune_id"]
                    if region["kommune_id"] is not None
                    else region["id"]
                )
                return

        raise SourceArgumentNotFound(
            "city", self._region_search, [r["name"] for r in regions]
        )

    def get_bezirke(self):
        data = {}
        if self._bundesland_id:
            data["id_bundesland"] = self._bundesland_id
        if self._landkreis_id:
            data["id_landkreis"] = self._landkreis_id
        if self._kommune_id:
            data["id_kommune"] = self._kommune_id
        r = self._request("bezirk/", data=data)
        r.raise_for_status()
        bezirke = []
        for a in extract_onclicks(r):
            bez = {
                "id": a[0],
                "name": a[1],
                "bundesland_id": a[5].get("set_id_bundesland"),
                "landkreis_id": a[5].get("set_id_landkreis"),
                "kommune_id": a[5].get("set_id_kommune"),
                "finished": False,
            }
            if (
                "step_follow_data" in a[5]
                and "step_akt" in a[5]["step_follow_data"]
                and a[5]["step_follow_data"]["step_akt"] == "strasse"
            ):
                bez["finished"] = True
                bez["street_id"] = a[5]["step_follow_data"]["id"]
            bezirke.append(bez)
        return bezirke

    def select_bezirk(self, bezirk=None) -> bool:
        from waste_collection_schedule.exceptions import SourceArgumentNotFound

        if bezirk:
            self._bezirk_search = bezirk

        bezirke = self.get_bezirke()
        for bezirk in bezirke:
            if compare(bezirk["name"], self._bezirk_search):
                if bezirk["bundesland_id"] is not None:
                    self._bundesland_id = bezirk["bundesland_id"]
                if bezirk["landkreis_id"] is not None:
                    self._landkreis_id = bezirk["landkreis_id"]
                if bezirk["kommune_id"] is not None:
                    self._kommune_id = bezirk["kommune_id"]
                self._bezirk_id = bezirk["id"]
                if bezirk["finished"] or "street_id" in bezirk:
                    self._f_id_strasse = self._strasse_id = (
                        bezirk["street_id"]
                        if bezirk.get("street_id") is not None
                        else bezirk["id"]
                    )
                return bezirk["finished"]

        raise SourceArgumentNotFound(
            "bezirk", self._bezirk_search, [b["name"] for b in bezirke]
        )

    def get_streets(self, search=None):
        if search:
            self._strasse_search = search

        data = {
            "id_landkreis": self._landkreis_id,
            "id_bezirk": self._bezirk_id,
            "id_kommune": self._kommune_id,
            "id_kommune_qry": self._kommune_id,
            "strasse_qry": self._strasse_search,
        }

        r = self._request("strasse/", data=data)
        r.raise_for_status()
        streets = []
        for a in extract_onclicks(r):
            streets.append(
                {
                    "id": a[0],
                    "name": a[1],
                    "id_kommune": (
                        a[5]["set_id_kommune"] if "set_id_kommune" in a[5] else None
                    ),
                    "id_beirk": (
                        a[5]["set_id_bezirk"] if "set_id_bezirk" in a[5] else None
                    ),
                    "hrns": a[3] != "fertig",
                }
            )
        # With many streets the wizard lists none up front and only returns its
        # search box. That is not the same as a Kommune without street selection.
        if not streets and not self._strasse_search and 'name="strasse_qry"' in r.text:
            raise StreetSearchRequired(
                "strasse", "there are too many streets to list, please enter yours"
            )
        return streets

    def select_street(self, street=None):
        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
            SourceArgumentRequiredWithSuggestions,
        )

        if street:
            self._strasse_search = street
        streets = self.get_streets()
        if self._strasse_search is None and len(streets) == 1:
            self._strasse_search = streets[0]["name"]
        if self._strasse_search is None and len(streets) == 0:
            return
        if self._strasse_search is None:
            raise SourceArgumentRequiredWithSuggestions(
                "strasse",
                "multiple streets found, please specify one",
                [s["name"] for s in streets],
            )

        matches = [s for s in streets if compare(s["name"], self._strasse_search)]
        if matches:
            self._street_matches = matches
            self._ids_before_street = (self._kommune_id, self._bezirk_id)
            self._use_street(matches[0])
            return
        street_names = [s["name"] for s in streets]
        raise SourceArgumentNotFoundWithSuggestions(
            "strasse", self._strasse_search, street_names
        )

    def _use_street(self, street: dict) -> None:
        self._f_id_strasse = self._strasse_id = street["id"]
        if street["id_kommune"] is not None:
            self._kommune_id = street["id_kommune"]
        if street["id_beirk"] is not None:
            self._bezirk_id = street["id_beirk"]
        self._hnrs = street["hrns"]

    def get_hrn_needed(self) -> bool:
        return self._hnrs

    def get_hnrs(self):
        data = {
            "id_landkreis": self._landkreis_id,
            "id_kommune": self._kommune_id,
            "id_bezirk": self._bezirk_id if self._bezirk_id else "",
            "id_strasse": self._strasse_id,
        }

        r = self._request(
            "hnr/",
            data=data,
        )
        hnrs = []
        for a in extract_onclicks(r, hnr=True):
            hnrs.append(
                {
                    "id": a[0],
                    "name": unquote_plus(a[0]).split("|")[0],
                    "f_id_strasse": a[6] if len(a) > 6 else None,
                }
            )
        return hnrs

    def select_hnr(self, hnr=None):
        from waste_collection_schedule.exceptions import (
            SourceArgumentNotFoundWithSuggestions,
            SourceArgumentRequiredWithSuggestions,
        )

        if hnr:
            self._hnr_search = hnr
        hnrs = self.get_hnrs()
        if self._hnr_search is None and len(hnrs) == 1:
            self._hnr_search = hnrs[0]["name"]
        elif self._hnr_search is None and len(hnrs) == 0:
            return
        elif self._hnr_search is None:
            raise SourceArgumentRequiredWithSuggestions(
                "hnr",
                "multiple house numbers found, please specify one",
                [hnr["name"] for hnr in hnrs],
            )
        if self._find_hnr(hnrs, self._hnr_search):
            return
        # fall back to "Alle Hausnummern" if the specific house number is not found
        if self._find_hnr(hnrs, "Alle Hausnummern"):
            return
        # the provider can list one street several times, each entry with part
        # of the house numbers: look for the number in the other entries too
        selected = self._strasse_id
        others = [s for s in self._street_matches if s["id"] != selected]
        all_names = [hnr["name"] for hnr in hnrs]
        for street in others:
            self._kommune_id, self._bezirk_id = self._ids_before_street
            self._use_street(street)
            other_hnrs = self.get_hnrs()
            if self._find_hnr(other_hnrs, self._hnr_search):
                return
            all_names += [hnr["name"] for hnr in other_hnrs]
        if others:
            self._kommune_id, self._bezirk_id = self._ids_before_street
            self._use_street(self._street_matches[0])
        raise SourceArgumentNotFoundWithSuggestions("hnr", self._hnr_search, all_names)

    def _find_hnr(self, hnrs: list[dict], name: str) -> bool:
        names = [name]
        decoded = unquote_plus(name)
        if "|" in decoded:
            # Before #6662 the config flow offered the raw ID ("3%7C%7C174955001")
            # as house number, so saved configs may still hold it: match its
            # house-number part ("3") too.
            names.append(decoded.split("|")[0])
        for candidate in names:
            for hnr in hnrs:
                if compare(hnr["name"], candidate, remove_space=True):
                    self._hnr = hnr["id"]
                    if hnr["f_id_strasse"] is not None:
                        self._f_id_strasse = hnr["f_id_strasse"]
                    return True
        return False

    def select_all_waste_types(self):
        data = {
            "f_id_region": self._region_id if hasattr(self, "_region_id") else "",
            "f_id_bundesland": self._bundesland_id,
            "f_id_landkreis": self._landkreis_id,
            "f_id_kommune": self._kommune_id,
            "f_id_bezirk": "",  # self._bezirk_id,
            "f_id_strasse": self._f_id_strasse,
            "f_hnr": self._hnr,
            "f_kdnr": "",
        }
        r = self._request("abfallarten/", data=data)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, features="html.parser")
        self._f_id_abfallart = []
        for to_skip in ABFALLARTEN_H2_SKIP:
            to_skip_element = soup.find("h2", string=to_skip)
            div_to_skip = (
                to_skip_element.find_parent("div") if to_skip_element else None
            )
            if div_to_skip:
                for input in div_to_skip.find_all(
                    "input", {"name": "f_id_abfallart[]"}
                ):
                    # The visible label (e.g. the municipality name for a
                    # "Sondermüll"/"Giftmobil" per-town toggle list) lives in
                    # a sibling <ion-item>, not in the <input> itself, which
                    # has no text content.
                    label_item = input.find_next_sibling("ion-item")
                    label_text = (
                        label_item.get_text(strip=True)
                        if label_item is not None
                        else input.text
                    )
                    if compare(label_text, self._region_search, remove_space=True):
                        id = input.attrs["id"].split("_")[-1]
                        self._f_id_abfallart.append(id)
                        self._needs_subtitle.append(id)
                        if id.isdigit():
                            self._needs_subtitle.append(str(int(id) - 1))
                        break
                # Remove this heading's whole section from the soup so that
                # any remaining, non-matching entries (e.g. the Giftmobil
                # toggle for every other municipality in the Landkreis) are
                # not swept up by the generic "value == 0" fallback below.
                div_to_skip.decompose()

        for input in soup.find_all("input", {"name": "f_id_abfallart[]"}):
            if input.attrs["value"] == "0":
                if "id" not in input.attrs:
                    continue
                id = input.attrs["id"].split("_")[-1]
                self._f_id_abfallart.append(id)
                self._needs_subtitle.append(id)
                if id.isdigit():
                    self._needs_subtitle.append(str(int(id) - 1))
                continue

            self._f_id_abfallart.append(input.attrs["value"])
        self._f_id_abfallart = list(set(self._f_id_abfallart))
        self._needs_subtitle = list(set(self._needs_subtitle))

    def validate(self):
        data = {
            "f_id_bundesland": self._bundesland_id,
            "f_id_landkreis": self._landkreis_id,
            "f_id_kommune": self._kommune_id,
            "f_id_bezirk": "",  # self._bezirk_id,
            "f_id_strasse": self._f_id_strasse,
            "f_hnr": self._hnr,
            "f_kdnr": "",
            "f_id_abfallart[]": self._f_id_abfallart,
            "f_uhrzeit_tag": "86400|0",
            "f_uhrzeit_stunden": 54000,
            "f_uhrzeit_minuten": 600,
            "f_anonym": 1,
            "f_ausgangspunkt": 1,
            "f_ueberspringen": 0,
        }

        r = self._request("ueberpruefen/", data=data)
        r.raise_for_status()
        data["f_datenschutz"] = datetime.now().strftime("%Y%m%d%H%M%S")
        r = self._request("finish/", data=data)
        r.raise_for_status()

    def fetch_struktur(self) -> requests.Response:
        """Download the struktur.xml.zip (raw, undecoded). Pure I/O.

        Issues the version handshake the app makes before each download, then
        returns the struktur response without interpreting it; that is the
        parser's job.
        """
        self._request(
            "version.xml",
            base=API_BASE,
            data={"client": self._client, "app_id": self._app_id},
        )
        self._request(
            "version.xml",
            params={"renew": 1},
            base=API_BASE,
            data={"client": self._client, "app_id": self._app_id},
        )
        r = self._request(
            "struktur.xml.zip",
            base=API_BASE,
            data={"client": self._client, "app_id": self._app_id},
        )
        r.raise_for_status()
        return r

    def walk_to_struktur(self) -> requests.Response:
        """Run the whole wizard and return the raw struktur response. Pure I/O.

        Walks the same cascade the legacy ``generate_calendar`` did (init,
        Bundesland/Landkreis/Kommune/Bezirk/Straße/Hausnummer selection, waste
        type selection, validate), leaving the gathered ``_needs_subtitle`` on
        the instance for the parser, then downloads the struktur.
        """
        self.init_connection()
        if self._bundesland_search:
            self.select_bundesland()
        if self._landkreis_search:
            self.select_landkreis()
        if self._region_search:
            self.select_kommune()
        finished = False
        if self._bezirk_search:
            finished = self.select_bezirk()
        if not finished:
            self.select_street()
            if self._hnrs:
                self.select_hnr()
        self.select_all_waste_types()
        self.validate()
        return self.fetch_struktur()

    @staticmethod
    def parse_struktur(text: str, needs_subtitle: list[str]) -> list[dict]:
        """Interpret the struktur XML into ``[{category, date}]`` records.

        Pure parsing, no I/O: it reads the category list and the appointment
        list out of the XML, disambiguating duplicate category names with their
        subtitle when needed.
        """
        soup = BeautifulSoup(text, "xml")
        soup_categories = soup.find("key", string="categories")
        if not soup_categories:
            raise Exception("No categories found.")
        soup_array = soup_categories.find_next_sibling("array")
        if not soup_array or not isinstance(soup_array, Tag):
            raise Exception("No array found.")

        # First pass: collect id, name, subtitle for all categories
        raw_categories: list[tuple[str, str, str]] = []
        for category in soup_array.find_all("dict"):
            cat_id = category.find("key", string="id").find_next_sibling("string").text
            name = (
                category.find("key", string="name")
                .find_next_sibling("string")
                .text.replace("![CDATA[", "")
                .replace("]]", "")
                .strip()
            )
            subtitle_tag = category.find("key", string="subtitle")
            subtitle = (
                subtitle_tag.find_next_sibling("string")
                .text.replace("![CDATA[", "")
                .replace("]]", "")
                .strip()
                if subtitle_tag
                else ""
            )
            raw_categories.append((cat_id, name, subtitle))

        # Detect names that appear more than once (need subtitle to distinguish)
        name_counts = Counter(name for _, name, _ in raw_categories)

        categories = {}
        for cat_id, name, subtitle in raw_categories:
            if any(s_id in cat_id for s_id in needs_subtitle) or (
                name_counts[name] > 1 and subtitle
            ):
                name += " - " + subtitle
            categories[cat_id] = name

        collections: list[dict] = []
        for collection in (
            soup.find("key", string="dates").find_next_sibling("array").find_all("dict")
        ):
            category = (
                collection.find("key", string="category_id")
                .find_next_sibling("string")
                .text
            )
            category_name = categories[category]
            pickup_date_str = (
                collection.find("key", string="pickup_date")
                .find_next_sibling("string")
                .text
            )
            pickup_date = datetime.strptime(
                pickup_date_str, "%Y-%m-%dT%H:%M:%S%z"
            ).date()

            collections.append({"category": category_name, "date": pickup_date})

        return collections

    def get_collections(self) -> "list[dict[str, date | str]]":
        """Download and parse the struktur in one step (offline tooling)."""
        r = self.fetch_struktur()
        return self.parse_struktur(r.text, self._needs_subtitle)

    def generate_calendar(self) -> "list[dict[str, date | str]]":
        """Run the full wizard and return the parsed collections (offline tooling)."""
        r = self.walk_to_struktur()
        return self.parse_struktur(r.text, self._needs_subtitle)

    def get_suppoted_by_bl(self):
        supported = []
        for i in range(1, 17):
            r = self._request("landkreis/", data={"id_bundesland": i})
            r.raise_for_status()
            soup = BeautifulSoup(r.text, features="html.parser")

            for a in soup.find_all("a"):
                if "gibt es bereits eine eigene App" in str(a):
                    continue
                if "Dieser Landkreis wird aktuell nicht unterstützt" in str(a):
                    continue
                if "in Kürze unterstützt." in str(a):
                    continue
                supported.append(a.text.strip())
        return supported

    def clear(self, above):
        if above >= 4:
            self._bundesland_id = None
        if above >= 3:
            self._landkreis_id = None
        if above >= 2:
            self._kommune_id = None
        if above >= 1:
            self._bezirk_id = None
            self._strasse_id = None
        if above >= 0:
            self._hnr = None
            self._hnr_id = None


# --------------------------------------------------------------------------- #
# BaseSource pipeline components
# --------------------------------------------------------------------------- #


def _client_from_params(params: dict, session=None) -> AppAbfallplusDe:
    """Build an AppAbfallplusDe client from a source's params.

    ``hnr`` may arrive as an int (some TEST_CASES use it); coerce to str so the
    name comparison the cascade does behaves the same as the legacy source.
    """
    hnr = params.get("hnr")
    return AppAbfallplusDe(
        app_id=params["app_id"],
        kommune=params.get("city"),
        strasse=params.get("strasse"),
        hnr=str(hnr) if isinstance(hnr, int) else hnr,
        bundesland=params.get("bundesland"),
        landkreis=params.get("landkreis"),
        bezirk=params.get("bezirk"),
        session=session,
    )


class AppAbfallplusRetriever(RetrieverFunc):
    """Walk the AbfallPlus app wizard and return the raw struktur response.

    Reads ``app_id`` plus the cascade fields (``bundesland`` / ``landkreis`` /
    ``city`` / ``bezirk`` / ``strasse`` / ``hnr``) from ``source.params``,
    stashing the client on the source so the parser can read the subtitle hints
    it gathered while walking.

    The wizard drives a stateful, cookie-bearing POST flow built on a
    ``requests.Session`` (prepared requests carrying the session cookies), which
    the curl_cffi ``source.session`` does not expose, so the client keeps its own
    ``requests.Session`` rather than the shared one. The endpoint is a plain API
    (no Cloudflare), so browser impersonation is not needed here.
    """

    def __init__(self, *, app_id: str | None = None):
        """Bind a provider's app ID, or read it from the source's parameters."""
        self._app_id = app_id

    def __call__(self, source: "BaseSource") -> requests.Response:
        params = dict(source.params)
        if self._app_id is not None:
            params["app_id"] = self._app_id
        client = _client_from_params(params)
        response = client.walk_to_struktur()
        # The parser needs the subtitle hints gathered during the walk.
        source._appabfallplus_client = client  # type: ignore[attr-defined]
        return response


class AppAbfallplusParser(Parser["list[dict]"]):
    """Interpret the struktur response into ``[{category, date}]`` records.

    Reads the ``_needs_subtitle`` hints the retriever gathered (off the source)
    so duplicate category names are disambiguated exactly as before. Falls back
    to no hints when run standalone against a cached response.
    """

    def __call__(
        self, response: requests.Response, source: "BaseSource | None" = None
    ) -> "list[dict]":
        client = getattr(source, "_appabfallplus_client", None)
        needs_subtitle = client._needs_subtitle if client is not None else []
        return AppAbfallplusDe.parse_struktur(response.text, needs_subtitle)


def discover_choices(
    app_id: str, field: str, selections: dict
) -> list[tuple[str, str]]:
    """Options for one cascade level given the levels chosen so far.

    Implements the config_params.cascading_select contract for the source's
    ``get_choices``. Replays the live Bundesland -> Landkreis -> Kommune ->
    Bezirk -> Straße -> Hausnummer discovery and returns the options for
    ``field`` as ``(name, name)`` pairs (the wizard stores names, not opaque
    ids), or ``[]`` when that level does not apply for the current selections.

    Raises ``StreetSearchRequired`` when the streets cannot be listed, so that
    the config flow asks for them as text instead of skipping the level.
    """
    client = _client_from_params({"app_id": app_id, **selections})
    try:
        client.init_connection()
        # Bundesland / Landkreis only appear for apps with no Kommune at the top
        # level. Detect that the way the wizard does.
        needs_bundesland = client.get_kommunen() == []

        def names(items: list) -> list[tuple[str, str]]:
            return [(i["name"], i["name"]) for i in items if i.get("name")]

        if field == "bundesland":
            return names(client.get_bundeslaender()) if needs_bundesland else []
        if field == "landkreis":
            if not needs_bundesland:
                return []
            if selections.get("bundesland"):
                client.select_bundesland()
            return names(client.get_landkreise())
        if field == "city":
            if needs_bundesland:
                if selections.get("bundesland"):
                    client.select_bundesland()
                if selections.get("landkreis"):
                    client.select_landkreis()
            return names(client.get_kommunen())

        # The remaining levels need the Kommune resolved first.
        if needs_bundesland:
            if selections.get("bundesland"):
                client.select_bundesland()
            if selections.get("landkreis"):
                client.select_landkreis()
        if selections.get("city"):
            client.select_kommune()

        if field == "bezirk":
            return names(client.get_bezirke())

        if selections.get("bezirk"):
            client.select_bezirk()

        if field == "strasse":
            return names(client.get_streets())

        if field == "hnr":
            if selections.get("strasse"):
                client.select_street()
            return names(client.get_hnrs())
    except StreetSearchRequired:
        raise
    except requests.exceptions.HTTPError:
        return []
    except Exception:
        return []
    return []


def generate_supported_services(suppoted_apps=SUPPORTED_APPS):
    supported_services: dict = {}
    SERVICE_PROVIDERS = {
        "Regioentsorgung",
        "Bad M",
        "Mechernich und Kommunen",  # de.k4systems.abfallinfoapp
        "Remondis",  # de.remondis.rheinland
        "Drekopf",  # de.drekopf.abfallplaner
        "Schönmackers",  # de.k4systems.muellalarm
    }
    for index, app_id in enumerate(suppoted_apps):
        print(f"starting {index + 1}/{len(suppoted_apps)}: {app_id}")
        supported_services[app_id] = []
        app = AppAbfallplusDe(app_id, "", "", "")
        try:
            app.init_connection()
            if name := app.get_kom_or_lk_name():
                if name != "RE____Leer" and name not in SERVICE_PROVIDERS:
                    supported_services[app_id].append(name)
                    continue
            print(json.dumps(supported_services, indent=4, ensure_ascii=False))

            for region in app.get_kommunen():
                supported_services[app_id].append(region["name"])

            if supported_services[app_id] == []:
                supported_services[app_id].extend(app.get_suppoted_by_bl())

            print(json.dumps(supported_services, indent=4, ensure_ascii=False))
        except requests.exceptions.HTTPError as e:
            print(f"App {app_id} not supported or not working. {e}")
            continue
    print("\n\n\nFINAL:" + json.dumps(supported_services, indent=4, ensure_ascii=False))
