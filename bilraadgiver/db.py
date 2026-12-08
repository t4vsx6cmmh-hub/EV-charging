"""Lokal SQLite-database med det, appen selv indsamler.

Privatliv:
- Ingen cookies, ingen IP-adresser og intet, der identificerer en person, i målingerne.
  Et "besøgs-id" er et tilfældigt tal, som siden laver ved hver indlæsning.
- E-mail gemmes kun på ventelisten, når brugeren selv har givet samtykke, og
  kan slettes med slet_email().
- Købspriser gemmes kun med samtykke og uden nummerplade eller stelnummer.
"""
import csv
import io
import json
import sqlite3
import threading
import time

SKEMA = """
CREATE TABLE IF NOT EXISTS haendelser (
  ts INTEGER NOT NULL, type TEXT NOT NULL, besoeg TEXT, data TEXT
);
CREATE INDEX IF NOT EXISTS haendelser_ts ON haendelser(ts);
CREATE TABLE IF NOT EXISTS venteliste (
  ts INTEGER NOT NULL, email TEXT NOT NULL UNIQUE, kilde TEXT
);
CREATE TABLE IF NOT EXISTS handler (
  ts INTEGER NOT NULL, model TEXT NOT NULL, aargang INTEGER NOT NULL, km INTEGER NOT NULL,
  pris_annonce INTEGER, pris_betalt INTEGER NOT NULL, saelger TEXT
);
"""
HAENDELSESTYPER = {
    "besoeg", "vurdering", "raad", "annonce", "opslag", "koebstjek_klik",
    "venteliste", "handel", "partner_klik", "partner_vist",
}


class DB:
    def __init__(self, sti=":memory:"):
        self._lock = threading.Lock()
        self._con = sqlite3.connect(sti, check_same_thread=False)
        self._con.executescript(SKEMA)

    def close(self):
        with self._lock:
            self._con.close()

    def __del__(self):
        try:
            self._con.close()
        except Exception:
            pass

    def _x(self, sql, args=()):
        with self._lock:
            cur = self._con.execute(sql, args)
            self._con.commit()
            return cur.fetchall()

    # ---------- målinger ----------
    def haendelse(self, type_, besoeg=None, data=None, ts=None):
        if type_ not in HAENDELSESTYPER:
            raise ValueError(f"Ukendt hændelse: {type_}")
        besoeg = (str(besoeg)[:40] if besoeg else None)
        self._x("INSERT INTO haendelser VALUES (?,?,?,?)",
                (int(ts or time.time()), type_, besoeg,
                 json.dumps(data, ensure_ascii=False)[:1000] if data else None))

    def tragt(self, dage=30, nu=None):
        """Konverteringstragt for de seneste dage: antal besøg med hver hændelse."""
        fra = int((nu or time.time()) - dage * 86400)
        rows = self._x("SELECT type, COUNT(*), COUNT(DISTINCT besoeg) FROM haendelser "
                       "WHERE ts >= ? GROUP BY type", (fra,))
        antal = {t: {"haendelser": n, "besoeg": b} for t, n, b in rows}

        def b(t):
            return antal.get(t, {}).get("besoeg", 0)

        besoeg, vurd, klik = b("besoeg"), b("vurdering"), b("koebstjek_klik")
        return {
            "dage": dage,
            "besoeg": besoeg,
            "vurderede": vurd,
            "klik_koebstjek": klik,
            "venteliste": b("venteliste"),
            "andel_vurderer_pct": round(100 * vurd / besoeg, 1) if besoeg else None,
            "andel_klikker_koeb_pct": round(100 * klik / vurd, 1) if vurd else None,
            "alle": antal,
        }

    # ---------- venteliste ----------
    def tilmeld(self, email, kilde="koebstjek"):
        self._x("INSERT OR IGNORE INTO venteliste VALUES (?,?,?)",
                (int(time.time()), email.strip().lower(), kilde))

    def slet_email(self, email):
        self._x("DELETE FROM venteliste WHERE email = ?", (email.strip().lower(),))

    def antal_venteliste(self):
        return self._x("SELECT COUNT(*) FROM venteliste")[0][0]

    # ---------- købspriser fra brugerne ----------
    def gem_handel(self, model, aargang, km, pris_betalt, pris_annonce=None, saelger=None):
        self._x("INSERT INTO handler VALUES (?,?,?,?,?,?,?)",
                (int(time.time()), model, int(aargang), int(km),
                 int(pris_annonce) if pris_annonce else None, int(pris_betalt), saelger))

    def handler_csv(self):
        """Indsamlede handler i samme format, som --data kan læse."""
        ud = io.StringIO()
        w = csv.writer(ud)
        w.writerow(["model", "aargang", "km", "pris", "pris_annonce", "saelger", "dato"])
        for ts, model, aargang, km, annonce, betalt, saelger in self._x(
                "SELECT * FROM handler ORDER BY ts"):
            w.writerow([model, aargang, km, betalt, annonce or "", saelger or "",
                        time.strftime("%Y-%m-%d", time.localtime(ts))])
        return ud.getvalue()

    def antal_handler(self):
        return self._x("SELECT COUNT(*) FROM handler")[0][0]
