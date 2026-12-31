"""The link to MOHU's official finder of the waste provider of a Hungarian settlement.

``PROVIDER_FINDER`` is the last paragraph of a Hungarian source's ``HOWTO``, per
language. This module issues no requests.
"""

from __future__ import annotations

_URL = "https://mohu.hu/hu/teruleti-szolgaltato-kereso"

PROVIDER_FINDER = {
    "en": (
        "\n\nNot sure that this is your provider? Look it up by your settlement: "
        f"{_URL}"
    ),
    "de": (
        "\n\nNicht sicher, ob das Ihr Entsorger ist? Suchen Sie ihn über Ihren Ort: "
        f"{_URL}"
    ),
    "hu": (
        "\n\nNem vagy biztos benne, hogy ez a szolgáltatód? Keresd meg a településed "
        f"alapján: {_URL}"
    ),
}
