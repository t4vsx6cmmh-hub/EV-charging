"""Modelkatalog: de mest handlede brugtbiler i Danmark med de faste data,
som prismodellen og tjeklisten bruger.

Alle tal er SKØN til at komme i gang med (omtrentlig nypris for en typisk
udgave, forbrug, ejerafgift). De skal erstattes/kalibreres med rigtige data,
før appen bruges kommercielt – se docs/bilraadgiver-business-case.md.

palidelighed: 1 (mange kendte fejl) … 5 (meget driftssikker), samlet skøn ud
fra offentligt kendte fejlstatistikker og testresultater.
"""
from dataclasses import dataclass, field

DRIVMIDLER = ("benzin", "diesel", "hybrid", "plugin", "el")


@dataclass(frozen=True)
class Opmaerksomhed:
    tekst: str
    alder_min: float = 0      # gælder kun biler, der er mindst så gamle (år)
    km_min: int = 0           # … eller har kørt mindst så langt


@dataclass(frozen=True)
class Model:
    noegle: str
    maerke: str
    model: str
    drivmiddel: str
    segment: str
    nypris: int               # kr., omtrentlig nypris for en typisk udgave
    forbrug: float            # l/100 km (el: kWh/100 km)
    palidelighed: int
    batteri_kwh: float = 0.0
    batteri_aktiv_koeling: bool = True
    opmaerksomheder: tuple = field(default_factory=tuple)

    @property
    def navn(self):
        return f"{self.maerke} {self.model}"


PURETECH = Opmaerksomhed(
    "1.2 PureTech-motoren har en tandrem, der kører i olie og kan nedbrydes for "
    "tidligt. Bed om dokumentation for, at remmen er kontrolleret eller skiftet.", 3)
ECOBOOST = Opmaerksomhed(
    "1.0 EcoBoost-motoren har på ældre årgange kendte problemer med vådrem og "
    "kølevæsketab. Tjek servicehistorikken og kølevæskeniveauet.", 4)
DSG7 = Opmaerksomhed(
    "Bilen har ofte 7-trins DSG-gear med tørkobling. Mærk efter, at gearet skifter "
    "blødt ved igangsætning og i kø. Mekatronikfejl er dyre.", 3, 60000)
DIESEL_DPF = Opmaerksomhed(
    "Moderne diesel med partikelfilter og AdBlue: meget bykørsel kan stoppe "
    "filteret til. Spørg til kørselsmønster og fejlkoder.", 0)
PREMIUM = Opmaerksomhed(
    "Premiumbil: reparationer efter fabriksgarantien er dyre. Overvej en "
    "brugtvognsgaranti, og tjek at service er udført til tiden.", 4)
KIA_GARANTI = Opmaerksomhed(
    "Kia giver 7 års fabriksgaranti, som følger bilen ved salg, hvis service er "
    "overholdt. Tjek, om der er garanti tilbage.", 0)
HYUNDAI_GARANTI = Opmaerksomhed(
    "Hyundai giver 5 års fabriksgaranti. Tjek, om der er garanti tilbage, og at "
    "service er overholdt.", 0)
TOYOTA_HYBRID = Opmaerksomhed(
    "Toyotas hybridsystem er generelt meget driftssikkert. Ved høj km: bed om et "
    "hybridbatteri-sundhedstjek hos Toyota.", 0, 150000)

_M = Model
MODELLER = [
    # Mini og små biler
    _M("vw-up", "VW", "Up! 1.0", "benzin", "mini", 140000, 4.8, 4),
    _M("kia-picanto", "Kia", "Picanto 1.0", "benzin", "mini", 130000, 4.9, 4, opmaerksomheder=(KIA_GARANTI,)),
    _M("toyota-aygo", "Toyota", "Aygo X 1.0", "benzin", "mini", 155000, 4.9, 5),
    _M("dacia-sandero", "Dacia", "Sandero 1.0 TCe", "benzin", "lille", 150000, 5.4, 3),
    _M("peugeot-208", "Peugeot", "208 1.2 PureTech", "benzin", "lille", 225000, 5.4, 2, opmaerksomheder=(PURETECH,)),
    _M("citroen-c3", "Citroën", "C3 1.2 PureTech", "benzin", "lille", 190000, 5.5, 2, opmaerksomheder=(PURETECH,)),
    _M("vw-polo", "VW", "Polo 1.0 TSI", "benzin", "lille", 225000, 5.3, 3, opmaerksomheder=(DSG7,)),
    _M("skoda-fabia", "Skoda", "Fabia 1.0 TSI", "benzin", "lille", 205000, 5.2, 4, opmaerksomheder=(DSG7,)),
    _M("ford-fiesta", "Ford", "Fiesta 1.0 EcoBoost", "benzin", "lille", 200000, 5.3, 2, opmaerksomheder=(ECOBOOST,)),
    _M("renault-clio", "Renault", "Clio 1.0 TCe", "benzin", "lille", 205000, 5.3, 3),
    _M("hyundai-i20", "Hyundai", "i20 1.0 T-GDI", "benzin", "lille", 195000, 5.2, 4, opmaerksomheder=(HYUNDAI_GARANTI,)),
    _M("toyota-yaris", "Toyota", "Yaris 1.5 Hybrid", "hybrid", "lille", 235000, 3.9, 5, opmaerksomheder=(TOYOTA_HYBRID,)),
    # Mellemklasse
    _M("vw-golf", "VW", "Golf 1.5 TSI", "benzin", "mellem", 305000, 5.6, 3, opmaerksomheder=(DSG7,)),
    _M("skoda-octavia", "Skoda", "Octavia stc. 2.0 TDI", "diesel", "mellem", 355000, 4.4, 4, opmaerksomheder=(DIESEL_DPF,)),
    _M("toyota-corolla", "Toyota", "Corolla 1.8 Hybrid", "hybrid", "mellem", 315000, 4.4, 5, opmaerksomheder=(TOYOTA_HYBRID,)),
    _M("peugeot-308", "Peugeot", "308 1.2 PureTech", "benzin", "mellem", 300000, 5.6, 2, opmaerksomheder=(PURETECH,)),
    _M("kia-ceed", "Kia", "Ceed 1.5 T-GDI", "benzin", "mellem", 255000, 5.8, 4, opmaerksomheder=(KIA_GARANTI,)),
    _M("vw-passat", "VW", "Passat Variant 2.0 TDI", "diesel", "stor", 455000, 4.8, 3, opmaerksomheder=(DIESEL_DPF, DSG7)),
    _M("bmw-320d", "BMW", "320d", "diesel", "stor", 560000, 4.7, 3, opmaerksomheder=(DIESEL_DPF, PREMIUM)),
    _M("audi-a4", "Audi", "A4 Avant 35 TFSI", "benzin", "stor", 520000, 6.2, 3, opmaerksomheder=(PREMIUM,)),
    # SUV
    _M("nissan-qashqai", "Nissan", "Qashqai 1.3 DIG-T", "benzin", "suv", 335000, 6.3, 3),
    _M("toyota-rav4", "Toyota", "RAV4 2.5 Hybrid", "hybrid", "suv", 485000, 5.6, 5, opmaerksomheder=(TOYOTA_HYBRID,)),
    _M("skoda-kodiaq", "Skoda", "Kodiaq 2.0 TDI", "diesel", "suv", 505000, 5.6, 3, opmaerksomheder=(DIESEL_DPF,)),
    _M("ford-kuga-phev", "Ford", "Kuga 2.5 PHEV", "plugin", "suv", 385000, 1.4, 3, batteri_kwh=14.4, opmaerksomheder=(
        Opmaerksomhed("Tjek at ladesystemet virker, og at bilen ikke er omfattet af "
                      "en uafsluttet tilbagekaldelse af batteriet.", 0),)),
    _M("mitsubishi-outlander-phev", "Mitsubishi", "Outlander PHEV", "plugin", "suv", 405000, 1.8, 4, batteri_kwh=13.8, opmaerksomheder=(
        Opmaerksomhed("Bed om at se den elektriske rækkevidde på fuldt batteri. Lav "
                      "rækkevidde tyder på et slidt batteri.", 4),)),
    _M("volvo-xc60-t6", "Volvo", "XC60 T6 Recharge", "plugin", "suv", 700000, 1.6, 3, batteri_kwh=18.8, opmaerksomheder=(PREMIUM,)),
    # Elbiler
    _M("tesla-model-3", "Tesla", "Model 3", "el", "stor", 335000, 15.5, 4, batteri_kwh=60, opmaerksomheder=(
        Opmaerksomhed("Lyt efter knirk fra forreste bærearme, og tjek "
                      "paneltolerancer. Batteri og motor har 8 års garanti.", 0, 40000),)),
    _M("tesla-model-y", "Tesla", "Model Y", "el", "suv", 395000, 16.5, 4, batteri_kwh=75, opmaerksomheder=(
        Opmaerksomhed("Tjek bærearme og paneltolerancer. Batteri og motor har 8 års "
                      "garanti (begrænset af km).", 0),)),
    _M("vw-id3", "VW", "ID.3 Pro", "el", "mellem", 285000, 16.0, 3, batteri_kwh=58, opmaerksomheder=(
        Opmaerksomhed("Tidlige årgange havde mange softwarefejl. Tjek at bilen har "
                      "nyeste software (ID. Software 3 eller nyere).", 2),)),
    _M("vw-id4", "VW", "ID.4 Pro", "el", "suv", 365000, 18.0, 3, batteri_kwh=77, opmaerksomheder=(
        Opmaerksomhed("Tjek at bilen har nyeste software, og at "
                      "infotainmentsystemet reagerer normalt.", 2),)),
    _M("skoda-enyaq", "Skoda", "Enyaq iV 80", "el", "suv", 405000, 17.5, 4, batteri_kwh=77),
    _M("kia-niro-ev", "Kia", "e-Niro / Niro EV", "el", "suv", 335000, 16.0, 4, batteri_kwh=64, opmaerksomheder=(KIA_GARANTI,)),
    _M("hyundai-kona-ev", "Hyundai", "Kona Electric", "el", "suv", 305000, 15.5, 4, batteri_kwh=64, opmaerksomheder=(
        HYUNDAI_GARANTI,
        Opmaerksomhed("Ældre Kona Electric (2018-2020) var omfattet af en "
                      "tilbagekaldelse af batteriet. Tjek at den er udført.", 4))),
    _M("nissan-leaf", "Nissan", "Leaf 40 kWh", "el", "mellem", 255000, 17.0, 3, batteri_kwh=40, batteri_aktiv_koeling=False, opmaerksomheder=(
        Opmaerksomhed("Leaf har ingen aktiv batterikøling. Batteriet nedbrydes "
                      "hurtigere end i de fleste andre elbiler, især ved mange "
                      "hurtigladninger.", 0),)),
    _M("renault-zoe", "Renault", "Zoe R135", "el", "lille", 235000, 17.5, 3, batteri_kwh=52, opmaerksomheder=(
        Opmaerksomhed("På nogle Zoe er batteriet lejet (batterileje) og ikke købt "
                      "med bilen. Få det oplyst skriftligt.", 0),)),
    _M("polestar-2", "Polestar", "2 Long Range", "el", "stor", 415000, 18.5, 3, batteri_kwh=75, opmaerksomheder=(PREMIUM,)),
    _M("mg4", "MG", "MG4 Standard", "el", "mellem", 235000, 16.5, 3, batteri_kwh=51, opmaerksomheder=(
        Opmaerksomhed("Mærket er forholdsvis nyt i Danmark. Restværdien er mere "
                      "usikker, og der er færre værksteder.", 0),)),
    _M("volvo-xc40-recharge", "Volvo", "XC40 Recharge", "el", "suv", 455000, 20.5, 3, batteri_kwh=75, opmaerksomheder=(PREMIUM,)),
]

KATALOG = {m.noegle: m for m in MODELLER}


def find(noegle):
    try:
        return KATALOG[noegle]
    except KeyError:
        raise KeyError(f"Ukendt model: {noegle!r}") from None


def ejerafgift_aar(model):
    """Grøn ejerafgift pr. år – groft SKØN ud fra drivmiddel og forbrug.
    Den rigtige afgift for netop denne bil findes på skat.dk via nummerpladen."""
    if model.drivmiddel in ("el", "plugin"):
        return 800
    km_pr_l = 100.0 / model.forbrug
    for graense, afgift in ((25, 800), (20, 1500), (16, 2800), (13, 4600)):
        if km_pr_l >= graense:
            break
    else:
        afgift = 7200
    if model.drivmiddel == "diesel":
        afgift += 2200   # udligningsafgift
    return afgift
