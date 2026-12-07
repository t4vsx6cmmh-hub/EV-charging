"""Bilrådgiver – lokal webserver med API og brugerflade.

Start:  python3 -m bilraadgiver                       (demo-data, http://localhost:8090)
        python3 -m bilraadgiver --data annoncer.csv   (træn på rigtige annoncer)
        python3 -m bilraadgiver --vurder tesla-model-3 2021 85000 189000   (i terminalen)
"""
import argparse
import json
import logging
import os
import sys
import traceback
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from . import ai
from .katalog import MODELLER, ejerafgift_aar
from .prismodel import Prismodel, demo_annoncer, laes_csv
from .raadgiver import Bil, Inputfejl, kort_resume, vurder

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIDE = os.path.join(ROOT, "static", "bilraadgiver.html")
MAX_BODY = 64_000
log = logging.getLogger("bilraadgiver")


class HTTPFejl(Exception):
    def __init__(self, status, tekst):
        super().__init__(tekst)
        self.status = status


class Raadgiver:
    """Applikationen: holder den trænede prismodel og svarer på API-kald."""

    def __init__(self, prismodel, ai_klient=None):
        self.prismodel = prismodel
        self._ai_klient = ai_klient   # til tests; ellers oprettes den ved behov

    def _ai(self):
        return self._ai_klient or ai.klient()

    def katalog(self):
        return {
            "modeller": [{
                "noegle": m.noegle, "maerke": m.maerke, "model": m.model,
                "drivmiddel": m.drivmiddel, "segment": m.segment, "nypris": m.nypris,
                "palidelighed": m.palidelighed, "ejerafgift": ejerafgift_aar(m),
                "annoncer": self.prismodel.antal_for_model(m.noegle),
            } for m in MODELLER],
            "prismodel": self.prismodel.info(),
        }

    def vurder(self, data):
        try:
            bil = Bil.fra_dict(data)
        except Inputfejl as e:
            raise HTTPFejl(400, str(e)) from None
        analyse = vurder(bil, self.prismodel)
        analyse["resume"] = kort_resume(analyse)
        return analyse

    def raad(self, data):
        """AI-forklaring; falder tilbage til regelbaseret tekst, hvis AI ikke er tilgængelig."""
        analyse = self.vurder(data.get("bil") or {})
        try:
            tekst = ai.raad(analyse, spoergsmaal=(data.get("spoergsmaal") or "").strip() or None,
                            annoncetekst=(data.get("annoncetekst") or "").strip() or None,
                            k=self._ai())
            return {"kilde": "ai", "tekst": tekst}
        except ai.AIUtilgaengelig as e:
            return {"kilde": "regler", "tekst": analyse["resume"], "besked": str(e)}

    def annonce(self, data):
        tekst = (data.get("tekst") or "").strip()
        if len(tekst) < 20:
            raise HTTPFejl(400, "Indsæt annoncens tekst (mindst et par linjer)")
        try:
            felter = ai.udtraek_annonce(tekst, k=self._ai())
        except ai.AIUtilgaengelig as e:
            raise HTTPFejl(503, str(e)) from None
        return {"felter": felter}


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Bilraadgiver"

        def log_message(self, fmt, *args):
            log.debug(fmt, *args)

        def _send(self, body, ctype, code=200):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store" if ctype.startswith("application/json") else "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "script-src 'self' 'unsafe-inline'; img-src 'self' data:")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data, code=200):
            self._send(json.dumps(data, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8", code)

        def _body(self):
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
                data = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                raise HTTPFejl(400, "Ugyldig JSON") from None
            if not isinstance(data, dict):
                raise HTTPFejl(400, "Forventede et JSON-objekt")
            return data

        def _handle(self, fn):
            try:
                self._json(fn())
            except HTTPFejl as e:
                self._json({"fejl": str(e)}, e.status)
            except Exception:
                traceback.print_exc()
                self._json({"fejl": "Intern fejl"}, 500)

        def do_GET(self):
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                with open(SIDE, "rb") as f:
                    return self._send(f.read(), "text/html; charset=utf-8")
            if path == "/api/katalog":
                return self._handle(app.katalog)
            self._json({"fejl": "ukendt"}, 404)

        def do_POST(self):
            routes = {
                "/api/vurder": app.vurder,
                "/api/raad": app.raad,
                "/api/annonce": app.annonce,
            }
            fn = routes.get(urlparse(self.path).path)
            if not fn:
                return self._json({"fejl": "ukendt"}, 404)
            self._handle(lambda: fn(self._body()))

    return Handler


def byg_prismodel(data_sti=None):
    pm = Prismodel()
    if data_sti:
        pm.traen(laes_csv(data_sti, date.today()), f"csv:{os.path.basename(data_sti)}")
    else:
        pm.traen(demo_annoncer(), "demo")
    return pm


def main(argv=None):
    ap = argparse.ArgumentParser(description="Bilrådgiver – vurdér en brugt bil, før du køber")
    ap.add_argument("--host", default="127.0.0.1",
                    help="adresse at lytte på (0.0.0.0 for at åbne fra telefonen på hjemmenettet)")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--data", help="CSV med rigtige annoncer: model,aargang,km,pris[,ejere]")
    ap.add_argument("--vurder", nargs=4, metavar=("MODEL", "AARGANG", "KM", "PRIS"),
                    help="vurdér én bil i terminalen og afslut")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    pm = byg_prismodel(args.data)
    info = pm.info()
    log.info("Prismodel trænet på %d annoncer (%s): median fejl %.1f%%, R² %.2f",
             info["annoncer"], info["datakilde"], info["median_fejl_pct"], info["r2"])
    if info["datakilde"] == "demo":
        log.warning("Prismodellen bruger DEMO-data. Brug --data annoncer.csv for rigtige priser.")
    app = Raadgiver(pm)

    if args.vurder:
        model, aargang, km, pris = args.vurder
        try:
            a = app.vurder({"model": model, "aargang": aargang, "km": km, "pris": pris})
        except HTTPFejl as e:
            sys.exit(str(e))
        print(a["resume"])
        for f in a["flag"]:
            print(f"  [{f['niveau']}] {f['titel']}: {f['tekst']}")
        return

    srv = ThreadingHTTPServer((args.host, args.port), make_handler(app))
    log.info("Bilrådgiver kører på http://%s:%d", "localhost" if args.host in ("127.0.0.1", "0.0.0.0") else args.host, args.port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
