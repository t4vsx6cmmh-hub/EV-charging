import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date
from types import SimpleNamespace

from bilraadgiver import ai, data, opslag, partnere
from bilraadgiver.db import DB
from bilraadgiver.katalog import MODELLER, ejerafgift_aar, find
from bilraadgiver.prismodel import Prismodel, demo_annoncer
from bilraadgiver.raadgiver import Bil, Inputfejl, kort_resume, vurder
from bilraadgiver.server import Begraenser, HTTPFejl, Raadgiver, byg_prismodel, make_handler

IDAG = date(2026, 12, 7)
_PM = None


def prismodel():
    global _PM
    if _PM is None:
        _PM = Prismodel()
        _PM.traen(demo_annoncer(), "demo")
    return _PM


def bil(**kw):
    d = {"model": "toyota-corolla", "aargang": 2020, "km": 90000, "pris": 150000}
    d.update(kw)
    return Bil.fra_dict(d)


def markedspris(faktor, model="toyota-corolla", aargang=2020, km=90000):
    """Pris i forhold til modellens eget skøn, så testene ikke afhænger af demo-niveauet."""
    from bilraadgiver.prismodel import alder_fra_aargang
    e = prismodel().estimat(model, alder_fra_aargang(aargang, IDAG), km)
    return int(e["pris"] * faktor)


def titler(a):
    return {f["titel"]: f["niveau"] for f in a["flag"]}


class TestKatalog(unittest.TestCase):
    def test_konsistent(self):
        noegler = [m.noegle for m in MODELLER]
        self.assertEqual(len(noegler), len(set(noegler)))
        for m in MODELLER:
            self.assertIsInstance(m.opmaerksomheder, tuple, m.noegle)
            self.assertIn(m.drivmiddel, ("benzin", "diesel", "hybrid", "plugin", "el"))
            self.assertTrue(1 <= m.palidelighed <= 5)
            if m.drivmiddel in ("el", "plugin"):
                self.assertGreater(m.batteri_kwh, 0, m.noegle)

    def test_ejerafgift(self):
        self.assertEqual(ejerafgift_aar(find("tesla-model-3")), 800)
        self.assertGreater(ejerafgift_aar(find("skoda-kodiaq")), ejerafgift_aar(find("toyota-yaris")))


class TestPrismodel(unittest.TestCase):
    def test_praecision_paa_testsaet(self):
        m = prismodel().metrik
        self.assertEqual(m["test"], 800)
        self.assertLess(m["median_fejl_pct"], 12)
        self.assertGreater(m["r2"], 0.8)
        # 80 %-intervallet skal være nogenlunde kalibreret
        self.assertTrue(70 <= m["interval_daekning_pct"] <= 90, m)

    def test_pris_falder_med_alder_og_km(self):
        pm = prismodel()
        for noegle in ("vw-golf", "tesla-model-3", "skoda-octavia"):
            ny = pm.estimat(noegle, 2, 30000)["pris"]
            self.assertGreater(ny, pm.estimat(noegle, 6, 30000)["pris"])
            self.assertGreater(ny, pm.estimat(noegle, 2, 150000)["pris"])
            self.assertLess(ny, find(noegle).nypris)

    def test_interval_og_percentil(self):
        pm = prismodel()
        e = pm.estimat("vw-golf", 5, 75000)
        self.assertLess(e["lav"], e["pris"])
        self.assertLess(e["pris"], e["hoej"])
        self.assertAlmostEqual(pm.percentil("vw-golf", 5, 75000, e["pris"]), 50, delta=2)
        self.assertGreater(pm.percentil("vw-golf", 5, 75000, e["hoej"] * 1.2), 90)

    def test_for_faa_data(self):
        with self.assertRaises(ValueError):
            Prismodel().traen(demo_annoncer(n=20), "demo")

    def test_csv_import(self):
        with tempfile.TemporaryDirectory() as d:
            sti = os.path.join(d, "annoncer.csv")
            with open(sti, "w", encoding="utf-8") as f:
                f.write("model,aargang,km,pris,ejere\n")
                for a in demo_annoncer(n=200, seed=3):
                    f.write(f"{a.noegle},{2026 - int(a.alder)},{a.km},{a.pris},{a.ejere}\n")
                f.write("ukendt-model,2020,10000,100000,1\n")
                f.write("vw-golf,ikke-et-tal,10000,100000,1\n")
            annoncer, rapport = data.laes_annoncer(sti, IDAG)
        self.assertEqual(len(annoncer), 200)
        self.assertEqual(rapport["sprunget"], {"model ikke i kataloget": 1, "mangler årgang": 1})
        pm = Prismodel()
        pm.traen(annoncer, "csv:annoncer.csv")
        self.assertEqual(pm.info()["datakilde"], "csv:annoncer.csv")


class TestRaadgiver(unittest.TestCase):
    def test_fair_bil_er_fornuftig(self):
        pm = prismodel()
        a = vurder(bil(pris=markedspris(1.0)), pm, IDAG)
        self.assertIn(a["dom"], ("Godt køb", "Fornuftigt køb"))
        self.assertGreaterEqual(a["score"], 60)

    def test_overpris_giver_lavere_score(self):
        pm = prismodel()
        billig = vurder(bil(pris=markedspris(0.9)), pm, IDAG)
        dyr = vurder(bil(pris=markedspris(1.35)), pm, IDAG)
        self.assertGreater(billig["score"], dyr["score"])
        self.assertEqual(titler(dyr)["Prisen er høj"], "advarsel")
        self.assertLess(dyr["forhandling"]["maalpris"], markedspris(1.35))
        self.assertLessEqual(dyr["forhandling"]["aabningsbud"], dyr["forhandling"]["maalpris"])

    def test_fin_bil_til_overpris_skal_forhandles(self):
        a = vurder(bil(pris=markedspris(1.35), synsaflaesninger=[30000, 60000]), prismodel(), IDAG)
        self.assertEqual(a["dom"], "God bil, men for dyr – forhandl")
        daarlig = vurder(bil(pris=markedspris(1.35), servicebog="ingen", ejere=6, skade=True), prismodel(), IDAG)
        self.assertTrue(daarlig["dom"].startswith("Fravælg"))

    def test_tilbagerullet_km_er_kritisk(self):
        a = vurder(bil(km=60000, synsaflaesninger="40.000, 95.000"), prismodel(), IDAG)
        self.assertEqual(titler(a)["Kilometertælleren kan være skruet tilbage"], "kritisk")
        self.assertTrue(a["dom"].startswith("Stop"))
        self.assertIn("95.000 km", a["flag"][0]["tekst"])

    def test_km_stemmer_med_syn(self):
        a = vurder(bil(synsaflaesninger=[30000, 60000]), prismodel(), IDAG)
        self.assertEqual(titler(a)["Km-tallet stemmer med synsrapporterne"], "plus")

    def test_mistaenkeligt_billig(self):
        a = vurder(bil(pris=markedspris(0.6)), prismodel(), IDAG)
        self.assertEqual(titler(a)["Prisen er mistænkeligt lav"], "kritisk")

    def test_elbil_batteri(self):
        pm = prismodel()
        ukendt = vurder(bil(model="nissan-leaf", aargang=2019, km=70000, pris=80000), pm, IDAG)
        self.assertIn("Batteriets sundhed er ukendt", titler(ukendt))
        slidt = vurder(bil(model="vw-id3", aargang=2021, km=60000, pris=150000, batteri_soh=72), pm, IDAG)
        self.assertEqual(titler(slidt)["Batteriet er mere slidt end normalt"], "advarsel")
        god = vurder(bil(model="vw-id3", aargang=2021, km=60000, pris=150000, batteri_soh=93), pm, IDAG)
        self.assertEqual(titler(god)["Batteriet er i god stand"], "plus")
        self.assertIn("Få en batteritest (SoH), fx FDM's elbiltest eller en Aviloo-test", god["tjekliste"])

    def test_modelspecifikke_punkter(self):
        pm = prismodel()
        peugeot = vurder(bil(model="peugeot-208", aargang=2018, km=100000, pris=80000), pm, IDAG)
        self.assertIn("Kendt for Peugeot 208 1.2 PureTech", titler(peugeot))
        # Toyota-hybridtjekket gælder først ved høj km
        lav = vurder(bil(km=60000), pm, IDAG)
        hoej = vurder(bil(km=180000), pm, IDAG)
        self.assertNotIn("Kendt for Toyota Corolla 1.8 Hybrid", titler(lav))
        self.assertIn("Kendt for Toyota Corolla 1.8 Hybrid", titler(hoej))

    def test_totaloekonomi(self):
        a = vurder(bil(ejertid_aar=4, km_aar_fremover=20000), prismodel(), IDAG)
        t = a["totaloekonomi"]
        self.assertEqual(t["aar"], 4)
        self.assertAlmostEqual(sum(t["pr_aar"].values()), t["total_pr_aar"])
        self.assertLess(t["restvaerdi"], a["bil"]["pris"])
        self.assertAlmostEqual(t["kr_pr_km"], t["total_pr_aar"] / 20000, places=2)
        # elbilen bruger mindre på energi end en dieselbil med samme kørsel
        el = vurder(bil(model="vw-id4", pris=220000), prismodel(), IDAG)["totaloekonomi"]
        diesel = vurder(bil(model="skoda-kodiaq", pris=220000), prismodel(), IDAG)["totaloekonomi"]
        self.assertLess(el["pr_aar"]["energi"], diesel["pr_aar"]["energi"])

    def test_oplyst_ejerafgift(self):
        t = vurder(bil(ejerafgift_aar=1234), prismodel(), IDAG)["totaloekonomi"]
        self.assertEqual(t["pr_aar"]["ejerafgift"], 1200)
        self.assertEqual(t["ejerafgift_kilde"], "oplyst")
        self.assertEqual(vurder(bil(), prismodel(), IDAG)["totaloekonomi"]["ejerafgift_kilde"], "skøn")

    def test_resume_dansk_talformat(self):
        a = vurder(bil(pris=markedspris(1.3)), prismodel(), IDAG)
        r = kort_resume(a)
        self.assertIn("kr./km", r)
        self.assertRegex(r, r"\d\.\d{3} kr\.")
        self.assertRegex(r, r"\d,\d\d kr\./km")

    def test_inputfejl(self):
        for d, tekst in [
            ({"model": "findes-ikke", "aargang": 2020, "km": 1, "pris": 10000}, "Ukendt model"),
            ({"model": "vw-golf", "km": 1, "pris": 10000}, "aargang"),
            ({"model": "vw-golf", "aargang": 2020, "km": "mange", "pris": 10000}, "tal"),
            ({"model": "vw-golf", "aargang": 1900, "km": 1, "pris": 10000}, "mellem"),
            ({"model": "vw-golf", "aargang": 2020, "km": 1, "pris": 10000, "synsaflaesninger": "x"}, "Synsaflæsninger"),
            ({"model": "vw-golf", "aargang": 2020, "km": 1, "pris": 10000, "saelger": "x"}, "saelger"),
        ]:
            with self.assertRaisesRegex(Inputfejl, tekst):
                Bil.fra_dict(d)


# ---------- data (trin 1) ----------
RODET = """Mærke;Model;Brændstof;Første registrering;Kilometer;Salgspris;Antal ejere;Salgsdato
Volkswagen;Golf 1,5 TSI Life;Benzin;01-06-2019;85.000;159.900 kr.;2;2025-06-01
Volkswagen;Golf 1,5 TSI Life;Benzin;01-06-2019;85.000;159.900 kr.;2;2025-06-01
Volkswagen;Golf 2,0 TDI;Diesel;01-06-2019;85.000;149.900 kr.;1;2025-06-01
Opel;Corsa;Benzin;01-01-2020;40.000;99.000;1;2025-06-01
Tesla;Model 3 Long Range;El;15.03.2021;61.000;199.000 kr.;1;2025-06-01
Toyota;Corolla 1,8 Hybrid;Hybrid;;61.000;199.000 kr.;1;2025-06-01
Kia;e-Niro 64 kWh;El;01-01-2020;70.000;9.999.999;1;2025-06-01
"""


class TestData(unittest.TestCase):
    def test_find_model(self):
        for args, forventet in [
            (("Volkswagen", "Golf 1,5 TSI", "Benzin"), "vw-golf"),
            (("VW", "Golf 2.0 TDI", ""), None),                 # diesel-Golf er ikke i kataloget
            (("", "Tesla Model Y Long Range", ""), "tesla-model-y"),
            (("Hyundai", "Kona Electric", ""), "hyundai-kona-ev"),
            (("Hyundai", "Kona 1,0 T-GDI", ""), None),          # benzin-Kona er ikke elbilen
            (("Skoda", "Octavia Combi 2,0 TDI", ""), "skoda-octavia"),
            (("Skoda", "Octavia 1,5 TSI", ""), None),
            (("Citroën", "C3 Aircross", ""), None),
            (("", "vw-id3", ""), "vw-id3"),
        ]:
            self.assertEqual(data.find_model(*args), forventet, args)

    def test_tal(self):
        self.assertEqual(data.tal("189.000 kr."), 189000)
        self.assertEqual(data.tal("1.234,5"), 1234.5)
        self.assertEqual(data.tal(" 65.000 km"), 65000)
        self.assertIsNone(data.tal(""))

    def test_rodet_csv(self):
        annoncer, r = data.laes_annoncer(RODET, IDAG)
        self.assertEqual(r["laest"], 7)
        self.assertEqual(len(annoncer), 2)
        self.assertEqual(r["sprunget"], {"dublet": 1, "model ikke i kataloget": 2,
                                         "mangler årgang": 1, "urealistisk pris, km eller alder": 1})
        golf = annoncer[0]
        self.assertEqual((golf.noegle, golf.km, golf.pris, golf.ejere), ("vw-golf", 85000, 159900, 2))
        self.assertAlmostEqual(golf.alder, 6.0, delta=0.01)     # alder på salgsdatoen, ikke i dag

    def test_mangler_kolonner(self):
        with self.assertRaisesRegex(ValueError, "pris"):
            data.laes_annoncer("model,km\nvw-golf,1000\n", IDAG)

    def test_evaluering(self):
        ev = data.evaluer(demo_annoncer(n=800, seed=4), k=4)
        s = ev["samlet"]
        self.assertEqual(s["n"], 800)
        self.assertLess(s["median_fejl_pct"], s["basislinje_median_fejl_pct"])
        self.assertTrue(65 <= s["interval_daekning_pct"] <= 92)
        self.assertIn("nissan-leaf", ev["pr_model"])
        tekst = data.rapport_tekst(ev, maal_pct=8)
        self.assertIn("målet er nået", tekst)
        self.assertRegex(tekst, r"\d,\d %")
        with self.assertRaises(ValueError):
            data.evaluer(demo_annoncer(n=50))

    def test_indsamlede_handler_bruges_til_traening(self):
        db = DB()
        for a in demo_annoncer(n=120, seed=8):
            db.gem_handel(a.noegle, 2026 - int(a.alder), a.km, a.pris)
        pm, annoncer, _ = byg_prismodel(None, db, brug_handler=True)
        self.assertEqual(len(annoncer), 120)
        self.assertIn("120 indsamlede handler", pm.info()["datakilde"])
        pm, _, _ = byg_prismodel(None, db, brug_handler=False)
        self.assertEqual(pm.info()["datakilde"], "demo")


# ---------- database og målinger (trin 4) ----------
class TestDB(unittest.TestCase):
    def test_tragt(self):
        db = DB()
        for i in range(10):
            db.haendelse("besoeg", f"b{i}")
        for i in range(6):
            db.haendelse("vurdering", f"b{i}")
            db.haendelse("vurdering", f"b{i}")       # samme besøg tæller én gang
        db.haendelse("koebstjek_klik", "b1")
        db.haendelse("venteliste", "b1")
        db.haendelse("besoeg", "gammel", ts=1)       # uden for perioden
        t = db.tragt(30)
        self.assertEqual((t["besoeg"], t["vurderede"], t["klik_koebstjek"], t["venteliste"]), (10, 6, 1, 1))
        self.assertEqual(t["andel_klikker_koeb_pct"], 16.7)
        with self.assertRaises(ValueError):
            db.haendelse("hack")

    def test_venteliste(self):
        db = DB()
        db.tilmeld("A@Eksempel.dk")
        db.tilmeld("a@eksempel.dk ")
        self.assertEqual(db.antal_venteliste(), 1)
        db.slet_email("a@eksempel.dk")
        self.assertEqual(db.antal_venteliste(), 0)

    def test_begraenser(self):
        b = Begraenser(pr_time=2, pr_dag=3)
        b.tjek("1.1.1.1", nu=1000)
        b.tjek("1.1.1.1", nu=1001)
        with self.assertRaises(HTTPFejl):
            b.tjek("1.1.1.1", nu=1002)
        b.tjek("1.1.1.1", nu=1000 + 3601)         # en time senere er der plads igen
        with self.assertRaisesRegex(HTTPFejl, "Dagens loft"):
            b.tjek("2.2.2.2", nu=1000 + 3602)


# ---------- nummerplade (trin 3) ----------
class TestOpslag(unittest.TestCase):
    def test_normaliser(self):
        self.assertEqual(opslag.normaliser_plade("ab 12 345"), "AB12345")
        self.assertEqual(opslag.normaliser_plade("demo-01"), "DEMO01")
        for ugyldig in ("", "1234567", "A", "AB12345678", "AB 12 3#5"):
            with self.assertRaises(opslag.OpslagFejl):
                opslag.normaliser_plade(ugyldig)

    def test_demo_og_felter(self):
        o = opslag.Opslag(opslag.DemoUdbyder())
        k = o.slaa_op("demo02")
        self.assertTrue(k.demo)
        self.assertEqual(k.til_felter(), {"model": "vw-golf", "aargang": 2018,
                                          "synsaflaesninger": [58000, 97000], "ejerafgift_aar": 1460})
        with self.assertRaises(opslag.OpslagFejl) as e:
            o.slaa_op("AB12345")
        self.assertEqual(e.exception.status, 404)

    def test_cache(self):
        kald = []

        class Taeller:
            navn = "test"

            def slaa_op(self, plade):
                kald.append(plade)
                return opslag.Koeretoej(plade, "Toyota", "Corolla Hybrid")
        o = opslag.Opslag(Taeller())
        o.slaa_op("AB 12 345")
        o.slaa_op("ab12345")
        self.assertEqual(kald, ["AB12345"])

    def test_fra_json(self):
        k = opslag.Koeretoej.fra_json({
            "maerke": "Volkswagen", "model": "ID.3 Pro", "drivmiddel": "El",
            "foerste_registrering": "2021-05-03", "ejerafgift_aar": "760",
            "syn": [{"dato": "2025-05-01", "km": 61000}, {"dato": "2023-05-01", "km": "30000"},
                    {"dato": "2024-01-01"}]}, "AB12345", "leverandoer")
        self.assertEqual(k.aargang, 2021)
        self.assertEqual([s["km"] for s in k.syn], [30000, 61000])   # sorteret efter dato
        self.assertEqual(k.til_felter()["model"], "vw-id3")

    def test_http_udbyder_kraever_https(self):
        with self.assertRaises(ValueError):
            opslag.HTTPUdbyder("http://eksempel.dk/{plade}")
        with self.assertRaises(ValueError):
            opslag.HTTPUdbyder("https://eksempel.dk/opslag")


# ---------- partnere (trin 5) ----------
PARTNERE = [
    {"id": "testcenter", "kategori": "test", "navn": "Eksempel Testcenter", "tekst": "Uvildig test",
     "url": "https://eksempel.dk/test", "provision": "Vi får 300 kr., hvis du bestiller"},
    {"id": "batteri", "kategori": "batteri", "navn": "Eksempel Batteritest", "tekst": "SoH-måling",
     "url": "https://eksempel.dk/batteri", "provision": "Vi får 150 kr.", "drivmiddel": ["el", "plugin"]},
    {"id": "garanti", "kategori": "garanti", "navn": "Eksempel Garanti", "tekst": "Garanti",
     "url": "https://eksempel.dk/garanti", "provision": "Vi får 10 %", "min_alder": 3, "saelger": ["forhandler"]},
]


def partnerfil(liste):
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(liste, f)
    f.close()
    return f.name


class TestPartnere(unittest.TestCase):
    def test_laes_og_valider(self):
        sti = partnerfil(PARTNERE)
        try:
            self.assertEqual([p.id for p in partnere.laes(sti)], ["testcenter", "batteri", "garanti"])
        finally:
            os.unlink(sti)
        for fejl in ({"url": "http://usikker.dk"}, {"provision": " "}, {"kategori": "andet"}, {"id": "Æ!"}):
            sti = partnerfil([{**PARTNERE[0], **fejl}])
            try:
                with self.assertRaises(ValueError):
                    partnere.laes(sti)
            finally:
                os.unlink(sti)

    def test_partnere_paavirker_ikke_vurderingen(self):
        sti = partnerfil(PARTNERE)
        try:
            liste = partnere.laes(sti)
        finally:
            os.unlink(sti)
        uden = Raadgiver(prismodel()).vurder(
            {"model": "vw-id3", "aargang": 2021, "km": 60000, "pris": 160000}, {"besoeg": None, "ip": "x"})
        med = Raadgiver(prismodel(), partnerliste=liste).vurder(
            {"model": "vw-id3", "aargang": 2021, "km": 60000, "pris": 160000}, {"besoeg": None, "ip": "x"})
        for felt in ("score", "dom", "pris", "flag", "forhandling"):
            self.assertEqual(uden[felt], med[felt])
        self.assertEqual([p["navn"] for p in med["partnere"]],
                         ["Eksempel Testcenter", "Eksempel Batteritest", "Eksempel Garanti"])
        benzin_privat = Raadgiver(prismodel(), partnerliste=liste).vurder(
            {"model": "vw-golf", "aargang": 2025, "km": 10000, "pris": 260000, "saelger": "privat"},
            {"besoeg": None, "ip": "x"})
        self.assertEqual([p["navn"] for p in benzin_privat["partnere"]], ["Eksempel Testcenter"])


# ---------- AI med falsk klient (ingen netværk) ----------
class FalskKlient:
    def __init__(self, tekst="", stop="end_turn"):
        self.kald = []
        self.tekst, self.stop = tekst, stop
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.kald.append(kw)
        return SimpleNamespace(stop_reason=self.stop, content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=self.tekst)])


class TestAI(unittest.TestCase):
    def test_raad_sender_analyse_og_fallback(self):
        k = FalskKlient("Køb den – men få en batteritest.")
        a = vurder(bil(), prismodel(), IDAG)
        tekst = ai.raad(a, spoergsmaal="Er den god?", annoncetekst="Pæn bil", k=k)
        self.assertEqual(tekst, "Køb den – men få en batteritest.")
        kw = k.kald[0]
        self.assertEqual(kw["model"], ai.MODEL)
        self.assertEqual(kw["fallbacks"], "default")
        self.assertIn(ai.FALLBACK_BETA, kw["betas"])
        indhold = kw["messages"][0]["content"]
        self.assertIn('"score"', indhold)
        self.assertIn("<annonce>", indhold)
        self.assertIn("Er den god?", indhold)

    def test_afvisning(self):
        with self.assertRaises(ai.AIUtilgaengelig):
            ai.raad({}, k=FalskKlient(stop="refusal"))

    def test_udtraek_annonce(self):
        felter = {"model": "vw-id3", "aargang": 2021, "km": 61000, "pris": 159900, "ejere": 1,
                  "saelger": "forhandler", "servicebog": "fuld", "importeret": False, "skade": False,
                  "batteri_soh": 94, "bemaerkninger": []}
        k = FalskKlient(json.dumps(felter))
        self.assertEqual(ai.udtraek_annonce("VW ID.3 Pro 2021, 61.000 km, 159.900 kr.", k=k), felter)
        fmt = k.kald[0]["output_config"]["format"]
        self.assertEqual(fmt["type"], "json_schema")
        self.assertIn("vw-id3", fmt["schema"]["properties"]["model"]["enum"])
        self.assertEqual(set(fmt["schema"]["required"]), set(fmt["schema"]["properties"]))

    def test_ugyldig_json(self):
        with self.assertRaises(ai.AIUtilgaengelig):
            ai.udtraek_annonce("noget tekst her i annoncen", k=FalskKlient("ikke json"))

    def test_kan_slaas_fra(self):
        gammel = os.environ.get("BILRAADGIVER_AI")
        os.environ["BILRAADGIVER_AI"] = "0"
        try:
            with self.assertRaises(ai.AIUtilgaengelig):
                ai.klient()
        finally:
            if gammel is None:
                del os.environ["BILRAADGIVER_AI"]
            else:
                os.environ["BILRAADGIVER_AI"] = gammel


# ---------- HTTP ----------
class UdenAI:
    """Klient, der opfører sig som når AI ikke er sat op."""
    @property
    def beta(self):
        raise ai.AIUtilgaengelig("ingen nøgle")


class TestServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from http.server import ThreadingHTTPServer
        sti = partnerfil(PARTNERE)
        try:
            liste = partnere.laes(sti)
        finally:
            os.unlink(sti)
        cls.app = Raadgiver(prismodel(), partnerliste=liste, ai_klient=FalskKlient("AI-svar"),
                            begraenser=Begraenser(pr_time=1000, pr_dag=10000))
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.app))
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def req(self, path, body=None, ctype="application/json", headers=None):
        data = None if body is None else json.dumps(body).encode()
        hdr = {"Content-Type": ctype, "X-Besoeg": "test-besoeg"} if data else {}
        hdr.update(headers or {})
        r = urllib.request.Request(self.url + path, data=data, headers=hdr)
        try:
            with urllib.request.urlopen(r, timeout=10) as svar:
                raw = svar.read()
                return svar.status, svar.headers, raw
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def test_side_og_katalog(self):
        status, headers, raw = self.req("/")
        self.assertEqual(status, 200)
        self.assertIn(b"Bilr\xc3\xa5dgiver", raw)
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        status, _, raw = self.req("/api/katalog")
        k = json.loads(raw)
        self.assertEqual(len(k["modeller"]), len(MODELLER))
        self.assertEqual(k["prismodel"]["datakilde"], "demo")

    def test_vurder(self):
        status, _, raw = self.req("/api/vurder", {"model": "vw-golf", "aargang": 2019, "km": 80000, "pris": 140000})
        self.assertEqual(status, 200)
        a = json.loads(raw)
        self.assertIn("resume", a)
        self.assertTrue(0 <= a["score"] <= 100)

    def test_fejl(self):
        status, _, raw = self.req("/api/vurder", {"model": "vw-golf"})
        self.assertEqual(status, 400)
        self.assertIn("aargang", json.loads(raw)["fejl"])
        status, _, _ = self.req("/api/vurder", {"x": 1}, ctype="text/plain")
        self.assertEqual(status, 415)
        status, _, _ = self.req("/api/findes-ikke", {})
        self.assertEqual(status, 404)

    def test_raad_med_og_uden_ai(self):
        bil_ = {"model": "vw-golf", "aargang": 2019, "km": 80000, "pris": 140000}
        status, _, raw = self.req("/api/raad", {"bil": bil_})
        self.assertEqual(json.loads(raw), {"kilde": "ai", "tekst": "AI-svar"})
        gammel = self.app._ai_klient
        self.app._ai_klient = UdenAI()
        try:
            status, _, raw = self.req("/api/raad", {"bil": bil_})
            r = json.loads(raw)
            self.assertEqual(r["kilde"], "regler")
            self.assertIn("score", r["tekst"])
            status, _, raw = self.req("/api/annonce", {"tekst": "VW Golf 2019, 80.000 km, pæn og velholdt"})
            self.assertEqual(status, 503)
        finally:
            self.app._ai_klient = gammel


class TestServerNyt(TestServer):
    """Endpoints til opslag, målinger, venteliste, handler og partnere."""

    def test_sider(self):
        for sti, tekst in (("/privatliv", "Privatlivspolitik"), ("/vilkaar", "Sådan tjener vi penge")):
            status, _, raw = self.req(sti)
            self.assertEqual(status, 200)
            self.assertIn(tekst, raw.decode())

    def test_opslag(self):
        status, _, raw = self.req("/api/opslag", {"nummerplade": "demo 01"})
        self.assertEqual(status, 200)
        k = json.loads(raw)
        self.assertTrue(k["demo"])
        self.assertEqual(k["felter"]["model"], "tesla-model-3")
        status, _, raw = self.req("/api/opslag", {"nummerplade": "!!"})
        self.assertEqual(status, 400)

    def test_konverteringstragt(self):
        db = self.app.db
        foer = db.tragt()
        self.req("/api/haendelse", {"type": "besoeg"})
        self.req("/api/vurder", {"model": "vw-golf", "aargang": 2019, "km": 80000, "pris": 140000})
        self.req("/api/haendelse", {"type": "koebstjek_klik"})
        status, _, _ = self.req("/api/haendelse", {"type": "vurdering"})   # kun serveren må logge den
        self.assertEqual(status, 400)
        efter = db.tragt()
        self.assertGreaterEqual(efter["alle"]["koebstjek_klik"]["haendelser"],
                                foer.get("alle", {}).get("koebstjek_klik", {}).get("haendelser", 0) + 1)

    def test_venteliste(self):
        status, _, raw = self.req("/api/venteliste", {"email": "test@eksempel.dk"})
        self.assertEqual(status, 400)
        self.assertIn("samtykke", json.loads(raw)["fejl"])
        status, _, _ = self.req("/api/venteliste", {"email": "ikke-en-mail", "samtykke": True})
        self.assertEqual(status, 400)
        status, _, _ = self.req("/api/venteliste", {"email": "test@eksempel.dk", "samtykke": True})
        self.assertEqual(status, 200)
        self.assertGreaterEqual(self.app.db.antal_venteliste(), 1)

    def test_handel(self):
        bil_ = {"model": "vw-golf", "aargang": 2019, "km": 80000, "pris": 140000}
        status, _, _ = self.req("/api/handel", {"bil": bil_, "pris_betalt": 132000})
        self.assertEqual(status, 400)                       # mangler samtykke
        status, _, _ = self.req("/api/handel", {"bil": bil_, "pris_betalt": 1320000, "samtykke": True})
        self.assertEqual(status, 400)                       # urealistisk
        foer = self.app.db.antal_handler()
        status, _, _ = self.req("/api/handel", {"bil": bil_, "pris_betalt": 132000, "samtykke": True})
        self.assertEqual(status, 200)
        self.assertEqual(self.app.db.antal_handler(), foer + 1)
        self.assertIn("vw-golf,2019,80000,132000,140000", self.app.db.handler_csv())

    def test_partner_redirect(self):
        class IngenRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **kw):
                return None
        opener = urllib.request.build_opener(IngenRedirect)
        try:
            opener.open(self.url + "/gaa/testcenter?b=abc", timeout=5)
            self.fail("forventede 302")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 302)
            self.assertEqual(e.headers["Location"], "https://eksempel.dk/test")
        status, _, _ = self.req("/gaa/findes-ikke")
        self.assertEqual(status, 404)

    def test_fremmed_origin_afvises(self):
        status, _, _ = self.req("/api/venteliste", {"email": "x@y.dk", "samtykke": True},
                                headers={"Origin": "https://ondsindet.example"})
        self.assertEqual(status, 403)


# ---------- evaluering af AI (trin 2) ----------
class EvalKlient:
    """Falsk Claude: svarer med facit på udtræk og et fast råd; kan fejle på bestilling."""
    def __init__(self, cases, raad_tekst, fejl=None):
        self.facit = {c["tekst"][:12000]: c for c in cases}
        self.raad_tekst, self.fejl = raad_tekst, fejl
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        brug = SimpleNamespace(input_tokens=1000, output_tokens=500, cache_read_input_tokens=0,
                               cache_creation_input_tokens=0)
        indhold = kw["messages"][0]["content"]
        if "format" in kw.get("output_config", {}):
            if self.fejl == "infra":
                raise ai.AIUtilgaengelig("netværk")
            tekst = indhold.split("<annonce>\n", 1)[1].rsplit("\n</annonce>", 1)[0]
            c = self.facit[tekst]
            svar = {k: (v[0] if isinstance(v, list) else v) for k, v in c["forventet"].items()}
            svar["bemaerkninger"] = [m.split("|")[0] for m in c.get("noter_skal_naevne", [])]
            ud = json.dumps(svar)
        else:
            ud = self.raad_tekst
        stop = "refusal" if self.fejl == "afvis" else "end_turn"
        return SimpleNamespace(model=ai.MODEL, stop_reason=stop, usage=brug,
                               content=[SimpleNamespace(type="text", text=ud)])


class TestEvaluering(unittest.TestCase):
    def setUp(self):
        from bilraadgiver import evaluering
        self.ev = evaluering
        self.cases = evaluering.laes_cases()

    def test_selvtest_af_bedoemmerne(self):
        self.assertEqual(self.ev.selvtest(self.cases, prismodel()), [])

    def test_saettet(self):
        ids = [c["id"] for c in self.cases]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 15)
        domme = {self.ev.analyse_for(c, prismodel())["dom"].split(" ")[0]
                 for c in self.cases if self.ev.analyse_for(c, prismodel())}
        self.assertTrue({"Stop", "Fravælg", "Godt", "Fornuftigt"} <= domme, domme)

    def test_koersel_og_rapport(self):
        with tempfile.TemporaryDirectory() as d:
            k = EvalKlient(self.cases, "Køb den. " * 30)
            res, fejl, rapport, _ = self.ev.koer(self.cases, prismodel(), k, gentagelser=2,
                                                 ud_mappe=d, log=lambda *_: None)
            self.assertEqual(fejl, [])
            udtraek = [r for r in res if r["del"] == "udtraek"]
            self.assertEqual(len(udtraek), 2 * len(self.cases))
            self.assertTrue(all(r["bedoemmelse"]["alle_felter"] for r in udtraek))
            self.assertIn("| alle_felter | 100 %", rapport)
            self.assertIn("Pris i alt:", rapport)
            self.assertTrue(os.path.exists(os.path.join(d, "results.jsonl")))
            # det faste "Køb den"-råd passer ikke til Stop-dommene og nævner ikke demo
            self.assertIn("dom_konsistent", rapport)
            self.assertIn("svindel-billig: dom_konsistent", rapport)

    def test_infrastruktur_og_afvisning_holdes_adskilt(self):
        with tempfile.TemporaryDirectory() as d:
            res, fejl, _, _ = self.ev.koer(self.cases[:3], prismodel(), EvalKlient(self.cases, "x", "infra"),
                                           gentagelser=1, kun="udtraek", ud_mappe=d, log=lambda *_: None)
            self.assertEqual((len(res), len(fejl)), (0, 3))
            res, fejl, _, _ = self.ev.koer(self.cases[:3], prismodel(), EvalKlient(self.cases, "x", "afvis"),
                                           gentagelser=1, ud_mappe=d, log=lambda *_: None)
            self.assertEqual(fejl, [])
            self.assertTrue(all(r["status"] == "afvist" and r["bedoemmelse"] is None for r in res))

    def test_opfundne_tal(self):
        a = vurder(bil(), prismodel(), IDAG)
        pris = int(a["pris"]["pris"])
        ok = self.ev.bedoem_raad(f"Den er værd ca. {pris:,} kr.".replace(",", "."), a)
        self.assertTrue(ok["ingen_opfundne_tal"])
        daarlig = self.ev.bedoem_raad("Den er værd ca. 345.678 kr. i 2027.", a)
        self.assertEqual(daarlig["opfundne_tal"], [345678.0])


if __name__ == "__main__":
    unittest.main()
