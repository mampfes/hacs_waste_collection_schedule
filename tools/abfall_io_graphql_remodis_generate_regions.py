"""Generate doc/regions/buergerportal_de.yaml from the live Bürgerportal APIs.

One-off registry generator for the buergerportal_de pipeline source
(mampfes/hacs_waste_collection_schedule#7563). Queries each operator's
``OrteMitOrtsteilen`` endpoint live and writes one region entry per
district/subdistrict pair it returns, pre-filling ``operator``/``district``
(and ``subdistrict`` whenever the row carries an Ortsteil).

Run from the repo root:

    python tools/generate_buergerportal_regions.py

This talks to the live, Azure-hosted Bürgerportal APIs and takes a few
minutes for the larger operators (alb_donau, cochem_zell); it is a build-time
tool, not something the source runs.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import TypedDict

import yaml


class Entry(TypedDict):
    title: str
    url: str
    service_id: str


YAML_FILE = Path(__file__).parent.parent / "doc" / "regions" / "abfall_io_graphql.yaml"
START_MARKER = "# -- START remondis-entsorgung.de --"
END_MARKER = "# -- END remondis-entsorgung.de --"

KEYS = {"1f4b995923bf4672893a59abbdd84b16": "REMONDIS Rheinland"}

GET_CITIES_REQUEST_JSON: dict[str, str | dict[str, None]] = {
    "query": "\n                    query GetCities($query: String) {\n                        cities(query: $query) {\n                            id\n                            name\n                            idHouseNumber\n                            districtsCount\n                            appointmentsSupported\n                        }\n                      }\n                    ",
    "variables": {"query": None},
}

HEADERS = {
    "user-agent": "Mozilla/5.0 (X11; Linux x86_64; rv:145.0) Gecko/20100101 Firefox/145.0",
    "Origin": "https://www.remondis-entsorgung.de",
    "Referer": "https://www.remondis-entsorgung.de/",
}


def flatten[T](nested_list: Iterable[Iterable[T]]) -> list[T]:
    """Flatten a nested list of entries into a single list."""
    return [entry for sublist in nested_list for entry in sublist]


def patch_yaml_file(new_entries_mapping: dict[str, list[Entry]]) -> None:
    with open(YAML_FILE, encoding="utf-8") as f:
        lines = f.readlines()
    new_entries_str = flatten(
        [
            f"# {comment}",
            *yaml.dump(new_entries, allow_unicode=True, sort_keys=False).splitlines(),
        ]
        for comment, new_entries in new_entries_mapping.items()
    )
    new_entries_str = [line + "\n" for line in new_entries_str]
    start_index = next(
        i for i, line in enumerate(lines) if line.strip() == START_MARKER
    )
    end_index = next(i for i, line in enumerate(lines) if line.strip() == END_MARKER)

    new_lines = lines[: start_index + 1] + new_entries_str + lines[end_index:]

    with open(YAML_FILE, "w", encoding="utf-8") as f:
        f.writelines(new_lines)


def fetch_provider(key: str) -> list[Entry]:
    url = "https://api.abfall.io"
    from curl_cffi import requests as cffi_requests

    session = cffi_requests.Session(impersonate="chrome")

    response = session.get(url, params={"key": key}, headers=HEADERS)
    response.raise_for_status()
    api_key = response.json()["apiKey"]

    print("init success")

    r = session.post(
        "https://widgets.abfall.io/graphql",
        json=GET_CITIES_REQUEST_JSON,
        headers={**HEADERS, "x-abfallplus-api-key": api_key},
    )
    print(r.text)
    r.raise_for_status()

    cities = r.json()["data"]["cities"]
    entries: list[Entry] = []
    for city in cities:
        city_name = city["name"]
        entry: Entry = {
            "title": f"{city_name} (REMONDIS)",
            "url": "https://www.remondis-entsorgung.de",
            "service_id": key,
        }
        entries.append(entry)
    return entries


def main() -> None:
    entries = {name: fetch_provider(key) for key, name in KEYS.items()}
    patch_yaml_file(entries)


if __name__ == "__main__":
    main()
