#!/usr/bin/env python3


SERVICE_MAP = [
    # RSAG Rhein-Sieg-Kreis ("Rsa") is covered by the dedicated `rsag_de` source
    # (same Müllmax backend, friendlier city/street config) — see #6553. Entry
    # removed to avoid two listings for the same provider.
    {
        "title": "USB Bochum",
        "url": "https://www.usb-bochum.de/",
        "service_id": "Usb",
    },
    {
        "title": "Abfallwirtschaftsbetriebe Münster",
        "url": "https://www.stadt-muenster.de",
        "service_id": "Awm",
    },
    {
        "title": "Entsorgungsbetrieb Stadt Mainz",
        "url": "https://eb-mainz.de/",
        "service_id": "Ebm",
    },
    {
        "title": "EVS Entsorgungsverband Saar",
        "url": "https://www.evs.de/",
        "service_id": "Evs",
    },
    {
        "title": "Landkreis Gießen",
        "url": "https://www.lkgi.de/",
        "service_id": "Lkg",
    },
    {
        "title": "Stadt Hamm",
        "url": "https://www.hamm.de/",
        "service_id": "Ash",
    },
    {
        "title": "Stadt Darmstadt",
        "url": "darmstadt.de",
        "service_id": "Ead",
    },
    {
        "title": "TBR Remscheid",
        "url": "https://www.tbr-info.de/",
        "service_id": "Tbr",
    },
    {
        "title": "Stadtbildpflege Kaiserslautern",
        "url": "https://www.stadtbildpflege-kl.de/",
        "service_id": "Ask",
    },
    {
        "title": "Stadt Hanau",
        "url": "https://www.hanau.de/",
        "service_id": "His",
    },
    {
        "title": "Stadt Maintal",
        "url": "https://www.maintal.de/",
        "service_id": "Mai",
    },
    {
        "title": "Stadt Haltern am See",
        "url": "https://www.haltern-am-see.de/",
        "service_id": "Hal",
    },
    {
        "title": "Kreisstadt Friedberg",
        "url": "https://www.friedberg-hessen.de/",
        "service_id": "Efb",
    },
    {
        "title": "KAW Mainz und Mainz-Bingen AöR (Landkreis Mainz-Bingen)",
        "url": "https://kaw-mainz-bingen.de/",
        "service_id": "Mzb",
    },
]
