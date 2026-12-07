import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date
from types import SimpleNamespace

from bilraadgiver import ai
from bilraadgiver.katalog import MODELLER, ejerafgift_aar, find
from bilraadgiver.prismodel import Prismodel, demo_annoncer, laes_csv
from bilraadgiver.raadgiver import Bil, Inputfejl, kort_resume, vurder
from bilraadgiver.server import Raadgiver, make_handler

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
            annoncer = laes_csv(sti, IDAG)
        self.assertEqual(len(annoncer), 200)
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
        cls.app = Raadgiver(prismodel(), ai_klient=FalskKlient("AI-svar"))
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.app))
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def req(self, path, body=None, ctype="application/json"):
        data = None if body is None else json.dumps(body).encode()
        r = urllib.request.Request(self.url + path, data=data,
                                   headers={"Content-Type": ctype} if data else {})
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


if __name__ == "__main__":
    unittest.main()
