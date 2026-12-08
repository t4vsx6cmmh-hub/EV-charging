"""Rigtige prisdata: indlæsning, rensning og måling af prismodellens præcision.

Indlæsningen tager det format, data typisk har i virkeligheden:
- komma- eller semikolonsepareret CSV (Excel på dansk bruger semikolon)
- danske eller engelske kolonnenavne (pris/price/salgspris, årgang/year, …)
- tal som "189.000 kr." eller "1.234,5"
- mærke og model som fritekst ("Volkswagen", "Golf 1,5 TSI Life DSG") i stedet
  for katalogets nøgler
- en salgsdato, så bilens alder regnes på salgstidspunktet

Hver linje, der ikke kan bruges, tælles med en grund, så man kan se, hvor
meget af datasættet der faktisk bliver brugt.
"""
import csv
import io
import math
import random
import re
import statistics
import unicodedata
from datetime import date, datetime

from .katalog import KATALOG
from .prismodel import Z80, Annonce, Prismodel, alder_fra_aargang

# ---------- mærke/model som fritekst -> katalognøgle ----------
MAERKE_ALIAS = {
    "volkswagen": "vw", "vw": "vw", "skoda": "skoda", "škoda": "skoda",
    "citroen": "citroen", "citroën": "citroen", "mercedes-benz": "mercedes",
    "mercedes": "mercedes", "mg": "mg", "mg motor": "mg",
}
# (nøgle, mønster i modelteksten). Rækkefølgen betyder noget: mest specifikke først.
MODEL_MOENSTRE = [
    ("vw-up", r"\bup\b"), ("kia-picanto", r"picanto"), ("toyota-aygo", r"aygo"),
    ("dacia-sandero", r"sandero"), ("peugeot-208", r"\b208\b"), ("citroen-c3", r"\bc3\b(?!\s*aircross)"),
    ("vw-polo", r"\bpolo\b"), ("skoda-fabia", r"fabia"), ("ford-fiesta", r"fiesta"),
    ("renault-clio", r"\bclio\b"), ("hyundai-i20", r"\bi20\b"), ("toyota-yaris", r"\byaris\b(?!\s*cross)"),
    ("vw-golf", r"\bgolf\b"), ("skoda-octavia", r"octavia"), ("toyota-corolla", r"corolla"),
    ("peugeot-308", r"\b308\b"), ("kia-ceed", r"\bceed\b"), ("vw-passat", r"passat"),
    ("bmw-320d", r"\b320d\b"), ("audi-a4", r"\ba4\b"), ("nissan-qashqai", r"qashqai"),
    ("toyota-rav4", r"rav\s?4"), ("skoda-kodiaq", r"kodiaq"), ("ford-kuga-phev", r"\bkuga\b"),
    ("mitsubishi-outlander-phev", r"outlander"), ("volvo-xc60-t6", r"\bxc\s?60\b"),
    ("tesla-model-3", r"model\s?3"), ("tesla-model-y", r"model\s?y"),
    ("vw-id3", r"\bid\.?\s?3\b"), ("vw-id4", r"\bid\.?\s?4\b"), ("skoda-enyaq", r"enyaq"),
    ("kia-niro-ev", r"niro"), ("hyundai-kona-ev", r"\bkona\b"), ("nissan-leaf", r"\bleaf\b"),
    ("renault-zoe", r"\bzo[eé]\b"), ("polestar-2", r"^\s*2\b|polestar\s?2"),
    ("mg4", r"\bmg\s?4\b|^\s*4\b"), ("volvo-xc40-recharge", r"\bxc\s?40\b"),
]
DRIVMIDDEL_ALIAS = {
    "benzin": "benzin", "petrol": "benzin", "gasoline": "benzin",
    "diesel": "diesel",
    "hybrid": "hybrid", "hybrid (benzin)": "hybrid", "mild hybrid": "benzin",
    "plugin": "plugin", "plug-in": "plugin", "plug-in hybrid": "plugin", "phev": "plugin",
    "plugin-hybrid": "plugin", "plug-in-hybrid": "plugin",
    "el": "el", "elektrisk": "el", "electric": "el", "elbil": "el", "bev": "el",
}


# Modeller, der også findes uden el/plugin: kræver et tydeligt tegn i teksten
KRAEVER_TEGN = {"hyundai-kona-ev", "kia-niro-ev", "ford-kuga-phev", "mitsubishi-outlander-phev",
                "volvo-xc60-t6", "volvo-xc40-recharge",
                "skoda-octavia", "vw-passat", "skoda-kodiaq"}   # katalogets dieselmodeller
TEGN = [
    ("plugin", r"\bphev\b|plug-?in|recharge t\d|\bt[68]\b|\be-hybrid\b|\bgte\b"),
    ("el", r"\belectric\b|\bev\b|\bkwh\b|\be-(?!hybrid)\w|\belbil\b|\brecharge\b|\bpure electric\b"),
    ("diesel", r"\btdi\b|\bdci\b|\bcrdi\b|\bhdi\b|bluehdi|\bd\d?\b|\d{3}d\b|\bdiesel\b|\bd4\b|\bd5\b"),
    ("hybrid", r"\bhybrid\b|\bhev\b"),
]


def gaet_drivmiddel(tekst):
    t = _norm(tekst)
    for navn, moenster in TEGN:
        if re.search(moenster, t):
            return navn
    return None


def _norm(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower().strip()
    return re.sub(r"\s+", " ", s)


def drivmiddel(tekst):
    t = _norm(tekst)
    return DRIVMIDDEL_ALIAS.get(t) if t else None


def find_model(maerke, model="", drivmiddel_tekst=None):
    """Find katalognøglen for et mærke og en modeltekst. Returnerer None, hvis
    bilen ikke findes i kataloget (fx en diesel-Golf, når kataloget har benzin)."""
    tekst = _norm(model)
    if tekst in KATALOG:
        return tekst
    m = _norm(maerke)
    m = MAERKE_ALIAS.get(m, m)
    if not m:
        # mærket står nogle gange først i modelteksten ("VW Golf 1.5 TSI")
        foerste, _, rest = tekst.partition(" ")
        m, tekst = MAERKE_ALIAS.get(foerste, foerste), rest
    if not m:
        return None
    d = drivmiddel(drivmiddel_tekst) if drivmiddel_tekst else None
    d = d or gaet_drivmiddel(tekst)
    for noegle, moenster in MODEL_MOENSTRE:
        k = KATALOG[noegle]
        if MAERKE_ALIAS.get(_norm(k.maerke), _norm(k.maerke)) != m:
            continue
        if not re.search(moenster, tekst):
            continue
        if d and d != k.drivmiddel:
            return None
        if not d and noegle in KRAEVER_TEGN:
            return None
        return noegle
    return None


# ---------- tal og kolonner ----------
KOLONNER = {
    "model": ("model", "modelnavn", "variant", "nøgle", "noegle"),
    "maerke": ("mærke", "maerke", "make", "brand", "fabrikat"),
    "aargang": ("årgang", "aargang", "year", "modelår", "modelaar", "model_year"),
    "foerste_reg": ("første registrering", "foerste_registrering", "1. reg.", "første reg.",
                    "first_registration", "registreringsdato"),
    "km": ("km", "kilometer", "km-stand", "kmstand", "kilometerstand", "mileage", "odometer"),
    "pris": ("pris", "price", "salgspris", "handelspris", "kontantpris", "solgt for", "pris_betalt"),
    "drivmiddel": ("drivmiddel", "brændstof", "braendstof", "fuel", "fuel_type"),
    "ejere": ("ejere", "antal ejere", "owners"),
    "dato": ("dato", "salgsdato", "solgt", "date", "sale_date", "annoncedato"),
}


def tal(v):
    """'189.000 kr.' -> 189000.0, '1.234,5' -> 1234.5, '' -> None."""
    s = _norm(v).replace("kr.", "").replace("kr", "").replace("km", "").replace(" ", "")
    if not s:
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".") if len(s.split(",")[-1]) != 3 else s.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def dato(v):
    s = _norm(v)
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%Y", "%Y-%m", "%m/%Y", "%Y"):
        try:
            return datetime.strptime(s[:10] if fmt == "%Y-%m-%d" else s, fmt).date()
        except ValueError:
            continue
    return None


def _kolonne_map(felter):
    normale = {_norm(f): f for f in felter if f}
    ud = {}
    for navn, aliaser in KOLONNER.items():
        for a in aliaser:
            if a in normale:
                ud[navn] = normale[a]
                break
    return ud


def laes_annoncer(sti_eller_tekst, idag=None):
    """Læs annoncer/handler. Returnerer (annoncer, rapport)."""
    idag = idag or date.today()
    if "\n" in str(sti_eller_tekst):
        raa = str(sti_eller_tekst)
    else:
        with open(sti_eller_tekst, encoding="utf-8-sig", newline="") as f:
            raa = f.read()
    try:
        dialekt = csv.Sniffer().sniff(raa[:4096], delimiters=",;\t")
    except csv.Error:
        dialekt = csv.excel
    laeser = csv.DictReader(io.StringIO(raa), dialect=dialekt)
    kol = _kolonne_map(laeser.fieldnames or [])
    rapport = {"laest": 0, "brugt": 0, "sprunget": {}, "kolonner": kol}

    def spring(grund):
        rapport["sprunget"][grund] = rapport["sprunget"].get(grund, 0) + 1

    if "pris" not in kol or "km" not in kol or not ({"aargang", "foerste_reg"} & set(kol)):
        raise ValueError("Filen skal have kolonner for pris, km og årgang (eller første "
                         f"registrering). Fandt: {', '.join(laeser.fieldnames or [])}")
    if "model" not in kol:
        raise ValueError("Filen skal have en kolonne med model (og gerne mærke)")

    set_ = set()
    ud = []
    for r in laeser:
        rapport["laest"] += 1
        g = lambda n: r.get(kol[n]) if n in kol else None
        noegle = find_model(g("maerke") or "", g("model") or "", g("drivmiddel"))
        if not noegle:
            spring("model ikke i kataloget")
            continue
        pris, km = tal(g("pris")), tal(g("km"))
        if not pris or km is None:
            spring("mangler pris eller km")
            continue
        salg = dato(g("dato")) or idag
        aargang = tal(g("aargang"))
        reg = dato(g("foerste_reg"))
        if reg:
            alder = max(0.25, (salg - reg).days / 365.25)
        elif aargang and 1990 <= aargang <= salg.year + 1:
            alder = alder_fra_aargang(int(aargang), salg)
        else:
            spring("mangler årgang")
            continue
        nypris = KATALOG[noegle].nypris
        if not (5000 <= pris <= 1.6 * nypris) or not (0 <= km <= 600000) or alder > 25:
            spring("urealistisk pris, km eller alder")
            continue
        noeglen = (noegle, round(alder, 1), int(km), int(pris))
        if noeglen in set_:
            spring("dublet")
            continue
        set_.add(noeglen)
        ejere = tal(g("ejere"))
        ud.append(Annonce(noegle, alder, int(km), int(pris), int(ejere) if ejere else 1))
    rapport["brugt"] = len(ud)
    return ud, rapport


# ---------- måling af præcision ----------
def _basislinje(train):
    """Simpel sammenligning: medianprisen for samme model og samme alder (afrundet)."""
    grupper = {}
    for a in train:
        grupper.setdefault((a.noegle, round(a.alder)), []).append(a.pris)
        grupper.setdefault((a.noegle, None), []).append(a.pris)
    return lambda a: statistics.median(grupper.get((a.noegle, round(a.alder)))
                                       or grupper.get((a.noegle, None)) or [a.pris])


def _alderbaand(alder):
    for graense, navn in ((2, "0-2 år"), (4, "2-4 år"), (7, "4-7 år"), (10, "7-10 år")):
        if alder < graense:
            return navn
    return "10+ år"


def evaluer(annoncer, k=5, seed=1):
    """K-fold krydsvalidering: hver annonce forudsiges af en model, der ikke har set den."""
    if len(annoncer) < 100:
        raise ValueError("Der skal mindst være 100 annoncer for at måle præcisionen")
    idx = list(range(len(annoncer)))
    random.Random(seed).shuffle(idx)
    raekker = []
    for fold in range(k):
        test_i = set(idx[fold::k])
        train = [annoncer[i] for i in idx if i not in test_i]
        test = [annoncer[i] for i in idx if i in test_i]
        pm = Prismodel().tilpas(train)
        basis = _basislinje(train)
        for a in test:
            mu = pm._estimat_log(a.noegle, a.alder, a.km)
            raekker.append({
                "a": a,
                "fejl": math.exp(mu) / a.pris - 1,                  # + = modellen gætter for højt
                "basis_fejl": basis(a) / a.pris - 1,
                "inde": abs(math.log(a.pris) - mu) <= Z80 * pm.sigma,
            })

    def opsummer(rr):
        absf = [abs(r["fejl"]) for r in rr]
        return {
            "n": len(rr),
            "median_fejl_pct": round(100 * statistics.median(absf), 1),
            "middel_fejl_pct": round(100 * statistics.mean(absf), 1),
            "skaevhed_pct": round(100 * statistics.median(r["fejl"] for r in rr), 1),
            "interval_daekning_pct": round(100 * sum(r["inde"] for r in rr) / len(rr), 1),
            "basislinje_median_fejl_pct": round(100 * statistics.median(abs(r["basis_fejl"]) for r in rr), 1),
        }

    def grupper(noegle_fn):
        g = {}
        for r in raekker:
            g.setdefault(noegle_fn(r["a"]), []).append(r)
        return {k_: opsummer(v) for k_, v in sorted(g.items())}

    return {
        "samlet": opsummer(raekker),
        "pr_model": grupper(lambda a: a.noegle),
        "pr_alder": grupper(lambda a: _alderbaand(a.alder)),
        "pr_drivmiddel": grupper(lambda a: KATALOG[a.noegle].drivmiddel),
        "folds": k,
    }


def _pct(v, fortegn=False):
    return (f"{v:+.1f}" if fortegn else f"{v:.1f}").replace(".", ",") + " %"


def rapport_tekst(ev, indlaesning=None, maal_pct=8.0):
    """Læsbar rapport (markdown) over præcisionen."""
    s = ev["samlet"]
    linjer = ["# Prismodellens præcision", ""]
    if indlaesning:
        sprunget = ", ".join(f"{v} {k}" for k, v in indlaesning["sprunget"].items()) or "ingen"
        linjer += [f"Indlæst {indlaesning['laest']} linjer, brugt {indlaesning['brugt']}. "
                   f"Sprunget over: {sprunget}.", ""]
    ok = s["median_fejl_pct"] <= maal_pct
    linjer += [
        f"**Median fejl: {_pct(s['median_fejl_pct'])}** (mål: under {_pct(maal_pct)}) – "
        + ("målet er nået." if ok else "målet er IKKE nået."),
        f"Simpel sammenligning (median for samme model og alder): {_pct(s['basislinje_median_fejl_pct'])}.",
        f"80 %-intervallet ramte {_pct(s['interval_daekning_pct'])} af bilerne (bør være tæt på 80 %).",
        f"Skævhed: {_pct(s['skaevhed_pct'], True)} (positiv = modellen gætter for højt).",
        f"Målt med {ev['folds']}-fold krydsvalidering på {s['n']} biler.", "",
    ]
    for titel, noegle in (("Pr. model", "pr_model"), ("Pr. alder", "pr_alder"),
                          ("Pr. drivmiddel", "pr_drivmiddel")):
        linjer += [f"## {titel}", "", "| | Biler | Median fejl | Skævhed | I interval | Sammenligning |",
                   "|---|---:|---:|---:|---:|---:|"]
        for navn, r in ev[noegle].items():
            advar = " ⚠" if r["n"] >= 20 and r["median_fejl_pct"] > maal_pct * 1.5 else ""
            linjer.append(f"| {navn}{advar} | {r['n']} | {_pct(r['median_fejl_pct'])} | "
                          f"{_pct(r['skaevhed_pct'], True)} | {_pct(r['interval_daekning_pct'])} | "
                          f"{_pct(r['basislinje_median_fejl_pct'])} |")
        linjer.append("")
    linjer.append("⚠ = mindst 20 biler og over 1,5 × målet: modellen skal forbedres for denne gruppe.")
    return "\n".join(linjer)
