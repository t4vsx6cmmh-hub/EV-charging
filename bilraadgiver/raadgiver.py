"""Købsrådgiveren: samler prismodel, risikotjek og totaløkonomi til en vurdering."""
from dataclasses import dataclass, field
from datetime import date

from .katalog import ejerafgift_aar, find
from .prismodel import alder_fra_aargang

KRITISK, ADVARSEL, INFO, PLUS = "kritisk", "advarsel", "info", "plus"

STANDARD_PRISER = {
    "benzin_kr_l": 13.5,
    "diesel_kr_l": 12.5,
    "el_kr_kwh": 2.2,        # blanding af hjemmeladning og lidt lynladning
}
FORSIKRING_PCT = {"mini": 0.030, "lille": 0.028, "mellem": 0.027, "stor": 0.026, "suv": 0.026}
FORSIKRING_MIN = 4500
SERVICE_BASIS = {"mini": 3000, "lille": 3500, "mellem": 4500, "stor": 6500, "suv": 6000}


class Inputfejl(ValueError):
    pass


@dataclass
class Bil:
    model: str
    aargang: int
    km: int
    pris: int
    ejere: int = 1
    servicebog: str = "fuld"         # fuld | delvis | ingen
    saelger: str = "forhandler"      # forhandler | privat
    synsaflaesninger: list = field(default_factory=list)   # km ved tidligere syn, ældste først
    skade: bool = False
    importeret: bool = False
    batteri_soh: float = None        # elbil/plugin: batteriets sundhed i %
    km_aar_fremover: int = 15000
    ejertid_aar: int = 3
    ejerafgift_aar: int = None       # den rigtige afgift, fx fra nummerpladeopslag

    @classmethod
    def fra_dict(cls, d):
        def tal(navn, typ=int, kraevet=True, mini=None, maks=None):
            v = d.get(navn)
            if v in (None, ""):
                if kraevet:
                    raise Inputfejl(f"Feltet '{navn}' mangler")
                return None
            try:
                v = typ(v)
            except (TypeError, ValueError):
                raise Inputfejl(f"Feltet '{navn}' skal være et tal") from None
            if (mini is not None and v < mini) or (maks is not None and v > maks):
                raise Inputfejl(f"Feltet '{navn}' skal ligge mellem {mini} og {maks}")
            return v

        model = str(d.get("model") or "")
        try:
            find(model)
        except KeyError as e:
            raise Inputfejl(str(e)) from None
        idag = date.today()
        syn = d.get("synsaflaesninger") or []
        if isinstance(syn, str):
            syn = [s for s in syn.replace(";", ",").split(",") if s.strip()]
        try:
            syn = [int(float(str(s).replace(".", "").strip())) for s in syn]
        except ValueError:
            raise Inputfejl("Synsaflæsninger skal være km-tal adskilt af komma") from None
        servicebog = d.get("servicebog") or "fuld"
        saelger = d.get("saelger") or "forhandler"
        if servicebog not in ("fuld", "delvis", "ingen"):
            raise Inputfejl("servicebog skal være fuld, delvis eller ingen")
        if saelger not in ("forhandler", "privat"):
            raise Inputfejl("saelger skal være forhandler eller privat")
        return cls(
            model=model,
            aargang=tal("aargang", int, mini=1990, maks=idag.year + 1),
            km=tal("km", int, mini=0, maks=1500000),
            pris=tal("pris", int, mini=1000, maks=10000000),
            ejere=tal("ejere", int, False, 1, 30) or 1,
            servicebog=servicebog,
            saelger=saelger,
            synsaflaesninger=syn,
            skade=bool(d.get("skade")),
            importeret=bool(d.get("importeret")),
            batteri_soh=tal("batteri_soh", float, False, 30, 100),
            km_aar_fremover=tal("km_aar_fremover", int, False, 1000, 100000) or 15000,
            ejertid_aar=tal("ejertid_aar", int, False, 1, 10) or 3,
            ejerafgift_aar=tal("ejerafgift_aar", int, False, 0, 100000),
        )


def kr(x):
    """1234567 -> '1.234.567' (dansk tusindtalsseparator)."""
    return f"{x:,.0f}".replace(",", ".")


def dec(x, n=2):
    return f"{x:.{n}f}".replace(".", ",")


def _gaelder(o, alder, km):
    if not o.alder_min and not o.km_min:
        return True
    return bool((o.alder_min and alder >= o.alder_min) or (o.km_min and km >= o.km_min))


def _flag(niveau, titel, tekst):
    return {"niveau": niveau, "titel": titel, "tekst": tekst}


def forventet_soh(model, alder, km):
    """Typisk batterisundhed (%) for alder og km – groft skøn."""
    pr_aar = 3.0 if not model.batteri_aktiv_koeling else 1.6
    return max(60.0, 100.0 - pr_aar * alder - 2.0 * km / 100000)


def risikotjek(bil, model, alder, estimat):
    flag = []
    km_aar = bil.km / max(alder, 0.5)
    typisk = 22000 if model.drivmiddel == "diesel" else 15000

    # Kilometertæller mod synsrapporter
    tidligere = [s for s in bil.synsaflaesninger if s > 0]
    if tidligere:
        if bil.km < max(tidligere):
            flag.append(_flag(KRITISK, "Kilometertælleren kan være skruet tilbage",
                              f"Bilen viser {kr(bil.km)} km, men et tidligere syn har registreret "
                              f"{kr(max(tidligere))} km. Køb ikke bilen, før det er forklaret og dokumenteret."))
        elif any(b < a for a, b in zip(tidligere, tidligere[1:])):
            flag.append(_flag(KRITISK, "Synsrapporterne hænger ikke sammen",
                              "Km-tallet falder mellem to syn. Det tyder på en udskiftet eller "
                              "manipuleret kilometertæller."))
        else:
            flag.append(_flag(PLUS, "Km-tallet stemmer med synsrapporterne",
                              "Km-tallet er steget jævnt fra syn til syn."))
    elif alder >= 4:
        flag.append(_flag(INFO, "Tjek synsrapporterne",
                          "Slå bilen op på motorregister.skat.dk, og sammenlign km ved hvert syn "
                          "med tælleren. Indtast dem her for at få dem tjekket."))

    if alder >= 3 and km_aar < 4000:
        flag.append(_flag(ADVARSEL, "Meget få km for alderen",
                          f"Kun ca. {kr(km_aar)} km om året. Det kan være ægte, men bed om "
                          "dokumentation (servicebog, synsrapporter)."))
    elif km_aar > typisk * 1.8:
        flag.append(_flag(ADVARSEL, "Mange km om året",
                          f"Ca. {kr(km_aar)} km om året, hvor {kr(typisk)} er typisk. Bilen har "
                          "sikkert kørt meget på motorvej. Det er mindre slid end bykørsel, men "
                          "slid på undervogn og bremser skal tjekkes."))

    # Pris
    afvig = (bil.pris - estimat["pris"]) / estimat["pris"]
    if afvig < -0.25:
        flag.append(_flag(KRITISK, "Prisen er mistænkeligt lav",
                          f"{-afvig:.0%} under den forventede pris. Det kan være svindel (fx "
                          "forudbetaling, kopierede annoncer), skjulte skader eller manglende "
                          "registreringsafgift. Se bilen, før du betaler noget."))
    elif bil.pris > estimat["hoej"]:
        flag.append(_flag(ADVARSEL, "Prisen er høj",
                          f"{afvig:.0%} over den forventede pris og over prisintervallet. Der er "
                          "plads til at forhandle."))
    elif bil.pris < estimat["lav"]:
        flag.append(_flag(PLUS, "Prisen er god", f"{-afvig:.0%} under den forventede pris."))

    # Historik
    if bil.servicebog == "ingen":
        flag.append(_flag(ADVARSEL, "Ingen servicehistorik",
                          "Uden servicebog ved du ikke, om bilen er vedligeholdt, og det kan "
                          "ophæve en fabriksgaranti. Træk prisen ned, eller få bilen testet."))
    elif bil.servicebog == "delvis":
        flag.append(_flag(INFO, "Delvis servicehistorik",
                          "Spørg til de manglende service, og find ud af, om de er lavet uden "
                          "for mærkeværksted."))
    forventede_ejere = 1 + alder / 4
    if bil.ejere > forventede_ejere + 1.5:
        flag.append(_flag(ADVARSEL, "Mange tidligere ejere",
                          f"{bil.ejere} ejere på {alder:.0f} år. Spørg, hvorfor bilen er skiftet "
                          "så ofte."))
    if bil.skade:
        flag.append(_flag(ADVARSEL, "Bilen har været skadet",
                          "Få skaden og reparationen dokumenteret, og lad et værksted tjekke "
                          "karrosseri og opretning."))
    if bil.importeret:
        flag.append(_flag(ADVARSEL, "Brugtimporteret bil",
                          "Tjek at registreringsafgiften er betalt, og få historikken fra "
                          "udlandet (km, skader) med en historikrapport på stelnummeret."))
    if bil.saelger == "privat":
        flag.append(_flag(INFO, "Privat sælger",
                          "Ved køb fra privat har du ikke den samme reklamationsret som ved køb "
                          "hos forhandler (24 måneder). Få en uvildig test, og skriv en "
                          "slutseddel."))

    # Batteri
    if model.drivmiddel in ("el", "plugin"):
        forventet = forventet_soh(model, alder, bil.km)
        if bil.batteri_soh is None:
            flag.append(_flag(ADVARSEL if model.drivmiddel == "el" else INFO,
                              "Batteriets sundhed er ukendt",
                              f"For en bil som denne er typisk ca. {forventet:.0f}% af "
                              "batterikapaciteten tilbage. Bed om en batteritest (SoH)."))
        elif bil.batteri_soh < forventet - 5:
            flag.append(_flag(ADVARSEL if bil.batteri_soh >= 70 else KRITISK,
                              "Batteriet er mere slidt end normalt",
                              f"{bil.batteri_soh:.0f}% mod forventet ca. {forventet:.0f}%. "
                              "Rækkevidden er kortere, og gensalgsværdien bliver lavere."))
        else:
            flag.append(_flag(PLUS, "Batteriet er i god stand",
                              f"{bil.batteri_soh:.0f}% (forventet ca. {forventet:.0f}%)."))

    # Modelspecifikke opmærksomhedspunkter
    for o in model.opmaerksomheder:
        if _gaelder(o, alder, bil.km):
            flag.append(_flag(INFO, f"Kendt for {model.navn}", o.tekst))
    return flag


def totaloekonomi(bil, model, alder, prismodel, priser=None):
    """Hvad bilen koster om året i ejertiden (værditab, energi, afgift, forsikring, service)."""
    priser = {**STANDARD_PRISER, **(priser or {})}
    n = bil.ejertid_aar
    km_slut = bil.km + bil.km_aar_fremover * n
    restvaerdi = prismodel.estimat(bil.model, alder + n, km_slut)["pris"]
    vaerditab = max(0, bil.pris - restvaerdi) / n

    if model.drivmiddel == "el":
        energi = bil.km_aar_fremover * model.forbrug / 100 * priser["el_kr_kwh"]
    elif model.drivmiddel == "plugin":
        # antag halvdelen af km på el (ca. 17 kWh/100 km) og resten på benzin (ca. 6,5 l)
        energi = (bil.km_aar_fremover * 0.5 * 17 / 100 * priser["el_kr_kwh"]
                  + bil.km_aar_fremover * 0.5 * 6.5 / 100 * priser["benzin_kr_l"])
    else:
        kr_l = priser["diesel_kr_l"] if model.drivmiddel == "diesel" else priser["benzin_kr_l"]
        energi = bil.km_aar_fremover * model.forbrug / 100 * kr_l

    forsikring = max(FORSIKRING_MIN, FORSIKRING_PCT[model.segment] * bil.pris)
    gns_alder = alder + n / 2
    alder_faktor = 1.0 + max(0.0, gns_alder - 3) * 0.12
    pal_faktor = 1.0 + (3 - model.palidelighed) * 0.15
    el_faktor = 0.7 if model.drivmiddel == "el" else 1.0
    km_faktor = 0.6 + 0.4 * bil.km_aar_fremover / 15000
    service = SERVICE_BASIS[model.segment] * alder_faktor * pal_faktor * el_faktor * km_faktor
    afgift = bil.ejerafgift_aar if bil.ejerafgift_aar is not None else ejerafgift_aar(model)

    poster = {
        "vaerditab": round(vaerditab, -2),
        "energi": round(energi, -2),
        "forsikring": round(forsikring, -2),
        "service_reparation": round(service, -2),
        "ejerafgift": round(afgift, -2),
    }
    total = sum(poster.values())
    return {
        "aar": n,
        "km_aar": bil.km_aar_fremover,
        "restvaerdi": restvaerdi,
        "pr_aar": poster,
        "total_pr_aar": total,
        "pr_maaned": round(total / 12, -1),
        "kr_pr_km": round(total / bil.km_aar_fremover, 2),
        "ejerafgift_kilde": "oplyst" if bil.ejerafgift_aar is not None else "skøn",
    }


def forhandling(bil, estimat):
    maal = min(bil.pris, round(estimat["pris"] * 0.97, -3))
    aabning = min(bil.pris, round(min(maal, estimat["pris"]) * 0.92, -3))
    graense = min(bil.pris, round(estimat["hoej"], -3))
    return {
        "aabningsbud": aabning,
        "maalpris": maal,
        "smertegraense": max(graense, maal),
        "argumenter": [],
    }


def tjekliste(model, bil):
    punkter = [
        "Slå bilen op på motorregister.skat.dk: synsrapporter, km og om der er gæld i bilen",
        "Tjek at stelnummeret i registreringsattesten passer med bilen",
        "Prøvekør både i by og på motorvej, med kold motor fra start",
        "Se servicebogen og fakturaer igennem",
        "Lav en skriftlig slutseddel med km, pris og kendte fejl",
    ]
    if model.drivmiddel in ("el", "plugin"):
        punkter += [
            "Få en batteritest (SoH), fx FDM's elbiltest eller en Aviloo-test",
            "Prøv både hjemmeladning (AC) og lynladning (DC), og se ladeeffekten",
            "Tjek at ladekablet (type 2) følger med",
        ]
    else:
        punkter += [
            "Start motoren kold, og lyt efter rasl og banken",
            "Tjek for olieudsivning og blå/hvid røg fra udstødningen",
        ]
    if model.drivmiddel == "diesel":
        punkter.append("Få læst fejlkoder for partikelfilter og AdBlue")
    if bil.saelger == "privat" or bil.pris >= 75000:
        punkter.append("Overvej en uvildig brugtbiltest (fx FDM). Den koster ca. 3.500-4.100 kr.")
    return punkter


def vurder(bil, prismodel, idag=None, priser=None):
    idag = idag or date.today()
    model = find(bil.model)
    alder = alder_fra_aargang(bil.aargang, idag)
    estimat = prismodel.estimat(bil.model, alder, bil.km)
    percentil = prismodel.percentil(bil.model, alder, bil.km, bil.pris)
    flag = risikotjek(bil, model, alder, estimat)
    tco = totaloekonomi(bil, model, alder, prismodel, priser)
    forh = forhandling(bil, estimat)

    # Score 0-100: bilen selv (stand, historik, model) plus prisen
    afvig = (bil.pris - estimat["pris"]) / estimat["pris"]
    straf = {KRITISK: 35, ADVARSEL: 8, INFO: 0, PLUS: -3}
    bilen = 65.0 + (model.palidelighed - 3) * 4 - sum(
        straf[f["niveau"]] for f in flag if f["titel"] != "Prisen er høj")
    prisdel = max(-30.0, min(20.0, -afvig * 100))
    if afvig < -0.25:
        prisdel -= 20        # for billigt er en risiko, ikke en gave
    score = int(max(0, min(100, round(bilen + prisdel - (8 if afvig > 0 and bil.pris > estimat["hoej"] else 0)))))

    kritiske = [f for f in flag if f["niveau"] == KRITISK]
    if kritiske:
        dom, farve = "Stop – få afklaret først", "roed"
    elif score < 60 and bilen >= 60 and afvig > 0:
        # Bilen er fin – det er kun prisen, der er for høj
        dom, farve = "God bil, men for dyr – forhandl", "gul"
    elif score >= 75:
        dom, farve = "Godt køb", "groen"
    elif score >= 60:
        dom, farve = "Fornuftigt køb", "groen"
    elif score >= 45:
        dom, farve = "Forhandl prisen ned", "gul"
    else:
        dom, farve = "Fravælg – find en bedre bil", "roed"

    if bil.pris > forh["maalpris"]:
        forh["argumenter"].append(
            f"Tilsvarende biler handles typisk omkring {kr(estimat['pris'])} kr.")
    for f in flag:
        if f["niveau"] in (ADVARSEL, KRITISK) and f["titel"] != "Prisen er høj":
            forh["argumenter"].append(f["titel"])

    return {
        "bil": {
            "navn": model.navn, "noegle": model.noegle, "drivmiddel": model.drivmiddel,
            "segment": model.segment, "aargang": bil.aargang, "alder": round(alder, 1),
            "km": bil.km, "pris": bil.pris, "nypris": model.nypris,
            "palidelighed": model.palidelighed, "saelger": bil.saelger,
        },
        "dom": dom,
        "farve": farve,
        "score": score,
        "pris": {
            **estimat,
            "afvigelse_pct": round(afvig * 100, 1),
            "percentil": percentil,
            "sammenlignelige": prismodel.sammenlignelige(bil.model, alder, bil.km),
            "datagrundlag_model": prismodel.antal_for_model(bil.model),
        },
        "flag": flag,
        "totaloekonomi": tco,
        "forhandling": forh,
        "tjekliste": tjekliste(model, bil),
        "prismodel": prismodel.info(),
    }


def kort_resume(a):
    """Regelbaseret forklaring – bruges når AI-rådgiveren ikke er tilgængelig."""
    p = a["pris"]
    linjer = [f"{a['dom']} (score {a['score']}/100)."]
    if abs(p["afvigelse_pct"]) < 2:
        linjer.append(f"Prisen er på niveau med, hvad tilsvarende biler typisk handles til "
                      f"({kr(p['pris'])} kr.).")
    else:
        retning = "over" if p["afvigelse_pct"] > 0 else "under"
        linjer.append(f"Prisen ligger {dec(abs(p['afvigelse_pct']), 0)}% {retning}, hvad "
                      f"tilsvarende biler typisk handles til ({kr(p['pris'])} kr.).")
    alvorlige = [f["titel"] for f in a["flag"] if f["niveau"] in (KRITISK, ADVARSEL)]
    if alvorlige:
        linjer.append("Vær opmærksom på: " + "; ".join(alvorlige).lower() + ".")
    t = a["totaloekonomi"]
    linjer.append(f"Bilen koster ca. {kr(t['pr_maaned'])} kr. om måneden alt inklusive over "
                  f"{t['aar']} år ({dec(t['kr_pr_km'])} kr./km).")
    f = a["forhandling"]
    if a["bil"]["pris"] > f["maalpris"]:
        linjer.append(f"Byd {kr(f['aabningsbud'])} kr., sigt efter {kr(f['maalpris'])} kr., og "
                      f"gå fra handlen over {kr(f['smertegraense'])} kr.")
    return " ".join(linjer)
