"""Opslag på nummerplade: henter bilens data, så køberen ikke skal taste dem.

Motorregistret (DMR) har ingen åben API til opslag på enkelte biler. Data skal
derfor komme fra en dataleverandør (historikrapporter, forsikrings- eller
forhandlerdata). Koden her er bygget, så leverandøren kan skiftes:

- DemoUdbyder: et par opdigtede testplader (DEMO01 … DEMO05), tydeligt markeret
  som demo. Bruges, når der ikke er sat en leverandør op.
- HTTPUdbyder: kalder leverandørens API. Sæt
      BILRAADGIVER_OPSLAG_URL    fx https://api.leverandoer.dk/v1/koeretoej/{plade}
      BILRAADGIVER_OPSLAG_NOEGLE API-nøglen (sendes som "Authorization: Bearer …")
  Svaret skal have formatet i Koeretoej.fra_json (ellers skrives en lille
  oversætter til den konkrete leverandør).

Opslag koster typisk penge pr. kald, så svar gemmes i hukommelsen et døgn.
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from dataclasses import asdict, dataclass, field

from .data import find_model

STANDARD = re.compile(r"^[A-ZÆØÅ]{2}\d{5}$")
PERSONLIG = re.compile(r"^[A-ZÆØÅ0-9]{2,7}$")


class OpslagFejl(Exception):
    def __init__(self, tekst, status=400):
        super().__init__(tekst)
        self.status = status


def normaliser_plade(tekst):
    """'ab 12 345' -> 'AB12345'. Kaster OpslagFejl ved ugyldig nummerplade."""
    p = re.sub(r"[\s\-.]", "", str(tekst or "")).upper()
    if not (STANDARD.match(p) or (PERSONLIG.match(p) and re.search(r"[A-ZÆØÅ]", p))):
        raise OpslagFejl("Det ligner ikke en dansk nummerplade (fx AB 12 345)")
    return p


@dataclass
class Koeretoej:
    nummerplade: str
    maerke: str
    model: str
    drivmiddel: str = ""
    aargang: int = None
    foerste_registrering: str = ""
    syn: list = field(default_factory=list)      # [{"dato": "2024-05-02", "km": 52000, "resultat": "godkendt"}]
    ejerafgift_aar: int = None
    kilde: str = ""
    demo: bool = False

    @classmethod
    def fra_json(cls, d, plade, kilde):
        """Normaliseret format fra leverandøren."""
        syn = []
        for s in d.get("syn") or []:
            try:
                syn.append({"dato": str(s.get("dato", ""))[:10], "km": int(s["km"]),
                            "resultat": str(s.get("resultat", ""))[:40]})
            except (KeyError, TypeError, ValueError):
                continue
        aargang = d.get("aargang")
        if not aargang and d.get("foerste_registrering"):
            aargang = int(str(d["foerste_registrering"])[:4])
        return cls(nummerplade=plade, maerke=str(d.get("maerke", "")), model=str(d.get("model", "")),
                   drivmiddel=str(d.get("drivmiddel", "")), aargang=int(aargang) if aargang else None,
                   foerste_registrering=str(d.get("foerste_registrering", ""))[:10],
                   syn=sorted(syn, key=lambda s: s["dato"]),
                   ejerafgift_aar=int(d["ejerafgift_aar"]) if d.get("ejerafgift_aar") else None,
                   kilde=kilde)

    def til_felter(self):
        """Felter til formularen (kun dem, der kendes)."""
        felter = {
            "model": find_model(self.maerke, self.model, self.drivmiddel),
            "aargang": self.aargang,
            "synsaflaesninger": [s["km"] for s in self.syn],
            "ejerafgift_aar": self.ejerafgift_aar,
        }
        return {k: v for k, v in felter.items() if v not in (None, [], "")}

    def som_dict(self):
        d = asdict(self)
        d["felter"] = self.til_felter()
        d["navn"] = f"{self.maerke} {self.model}".strip()
        return d


_DEMO = {
    "DEMO01": dict(maerke="Tesla", model="Model 3 Long Range", drivmiddel="El", aargang=2021,
                   syn=[{"dato": "2025-04-10", "km": 61000, "resultat": "godkendt"}], ejerafgift_aar=760),
    "DEMO02": dict(maerke="Volkswagen", model="Golf 1,5 TSI", drivmiddel="Benzin", aargang=2018,
                   syn=[{"dato": "2022-06-01", "km": 58000, "resultat": "godkendt"},
                        {"dato": "2024-06-12", "km": 97000, "resultat": "godkendt med fejl"}],
                   ejerafgift_aar=1460),
    "DEMO03": dict(maerke="Toyota", model="Corolla 1,8 Hybrid", drivmiddel="Hybrid", aargang=2020,
                   syn=[{"dato": "2024-03-03", "km": 64000, "resultat": "godkendt"}], ejerafgift_aar=760),
    "DEMO04": dict(maerke="Nissan", model="Leaf 40 kWh", drivmiddel="El", aargang=2019,
                   syn=[{"dato": "2023-05-20", "km": 52000, "resultat": "godkendt"},
                        {"dato": "2025-05-28", "km": 81000, "resultat": "godkendt"}], ejerafgift_aar=760),
    "DEMO05": dict(maerke="Skoda", model="Octavia Combi 2,0 TDI", drivmiddel="Diesel", aargang=2017,
                   syn=[{"dato": "2021-08-15", "km": 112000, "resultat": "godkendt"},
                        {"dato": "2023-08-30", "km": 168000, "resultat": "godkendt"}], ejerafgift_aar=3640),
}


class DemoUdbyder:
    navn = "demo"

    def slaa_op(self, plade):
        if plade not in _DEMO:
            raise OpslagFejl("Ingen dataleverandør er sat op. I demoen kan du prøve "
                             + ", ".join(_DEMO), 404)
        k = Koeretoej.fra_json(_DEMO[plade], plade, "demo")
        k.demo = True
        return k


class HTTPUdbyder:
    def __init__(self, url_skabelon, noegle="", timeout=15):
        if not url_skabelon.startswith("https://"):
            raise ValueError("BILRAADGIVER_OPSLAG_URL skal starte med https://")
        if "{plade}" not in url_skabelon:
            raise ValueError("BILRAADGIVER_OPSLAG_URL skal indeholde {plade}")
        self.url, self.noegle, self.timeout = url_skabelon, noegle, timeout
        self.navn = urllib.parse.urlsplit(url_skabelon).netloc

    def slaa_op(self, plade):
        url = self.url.replace("{plade}", urllib.parse.quote(plade))
        hdr = {"Accept": "application/json", "User-Agent": "bilraadgiver"}
        if self.noegle:
            hdr["Authorization"] = "Bearer " + self.noegle
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=self.timeout) as r:
                d = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise OpslagFejl("Nummerpladen blev ikke fundet", 404) from None
            raise OpslagFejl(f"Opslaget fejlede (HTTP {e.code} fra {self.navn})", 502) from None
        except (urllib.error.URLError, TimeoutError, ValueError):
            raise OpslagFejl(f"Kunne ikke hente data fra {self.navn}", 502) from None
        return Koeretoej.fra_json(d, plade, self.navn)


class Opslag:
    """Udbyder + cache. Den samme plade slås kun op én gang i døgnet."""

    def __init__(self, udbyder, cache_sek=86400, max_cache=1000):
        self.udbyder = udbyder
        self.cache_sek, self.max_cache = cache_sek, max_cache
        self._cache = OrderedDict()

    def slaa_op(self, tekst):
        plade = normaliser_plade(tekst)
        hit = self._cache.get(plade)
        if hit and time.time() - hit[0] < self.cache_sek:
            return hit[1]
        k = self.udbyder.slaa_op(plade)
        self._cache[plade] = (time.time(), k)
        while len(self._cache) > self.max_cache:
            self._cache.popitem(last=False)
        return k


def fra_miljoe():
    url = os.environ.get("BILRAADGIVER_OPSLAG_URL", "").strip()
    if url:
        return Opslag(HTTPUdbyder(url, os.environ.get("BILRAADGIVER_OPSLAG_NOEGLE", "")))
    return Opslag(DemoUdbyder())
