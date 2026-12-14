import datetime
import ssl

import certifi
import requests
from requests.adapters import HTTPAdapter
from waste_collection_schedule import Collection  # type: ignore[attr-defined]

TITLE = "London Borough of Havering"
DESCRIPTION = "Source for London Borough of Havering."
URL = "https://www.havering.gov.uk/"
TEST_CASES = {"53 Argyle Gardens": {"uprn": "100021403735"}}

COLLECTION_MAP = {
    "Service - Domestic Waste": {
        "waste_type": "Domestic Waste",
        "icon": "mdi:trash-can",
    },
    "Service - Garden Waste": {
        "waste_type": "Garden Waste",
        "icon": "mdi:leaf",
    },
    "Service - Recycling": {
        "waste_type": "Recycling",
        "icon": "mdi:recycle",
    },
    "Service - Garden Waste Winter": {
        "waste_type": "Garden Waste Winter",
        "icon": "mdi:leaf",
    },
}

API_URL = "https://api-prd.havering.gov.uk/whitespace/GetCollectionByUprnAndDate"

# api-prd.havering.gov.uk serves an incomplete TLS chain: it sends only its
# leaf certificate (CN=*.havering.gov.uk) and omits the issuing intermediate
# ("Sectigo Public Server Authentication CA DV R36"). Supply that intermediate
# alongside certifi's root store so verification succeeds without disabling it.
# Fetched from the leaf's AIA caIssuers URL:
# http://crt.sectigo.com/SectigoPublicServerAuthenticationCADVR36.crt
_HAVERING_INTERMEDIATE_CERT = """\
-----BEGIN CERTIFICATE-----
MIIGTDCCBDSgAwIBAgIQOXpmzCdWNi4NqofKbqvjsTANBgkqhkiG9w0BAQwFADBf
MQswCQYDVQQGEwJHQjEYMBYGA1UEChMPU2VjdGlnbyBMaW1pdGVkMTYwNAYDVQQD
Ey1TZWN0aWdvIFB1YmxpYyBTZXJ2ZXIgQXV0aGVudGljYXRpb24gUm9vdCBSNDYw
HhcNMjEwMzIyMDAwMDAwWhcNMzYwMzIxMjM1OTU5WjBgMQswCQYDVQQGEwJHQjEY
MBYGA1UEChMPU2VjdGlnbyBMaW1pdGVkMTcwNQYDVQQDEy5TZWN0aWdvIFB1Ymxp
YyBTZXJ2ZXIgQXV0aGVudGljYXRpb24gQ0EgRFYgUjM2MIIBojANBgkqhkiG9w0B
AQEFAAOCAY8AMIIBigKCAYEAljZf2HIz7+SPUPQCQObZYcrxLTHYdf1ZtMRe7Yeq
RPSwygz16qJ9cAWtWNTcuICc++p8Dct7zNGxCpqmEtqifO7NvuB5dEVexXn9RFFH
12Hm+NtPRQgXIFjx6MSJcNWuVO3XGE57L1mHlcQYj+g4hny90aFh2SCZCDEVkAja
EMMfYPKuCjHuuF+bzHFb/9gV8P9+ekcHENF2nR1efGWSKwnfG5RawlkaQDpRtZTm
M64TIsv/r7cyFO4nSjs1jLdXYdz5q3a4L0NoabZfbdxVb+CUEHfB0bpulZQtH1Rv
38e/lIdP7OTTIlZh6OYL6NhxP8So0/sht/4J9mqIGxRFc0/pC8suja+wcIUna0HB
pXKfXTKpzgis+zmXDL06ASJf5E4A2/m+Hp6b84sfPAwQ766rI65mh50S0Di9E3Pn
2WcaJc+PILsBmYpgtmgWTR9eV9otfKRUBfzHUHcVgarub/XluEpRlTtZudU5xbFN
xx/DgMrXLUAPaI60fZ6wA+PTAgMBAAGjggGBMIIBfTAfBgNVHSMEGDAWgBRWc1hk
lfmSGrASKgRieaFAFYghSTAdBgNVHQ4EFgQUaMASFhgOr872h6YyV6NGUV3LBycw
DgYDVR0PAQH/BAQDAgGGMBIGA1UdEwEB/wQIMAYBAf8CAQAwHQYDVR0lBBYwFAYI
KwYBBQUHAwEGCCsGAQUFBwMCMBsGA1UdIAQUMBIwBgYEVR0gADAIBgZngQwBAgEw
VAYDVR0fBE0wSzBJoEegRYZDaHR0cDovL2NybC5zZWN0aWdvLmNvbS9TZWN0aWdv
UHVibGljU2VydmVyQXV0aGVudGljYXRpb25Sb290UjQ2LmNybDCBhAYIKwYBBQUH
AQEEeDB2ME8GCCsGAQUFBzAChkNodHRwOi8vY3J0LnNlY3RpZ28uY29tL1NlY3Rp
Z29QdWJsaWNTZXJ2ZXJBdXRoZW50aWNhdGlvblJvb3RSNDYucDdjMCMGCCsGAQUF
BzABhhdodHRwOi8vb2NzcC5zZWN0aWdvLmNvbTANBgkqhkiG9w0BAQwFAAOCAgEA
YtOC9Fy+TqECFw40IospI92kLGgoSZGPOSQXMBqmsGWZUQ7rux7cj1du6d9rD6C8
ze1B2eQjkrGkIL/OF1s7vSmgYVafsRoZd/IHUrkoQvX8FZwUsmPu7amgBfaY3g+d
q1x0jNGKb6I6Bzdl6LgMD9qxp+3i7GQOnd9J8LFSietY6Z4jUBzVoOoz8iAU84OF
h2HhAuiPw1ai0VnY38RTI+8kepGWVfGxfBWzwH9uIjeooIeaosVFvE8cmYUB4TSH
5dUyD0jHct2+8ceKEtIoFU/FfHq/mDaVnvcDCZXtIgitdMFQdMZaVehmObyhRdDD
4NQCs0gaI9AAgFj4L9QtkARzhQLNyRf87Kln+YU0lgCGr9HLg3rGO8q+Y4ppLsOd
unQZ6ZxPNGIfOApbPVf5hCe58EZwiWdHIMn9lPP6+F404y8NNugbQixBber+x536
WrZhFZLjEkhp7fFXf9r32rNPfb74X/U90Bdy4lzp3+X1ukh1BuMxA/EEhDoTOS3l
7ABvc7BYSQubQ2490OcdkIzUh3ZwDrakMVrbaTxUM2p24N6dB+ns2zptWCva6jzW
r8IWKIMxzxLPv5Kt3ePKcUdvkBU/smqujSczTzzSjIoR5QqQA6lN1ZRSnuHIWCvh
JEltkYnTAH41QJ6SAWO66GrrUESwN/cgZzL4JLEqz1Y=
-----END CERTIFICATE-----
"""


class _HaveringChainAdapter(HTTPAdapter):
    """HTTPAdapter that adds the missing Sectigo R36 intermediate to certifi."""

    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context(cafile=certifi.where())
        ctx.load_verify_locations(cadata=_HAVERING_INTERMEDIATE_CERT)
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)


class Source:
    def __init__(self, uprn: str | int):
        self._uprn: str = str(uprn).zfill(12)

    def fetch(self):
        payload = {
            "getCollectionByUprnAndDate": {
                "getCollectionByUprnAndDateInput": {
                    "uprn": self._uprn,
                    "nextCollectionFromDate": datetime.datetime.today().strftime(
                        "%Y/%m/%d"
                    ),
                }
            }
        }

        headers = {
            "Content-Type": "application/json",
            "Ocp-Apim-Trace": "true",
            "Ocp-Apim-Subscription-Key": "545bcf53c9094dfd980dd9da72b0514d",
        }
        with requests.Session() as session:
            session.mount("https://", _HaveringChainAdapter())
            r = session.post(API_URL, json=payload, headers=headers)
        data = r.json()

        entries = []

        for next_collection in data["getCollectionByUprnAndDateResponse"][
            "getCollectionByUprnAndDateResult"
        ]["Collections"]:
            collection_type = COLLECTION_MAP.get(
                next_collection["service"],
                {"waste_type": next_collection["service"], "icon": "mdi:trash-can"},
            )
            collection_date = next_collection["date"]
            entries.append(
                Collection(
                    date=datetime.datetime.strptime(
                        collection_date, "%d/%m/%Y %H:%M:%S"
                    ).date(),
                    t=collection_type["waste_type"],
                    icon=collection_type["icon"],
                )
            )

        return entries
