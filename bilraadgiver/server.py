"""Bilrådgiver – webserver med API og brugerflade.

Start:  python3 -m bilraadgiver                         (demo-data, http://localhost:8090)
        python3 -m bilraadgiver --data annoncer.csv     (træn på rigtige annoncer/handler)
        python3 -m bilraadgiver --data annoncer.csv --evaluer --rapport praecision.md
        python3 -m bilraadgiver --statistik             (besøg, vurderinger, klik på Købstjek)
        python3 -m bilraadgiver --vurder tesla-model-3 2021 85000 189000
"""
import argparse
import collections
import json
import logging
import os
import re
import sys
import threading
import time
import traceback
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import ai, data, opslag, partnere
from .db import DB
from .katalog import KATALOG, MODELLER, ejerafgift_aar
from .prismodel import Prismodel, demo_annoncer
from .raadgiver import Bil, Inputfejl, kort_resume, vurder

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, "static")
SIDER = {
    "/": "bilraadgiver.html",
    "/index.html": "bilraadgiver.html",
    "/privatliv": "bilraadgiver-privatliv.html",
    "/vilkaar": "bilraadgiver-vilkaar.html",
}
MAX_BODY = 64_000
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-z]{2,}$", re.I)
log = logging.getLogger("bilraadgiver")


class HTTPFejl(Exception):
    def __init__(self, status, tekst):
        super().__init__(tekst)
        self.status = status


class Begraenser:
    """Loft over de kald, der koster penge (AI og nummerpladeopslag):
    højst `pr_time` pr. bruger (IP, kun i hukommelsen) og `pr_dag` i alt."""

    def __init__(self, pr_time=30, pr_dag=2000):
        self.pr_time, self.pr_dag = pr_time, pr_dag
        self._ip = collections.defaultdict(collections.deque)
        self._dag, self._antal = None, 0
        self._lock = threading.Lock()

    def tjek(self, ip, nu=None):
        nu = nu or time.time()
        with self._lock:
            idag = time.strftime("%Y-%m-%d", time.localtime(nu))
            if idag != self._dag:
                self._dag, self._antal = idag, 0
                self._ip.clear()
            if self._antal >= self.pr_dag:
                raise HTTPFejl(429, "Dagens loft for AI og opslag er nået – prøv igen i morgen")
            kø = self._ip[ip]
            while kø and nu - kø[0] > 3600:
                kø.popleft()
            if len(kø) >= self.pr_time:
                raise HTTPFejl(429, "Du har brugt mange opslag på kort tid – prøv igen om lidt")
            kø.append(nu)
            self._antal += 1


class Raadgiver:
    """Applikationen: prismodel, database, opslag, partnere og AI."""

    def __init__(self, prismodel, db=None, opslag_=None, partnerliste=(), ai_klient=None,
                 begraenser=None):
        self.prismodel = prismodel
        self.db = db or DB()
        self.opslag = opslag_ or opslag.Opslag(opslag.DemoUdbyder())
        self.partnere = list(partnerliste)
        self._ai_klient = ai_klient   # til tests; ellers oprettes den ved behov
        self.begraenser = begraenser or Begraenser()

    def _ai(self):
        return self._ai_klient or ai.klient()

    def katalog(self, _ctx=None):
        return {
            "modeller": [{
                "noegle": m.noegle, "maerke": m.maerke, "model": m.model,
                "drivmiddel": m.drivmiddel, "segment": m.segment, "nypris": m.nypris,
                "palidelighed": m.palidelighed, "ejerafgift": ejerafgift_aar(m),
                "annoncer": self.prismodel.antal_for_model(m.noegle),
            } for m in MODELLER],
            "prismodel": self.prismodel.info(),
            "opslag": self.opslag.udbyder.navn,
        }

    def _analyse(self, d):
        try:
            bil = Bil.fra_dict(d)
        except Inputfejl as e:
            raise HTTPFejl(400, str(e)) from None
        analyse = vurder(bil, self.prismodel)
        analyse["resume"] = kort_resume(analyse)
        return analyse

    def vurder(self, d, ctx):
        analyse = self._analyse(d)
        # Partnere vælges først EFTER vurderingen og påvirker den ikke
        analyse["partnere"] = partnere.relevante(self.partnere, analyse)
        self.db.haendelse("vurdering", ctx["besoeg"], {"model": analyse["bil"]["noegle"],
                                                       "score": analyse["score"]})
        return analyse

    def raad(self, d, ctx):
        """AI-forklaring; falder tilbage til regelbaseret tekst, hvis AI ikke er tilgængelig."""
        analyse = self._analyse(d.get("bil") or {})
        self.begraenser.tjek(ctx["ip"])
        self.db.haendelse("raad", ctx["besoeg"], {"spoergsmaal": bool(d.get("spoergsmaal"))})
        try:
            tekst = ai.raad(analyse, spoergsmaal=(d.get("spoergsmaal") or "").strip() or None,
                            annoncetekst=(d.get("annoncetekst") or "").strip() or None,
                            k=self._ai())
            return {"kilde": "ai", "tekst": tekst}
        except ai.AIUtilgaengelig as e:
            return {"kilde": "regler", "tekst": analyse["resume"], "besked": str(e)}

    def annonce(self, d, ctx):
        tekst = (d.get("tekst") or "").strip()
        if len(tekst) < 20:
            raise HTTPFejl(400, "Indsæt annoncens tekst (mindst et par linjer)")
        self.begraenser.tjek(ctx["ip"])
        self.db.haendelse("annonce", ctx["besoeg"])
        try:
            felter = ai.udtraek_annonce(tekst, k=self._ai())
        except ai.AIUtilgaengelig as e:
            raise HTTPFejl(503, str(e)) from None
        return {"felter": felter}

    def slaa_op(self, d, ctx):
        try:
            opslag.normaliser_plade(d.get("nummerplade"))
            self.begraenser.tjek(ctx["ip"])
            k = self.opslag.slaa_op(d.get("nummerplade"))
        except opslag.OpslagFejl as e:
            raise HTTPFejl(e.status, str(e)) from None
        self.db.haendelse("opslag", ctx["besoeg"], {"fundet": True, "demo": k.demo})
        return k.som_dict()

    def haendelse(self, d, ctx):
        type_ = d.get("type")
        if type_ not in ("besoeg", "koebstjek_klik", "partner_vist"):
            raise HTTPFejl(400, "Ukendt hændelse")
        self.db.haendelse(type_, ctx["besoeg"], d.get("data") if isinstance(d.get("data"), dict) else None)
        return {"ok": True}

    def venteliste(self, d, ctx):
        email = str(d.get("email") or "").strip()
        if not EMAIL.match(email):
            raise HTTPFejl(400, "Skriv en gyldig e-mailadresse")
        if d.get("samtykke") is not True:
            raise HTTPFejl(400, "Du skal give samtykke, før vi gemmer din e-mail")
        self.db.tilmeld(email, "koebstjek")
        self.db.haendelse("venteliste", ctx["besoeg"])
        return {"ok": True}

    def handel(self, d, ctx):
        """Køberen fortæller, hvad bilen blev handlet til (med samtykke) – bruges til træning."""
        if d.get("samtykke") is not True:
            raise HTTPFejl(400, "Du skal give samtykke, før vi gemmer prisen")
        analyse = self._analyse(d.get("bil") or {})
        try:
            betalt = int(float(d.get("pris_betalt")))
        except (TypeError, ValueError):
            raise HTTPFejl(400, "Skriv den pris, du betalte, som et tal") from None
        nypris = KATALOG[analyse["bil"]["noegle"]].nypris
        if not (5000 <= betalt <= 1.6 * nypris) or betalt > 1.5 * analyse["bil"]["pris"]:
            raise HTTPFejl(400, "Prisen ser forkert ud – tjek den")
        b = analyse["bil"]
        self.db.gem_handel(b["noegle"], b["aargang"], b["km"], betalt, b["pris"], b["saelger"])
        self.db.haendelse("handel", ctx["besoeg"])
        return {"ok": True}

    def partner_url(self, pid, besoeg):
        for p in self.partnere:
            if p.id == pid:
                self.db.haendelse("partner_klik", besoeg, {"partner": pid})
                return p.url
        return None


def make_handler(app, bag_proxy=False):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Bilraadgiver"

        def log_message(self, fmt, *args):
            log.debug(fmt, *args)

        def _send(self, body, ctype, code=200, extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store" if ctype.startswith("application/json") else "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "script-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                             "frame-ancestors 'none'")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, d, code=200):
            self._send(json.dumps(d, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8", code)

        def _ctx(self):
            ip = self.client_address[0]
            if bag_proxy and self.headers.get("X-Forwarded-For"):
                ip = self.headers["X-Forwarded-For"].split(",")[0].strip()
            besoeg = re.sub(r"[^a-zA-Z0-9-]", "", self.headers.get("X-Besoeg", ""))[:40] or None
            return {"ip": ip, "besoeg": besoeg}

        def _body(self):
            origin = self.headers.get("Origin")
            if origin and urlparse(origin).netloc not in (self.headers.get("Host"),
                                                          self.headers.get("X-Forwarded-Host")):
                raise HTTPFejl(403, "Forespørgsel fra en anden side afvist")
            ctype = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
            if ctype != "application/json":
                raise HTTPFejl(415, "Content-Type skal være application/json")
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise HTTPFejl(400, "Ugyldig Content-Length") from None
            if n > MAX_BODY:
                raise HTTPFejl(413, "For stor forespørgsel")
            try:
                d = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                raise HTTPFejl(400, "Ugyldig JSON") from None
            if not isinstance(d, dict):
                raise HTTPFejl(400, "Forventede et JSON-objekt")
            return d

        def _handle(self, fn):
            try:
                self._json(fn())
            except HTTPFejl as e:
                self._json({"fejl": str(e)}, e.status)
            except Exception:
                traceback.print_exc()
                self._json({"fejl": "Intern fejl"}, 500)

        def do_GET(self):
            u = urlparse(self.path)
            if u.path in SIDER:
                with open(os.path.join(STATIC, SIDER[u.path]), "rb") as f:
                    return self._send(f.read(), "text/html; charset=utf-8")
            if u.path == "/api/katalog":
                return self._handle(app.katalog)
            m = re.fullmatch(r"/gaa/([a-z0-9-]{2,40})", u.path)
            if m:
                besoeg = (parse_qs(u.query).get("b") or [None])[0]
                url = app.partner_url(m.group(1), re.sub(r"[^a-zA-Z0-9-]", "", besoeg or "")[:40] or None)
                if not url:
                    return self._json({"fejl": "ukendt partner"}, 404)
                return self._send(b"", "text/plain", 302, {"Location": url})
            self._json({"fejl": "ukendt"}, 404)

        def do_POST(self):
            routes = {
                "/api/vurder": app.vurder,
                "/api/raad": app.raad,
                "/api/annonce": app.annonce,
                "/api/opslag": app.slaa_op,
                "/api/haendelse": app.haendelse,
                "/api/venteliste": app.venteliste,
                "/api/handel": app.handel,
            }
            fn = routes.get(urlparse(self.path).path)
            if not fn:
                return self._json({"fejl": "ukendt"}, 404)
            self._handle(lambda: fn(self._body(), self._ctx()))

    return Handler


def byg_prismodel(data_sti=None, db=None, brug_handler=False):
    """Træn prismodellen. Returnerer (prismodel, annoncer, indlæsningsrapport)."""
    annoncer, rapport, kilder = [], None, []
    if data_sti:
        annoncer, rapport = data.laes_annoncer(data_sti)
        kilder.append(os.path.basename(data_sti))
    if brug_handler and db and db.antal_handler():
        egne, _ = data.laes_annoncer(db.handler_csv())
        annoncer += egne
        kilder.append(f"{len(egne)} indsamlede handler")
    pm = Prismodel()
    if annoncer:
        pm.traen(annoncer, "data:" + " + ".join(kilder))
    else:
        annoncer = demo_annoncer()
        pm.traen(annoncer, "demo")
    return pm, annoncer, rapport


def main(argv=None):
    ap = argparse.ArgumentParser(description="Bilrådgiver – vurdér en brugt bil, før du køber")
    ap.add_argument("--host", default="127.0.0.1",
                    help="adresse at lytte på (0.0.0.0 for at åbne fra andre maskiner)")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--data", help="CSV med rigtige annoncer/handler (se README for format)")
    ap.add_argument("--db", default=os.environ.get("BILRAADGIVER_DB", os.path.join(ROOT, "bilraadgiver.db")),
                    help="database til målinger, venteliste og indsamlede handler")
    ap.add_argument("--brug-handler", action="store_true",
                    help="træn også på de handler, brugerne har indsendt")
    ap.add_argument("--partnere", help="JSON-fil med partnere (se docs/partnere.eksempel.json)")
    ap.add_argument("--bag-proxy", action="store_true",
                    help="appen står bag en reverse proxy (læs IP fra X-Forwarded-For)")
    ap.add_argument("--ai-pr-time", type=int, default=30, help="AI/opslag pr. bruger pr. time")
    ap.add_argument("--ai-pr-dag", type=int, default=2000, help="AI/opslag i alt pr. døgn")
    ap.add_argument("--evaluer", action="store_true", help="mål prismodellens præcision og afslut")
    ap.add_argument("--rapport", help="gem præcisionsrapporten (markdown) i denne fil")
    ap.add_argument("--statistik", action="store_true", help="vis konverteringstragten og afslut")
    ap.add_argument("--dage", type=int, default=30, help="periode for --statistik")
    ap.add_argument("--eksporter-handler", metavar="FIL", help="gem indsamlede handler som CSV og afslut")
    ap.add_argument("--vurder", nargs=4, metavar=("MODEL", "AARGANG", "KM", "PRIS"),
                    help="vurdér én bil i terminalen og afslut")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    db = DB(args.db)

    if args.statistik:
        t = db.tragt(args.dage)
        pct = lambda v: "–" if v is None else f"{v:.1f} %".replace(".", ",")
        print(f"Seneste {t['dage']} dage\n"
              f"  Besøg:                     {t['besoeg']}\n"
              f"  Vurderede en bil:          {t['vurderede']}  ({pct(t['andel_vurderer_pct'])} af besøg)\n"
              f"  Klikkede på Købstjek:      {t['klik_koebstjek']}  ({pct(t['andel_klikker_koeb_pct'])} af dem, der vurderede)\n"
              f"  Skrev sig på ventelisten:  {t['venteliste']}\n"
              f"  Venteliste i alt:          {db.antal_venteliste()}\n"
              f"  Indsamlede handler i alt:  {db.antal_handler()}\n"
              f"Målet i testen er, at mindst 3 % af dem, der vurderer en bil, klikker på Købstjek.")
        return
    if args.eksporter_handler:
        with open(args.eksporter_handler, "w", encoding="utf-8") as f:
            f.write(db.handler_csv())
        print(f"Gemte {db.antal_handler()} handler i {args.eksporter_handler}")
        return

    try:
        pm, annoncer, indlaesning = byg_prismodel(args.data, db, args.brug_handler)
    except (OSError, ValueError) as e:
        sys.exit(f"Kunne ikke læse data: {e}")
    info = pm.info()
    if indlaesning:
        log.info("Læste %d linjer, brugte %d. Sprunget over: %s", indlaesning["laest"],
                 indlaesning["brugt"], indlaesning["sprunget"] or "ingen")
    log.info("Prismodel trænet på %d annoncer (%s): median fejl %.1f%%",
             info["annoncer"], info["datakilde"], info["median_fejl_pct"])
    if info["datakilde"] == "demo":
        log.warning("Prismodellen bruger DEMO-data. Brug --data annoncer.csv for rigtige priser.")

    if args.evaluer:
        try:
            tekst = data.rapport_tekst(data.evaluer(annoncer), indlaesning)
        except ValueError as e:
            sys.exit(str(e))
        if args.rapport:
            with open(args.rapport, "w", encoding="utf-8") as f:
                f.write(tekst + "\n")
            print(f"Rapporten er gemt i {args.rapport}")
        print(tekst)
        return

    partnerliste = partnere.laes(args.partnere) if args.partnere else []
    app = Raadgiver(pm, db, opslag.fra_miljoe(), partnerliste,
                    begraenser=Begraenser(args.ai_pr_time, args.ai_pr_dag))

    if args.vurder:
        model, aargang, km, pris = args.vurder
        try:
            a = app._analyse({"model": model, "aargang": aargang, "km": km, "pris": pris})
        except HTTPFejl as e:
            sys.exit(str(e))
        print(a["resume"])
        for f in a["flag"]:
            print(f"  [{f['niveau']}] {f['titel']}: {f['tekst']}")
        return

    log.info("Nummerpladeopslag: %s · partnere: %d", app.opslag.udbyder.navn, len(partnerliste))
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(app, args.bag_proxy))
    log.info("Bilrådgiver kører på http://%s:%d",
             "localhost" if args.host in ("127.0.0.1", "0.0.0.0") else args.host, args.port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
