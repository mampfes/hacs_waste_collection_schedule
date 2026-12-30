"""JKP Grosuplje, Slovenia.

JKP Grosuplje (Javno komunalno podjetje Grosuplje) collects household waste in
Grosuplje, Ivančna Gorica and Dobrepolje. https://jkpg.si publishes about six
weeks of collections as events of The Events Calendar, one per route and day,
with the route as free text naming local communities and settlements; the
user's settlement picks the routes (see service/JkpgSi.py).
"""

from typing import ClassVar, final

from waste_collection_schedule import field_terms, parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select, text_field
from waste_collection_schedule.service.JkpgSi import (
    SettlementRoutes,
    TribeEvent,
    settlement_choices,
)
from waste_collection_schedule.service.TribeEvents import TribeEventsRetriever
from waste_collection_schedule.transformers import RowTransformer


@final
class Source(BaseSource):
    TITLE = "JKP Grosuplje"
    DESCRIPTION = "Source for JKP Grosuplje: Grosuplje, Ivančna Gorica and Dobrepolje."
    URL = "https://jkpg.si"
    COUNTRY = "si"
    SOURCE_CODEOWNERS: ClassVar[list[str]] = ["@army113"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Spodnje Blato (Grosuplje)": {
            "municipality": "Grosuplje",
            "settlement": "Spodnje Blato",
        },
        "Grosuplje town, south of Adamiceva cesta": {
            "municipality": "Grosuplje",
            "settlement": "Grosuplje",
            "include": "južno od Adamičeve",
        },
        "Susica (Ivancna Gorica)": {
            "municipality": "Ivančna Gorica",
            "settlement": "Sušica",
        },
        "Hocevje (Dobrepolje)": {"municipality": "Dobrepolje", "settlement": "Hočevje"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Grosuplje town without a route": {
            "municipality": "Grosuplje",
            "settlement": "Grosuplje",
        },
        "Settlement of another municipality": {
            "municipality": "Dobrepolje",
            "settlement": "Sušica",
        },
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("settlement", field_terms.DISTRICT),
        ),
        text_field("include", "Include routes containing", optional=True),
        text_field("exclude", "Exclude routes containing", optional=True),
    )

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.ORGANIC,
        wt.PAPER,
        wt.GLASS,
        wt.HAZARDOUS,
        wt.ELECTRONICS,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your municipality and settlement (naselje). The source reads "
            "the routes published on https://jkpg.si/urnik-odvozov/ and keeps, for "
            "each waste type, the routes that name your settlement, else those "
            "that list its local community (krajevna skupnost), else those for "
            "the whole municipality. Where that is not enough, enter words from a "
            "route's description: a route containing an 'include' phrase is "
            "preferred for its waste type (the one with the most phrases wins), "
            "and a route containing an 'exclude' phrase is dropped; separate "
            "several phrases with commas. Grosuplje town is split by streets: "
            "south of Adamičeva cesta (with Metelkovi, Kajuhovi and Valvazorjevi "
            "dvori and Preska) include 'južno od Adamičeve'; north of it and west "
            "of the Grosupeljščica stream (with Brvace) 'severno od Adamičeve, "
            "zahodno od potoka'; north of it and east of the stream (Perovo, "
            "Jerova vas) 'severno od Adamičeve, vzhodno od potoka'; Sončni dvori "  # codespell:ignore vas
            "'Sončni dvori'; other apartment buildings include 'večstanovanjske' "
            "and exclude 'severno od Adamičeve' south of Adamičeva cesta or "
            "'južno od Adamičeve' north of it. Some settlements (for example "
            "Šmarje-Sap) are on no published bio waste route; the source shows "
            "no bio waste dates for them. Paper and glass go to the public "
            "containers at the recycling points (ekološki otoki), so their dates "
            "are most likely when those containers are emptied, not collections "
            "at your door. If your settlement is on no route, the error lists "
            "the routes. It also lists them when one waste type has several "
            "routes with different collection days that name your settlement or "
            "contain an 'include' phrase. Routes that only list your local "
            "community, or cover the whole municipality, are merged. JKP takes "
            "hazardous waste and electronics in collection campaigns with stops "
            "in several settlements. For these, several routes that name your "
            "settlement cause no error, and the source keeps all their dates."
        ),
        "sl": (
            "Izberite občino in naselje. Vir prebere poti odvoza, objavljene na "
            "https://jkpg.si/urnik-odvozov/, in za vsako vrsto odpadkov obdrži "
            "poti, ki naštevajo vaše naselje, sicer poti z vašo krajevno "
            "skupnostjo, sicer poti za celo občino. Kadar to ne zadošča, vpišite "
            "besede iz opisa poti: pot, ki vsebuje besedilo iz polja 'include', "
            "ima pri svoji vrsti odpadkov prednost (zmaga tista z največ "
            "besedili), pot z besedilom iz polja 'exclude' pa se izpusti; več "
            "besedil ločite z vejicami. Grosuplje je razdeljeno po ulicah: južno "
            "od Adamičeve ceste (z Metelkovimi, Kajuhovimi in Valvazorjevimi "
            "dvori ter Presko) vpišite include 'južno od Adamičeve'; severno od "
            "nje in zahodno od potoka Grosupeljščica (z Brvacami) 'severno od "
            "Adamičeve, zahodno od potoka'; severno od nje in vzhodno od potoka "
            "(Perovo, Jerova vas) 'severno od Adamičeve, vzhodno od potoka'; "  # codespell:ignore vas
            "Sončni dvori 'Sončni dvori'; druge večstanovanjske stavbe include "
            "'večstanovanjske' in exclude 'severno od Adamičeve' južno od "
            "Adamičeve ceste oziroma 'južno od Adamičeve' severno od nje. "
            "Nekatera naselja (na primer Šmarje-Sap) niso na nobeni objavljeni "
            "poti bioloških odpadkov; zanje vir ne pokaže datumov bioloških "
            "odpadkov. Papir in steklo odlagamo v javne zabojnike na ekoloških "
            "otokih, zato so njuni datumi najverjetneje dnevi praznjenja "
            "zabojnikov, ne odvozi izpred hiše. Če vaše naselje ni na nobeni "
            "poti, sporočilo o napaki našteje poti. Našteje jih tudi, če ima ena "
            "vrsta odpadkov več poti z različnimi dnevi odvoza, ki navajajo vaše "
            "naselje ali vsebujejo besedilo iz polja 'include'. Poti, ki "
            "naštevajo le vašo krajevno skupnost ali veljajo za celo občino, vir "
            "združi. Nevarne odpadke ter odpadno električno in elektronsko opremo "
            "JKP prevzema v zbirnih akcijah s postajami v več naseljih. Zato pri "
            "njih več poti, ki navajajo vaše naselje, ne sproži napake, vir pa "
            "obdrži vse njihove datume."
        ),
    }

    retrieve = TribeEventsRetriever(base_url="https://jkpg.si", venue=None)
    parse = parsers.EachResponse(parsers.JsonParser("events", shape=list[TribeEvent]))
    preprocess = SettlementRoutes()
    transform = RowTransformer(
        type_value_map={
            "Preostanek odpadkov": wt.GENERAL_WASTE,
            "Mešana embalaža": wt.RECYCLABLES,
            "Mešana embalaža in preostanek odpadkov": [
                wt.RECYCLABLES,
                wt.GENERAL_WASTE,
            ],
            "Biološki odpadki": wt.ORGANIC,
            "Papir in karton": wt.PAPER,
            "Steklena embalaža": wt.GLASS,
            "Nevarni odpadki iz gospodinjstev": wt.HAZARDOUS,
            "Odpadna električna in elektronska oprema": wt.ELECTRONICS,
        }
    )

    @classmethod
    def get_choices(cls, field: str, selections: dict[str, str]) -> list[str]:
        """Implements the config_params.cascading_select() contract."""
        return settlement_choices(field, selections)
