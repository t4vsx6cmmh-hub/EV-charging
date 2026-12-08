"""Partnere, som køberen kan få hjælp hos (test, lån, forsikring, garanti).

Princip: Rådgivningen er uafhængig. Partnere vælges EFTER vurderingen og kan
ikke påvirke dom, score eller pris. Provisionen vises altid ved partneren.

Partnerne står i en JSON-fil (se docs/partnere.eksempel.json):
[{"id": "testcenter", "kategori": "test", "navn": "…", "tekst": "…",
  "url": "https://…", "provision": "Vi får 300 kr., hvis du bestiller en test",
  "drivmiddel": ["el", "plugin"],      (valgfri: kun til disse biler)
  "saelger": ["privat"],               (valgfri)
  "min_alder": 3}]                     (valgfri: kun biler, der er mindst så gamle)
"""
import json
import re
from dataclasses import dataclass, field

KATEGORIER = {
    "test": "Uvildig test af bilen",
    "batteri": "Batteritest",
    "laan": "Billån",
    "forsikring": "Forsikring",
    "garanti": "Brugtvognsgaranti",
}


@dataclass(frozen=True)
class Partner:
    id: str
    kategori: str
    navn: str
    tekst: str
    url: str
    provision: str
    drivmiddel: tuple = field(default_factory=tuple)
    saelger: tuple = field(default_factory=tuple)
    min_alder: float = 0


def laes(sti):
    with open(sti, encoding="utf-8") as f:
        raa = json.load(f)
    if not isinstance(raa, list):
        raise ValueError("Partnerfilen skal være en liste")
    ud, ids = [], set()
    for i, p in enumerate(raa, 1):
        try:
            partner = Partner(
                id=str(p["id"]), kategori=str(p["kategori"]), navn=str(p["navn"]),
                tekst=str(p["tekst"]), url=str(p["url"]), provision=str(p["provision"]),
                drivmiddel=tuple(p.get("drivmiddel") or ()), saelger=tuple(p.get("saelger") or ()),
                min_alder=float(p.get("min_alder") or 0))
        except KeyError as e:
            raise ValueError(f"Partner nr. {i} mangler feltet {e}") from None
        if not re.fullmatch(r"[a-z0-9-]{2,40}", partner.id) or partner.id in ids:
            raise ValueError(f"Partner nr. {i}: id skal være unikt og bestå af a-z, 0-9 og -")
        if partner.kategori not in KATEGORIER:
            raise ValueError(f"Partner {partner.id}: ukendt kategori {partner.kategori!r}")
        if not partner.url.startswith("https://"):
            raise ValueError(f"Partner {partner.id}: url skal starte med https://")
        if not partner.provision.strip():
            raise ValueError(f"Partner {partner.id}: provisionen skal oplyses")
        ids.add(partner.id)
        ud.append(partner)
    return ud


def relevante(partnere, analyse):
    """De partnere, der passer til bilen. Påvirker ikke analysen."""
    bil = analyse["bil"]
    saelger = bil.get("saelger")
    ud = []
    for p in partnere:
        if p.drivmiddel and bil["drivmiddel"] not in p.drivmiddel:
            continue
        if p.saelger and saelger not in p.saelger:
            continue
        if bil["alder"] < p.min_alder:
            continue
        ud.append({"id": p.id, "kategori": KATEGORIER[p.kategori], "navn": p.navn,
                   "tekst": p.tekst, "provision": p.provision})
    return ud
