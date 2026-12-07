"""Statistisk prismodel for brugtbiler.

Modellen lærer, hvordan en bils pris falder med alder og kilometer, ud fra en
samling annoncer/handler:

1. Ridge-regression på  log(pris / nypris)  med alder, km, drivmiddel,
   pålidelighed og samspil (fx at elbiler taber sig hurtigere med alderen).
2. Empirisk Bayes-korrektion pr. model: hvis en bestemt model systematisk
   handles over/under, hvad den generelle kurve siger, flyttes skønnet – men
   kun så meget, som antallet af observationer berettiger.
3. Spredningen af fejlene (residualerne) giver et prisinterval og en
   "percentil" for den pris, sælger beder om.

Præcisionen måles på et testsæt (20 %), som modellen ikke er trænet på.

Uden rigtige data trænes modellen på DEMO-annoncer, som er simuleret ud fra
katalogets nypriser. De er kun til at prøve appen – resultatet er markeret.
"""
import csv
import math
import random
from dataclasses import dataclass

from .katalog import KATALOG, MODELLER, find

Z80 = 1.2816      # 80 %-interval for normalfordelingen
KRYMP = 15        # empirisk Bayes: antal observationer, hvor modelkorrektionen tæller halvt


@dataclass
class Annonce:
    noegle: str
    alder: float      # år
    km: int
    pris: int
    ejere: int = 1


def alder_fra_aargang(aargang, idag):
    """Alder i år for en bil af en given årgang (antager midt på året)."""
    return max(0.25, idag.year + (idag.timetuple().tm_yday / 365.0) - (aargang + 0.5))


def _features(model, alder, km):
    km100 = km / 100000.0
    el = 1.0 if model.drivmiddel == "el" else 0.0
    plugin = 1.0 if model.drivmiddel == "plugin" else 0.0
    hybrid = 1.0 if model.drivmiddel == "hybrid" else 0.0
    diesel = 1.0 if model.drivmiddel == "diesel" else 0.0
    pal = model.palidelighed - 3.0
    return [
        1.0, alder, alder * alder, km100, km100 * km100,
        el, el * alder, el * km100,
        plugin, plugin * alder, hybrid, diesel, diesel * km100,
        pal, pal * alder,
    ]


def _loes(A, b):
    """Løs A x = b med Gauss-elimination og delvis pivotering."""
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        piv = M[c][c]
        if abs(piv) < 1e-12:
            raise ValueError("Singulært ligningssystem – for lidt data")
        for r in range(c + 1, n):
            f = M[r][c] / piv
            if f:
                for k in range(c, n + 1):
                    M[r][k] -= f * M[c][k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (M[r][n] - sum(M[r][k] * x[k] for k in range(r + 1, n))) / M[r][r]
    return x


def _ridge(X, y, lam):
    p = len(X[0])
    A = [[0.0] * p for _ in range(p)]
    b = [0.0] * p
    for xi, yi in zip(X, y):
        for i in range(p):
            b[i] += xi[i] * yi
            xii = xi[i]
            row = A[i]
            for j in range(p):
                row[j] += xii * xi[j]
    for i in range(1, p):          # skæringen straffes ikke
        A[i][i] += lam
    return _loes(A, b)


def normal_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


class Prismodel:
    def __init__(self, lam=1.0):
        self.lam = lam
        self.beta = None
        self.bias = {}
        self.sigma = 0.15
        self.annoncer = []
        self.datakilde = "ingen"
        self.metrik = {}

    # ---------- træning ----------
    def _fit(self, annoncer):
        X, y = [], []
        for a in annoncer:
            m = KATALOG[a.noegle]
            X.append(_features(m, a.alder, a.km))
            y.append(math.log(a.pris / m.nypris))
        beta = _ridge(X, y, self.lam)
        res = {}
        for a, xi, yi in zip(annoncer, X, y):
            r = yi - sum(b * v for b, v in zip(beta, xi))
            res.setdefault(a.noegle, []).append(r)
        bias = {k: sum(v) / (len(v) + KRYMP) for k, v in res.items()}
        alle = [r - bias[k] for k, v in res.items() for r in v]
        sigma = math.sqrt(sum(r * r for r in alle) / max(1, len(alle) - len(beta)))
        return beta, bias, sigma

    def traen(self, annoncer, datakilde, seed=1):
        annoncer = [a for a in annoncer if a.noegle in KATALOG and a.pris > 0]
        if len(annoncer) < 50:
            raise ValueError(f"For få brugbare annoncer ({len(annoncer)}) – der skal mindst være 50")
        rnd = random.Random(seed)
        idx = list(range(len(annoncer)))
        rnd.shuffle(idx)
        cut = int(len(idx) * 0.8)
        train = [annoncer[i] for i in idx[:cut]]
        test = [annoncer[i] for i in idx[cut:]]

        # 1) mål præcisionen på data, modellen ikke har set
        self.beta, self.bias, self.sigma = self._fit(train)
        fejl = [abs(self._estimat_log(a.noegle, a.alder, a.km) - math.log(a.pris)) for a in test]
        abs_pct = sorted(abs(math.exp(e) - 1) for e in fejl)
        log_y = [math.log(a.pris) for a in test]
        mean_y = sum(log_y) / len(log_y)
        ss_tot = sum((v - mean_y) ** 2 for v in log_y)
        ss_res = sum(e * e for e in fejl)
        inde = sum(1 for e in fejl if e <= Z80 * self.sigma) / len(fejl)
        self.metrik = {
            "annoncer": len(annoncer),
            "traening": len(train),
            "test": len(test),
            "median_fejl_pct": round(100 * abs_pct[len(abs_pct) // 2], 1),
            "r2": round(1 - ss_res / ss_tot, 3),
            "interval_daekning_pct": round(100 * inde, 1),
        }
        # 2) træn den endelige model på alle data
        self.beta, self.bias, self.sigma = self._fit(annoncer)
        self.annoncer = annoncer
        self.datakilde = datakilde
        return self.metrik

    # ---------- forudsigelse ----------
    def _estimat_log(self, noegle, alder, km):
        m = find(noegle)
        x = _features(m, alder, km)
        return (math.log(m.nypris) + sum(b * v for b, v in zip(self.beta, x))
                + self.bias.get(noegle, 0.0))

    def estimat(self, noegle, alder, km):
        """Forventet handelspris og 80 %-interval i kr."""
        mu = self._estimat_log(noegle, alder, km)
        return {
            "pris": round(math.exp(mu), -2),
            "lav": round(math.exp(mu - Z80 * self.sigma), -2),
            "hoej": round(math.exp(mu + Z80 * self.sigma), -2),
        }

    def percentil(self, noegle, alder, km, pris):
        """Hvor stor en andel af tilsvarende biler, der forventes at være billigere."""
        z = (math.log(pris) - self._estimat_log(noegle, alder, km)) / self.sigma
        return round(100 * normal_cdf(z))

    def sammenlignelige(self, noegle, alder, km, antal=5):
        """De nærmeste annoncer for samme model (til gennemsigtighed i appen)."""
        kandidater = [a for a in self.annoncer if a.noegle == noegle]
        kandidater.sort(key=lambda a: abs(a.alder - alder) / 1.5 + abs(a.km - km) / 30000)
        return [{"alder": round(a.alder, 1), "km": a.km, "pris": a.pris}
                for a in kandidater[:antal]]

    def antal_for_model(self, noegle):
        return sum(1 for a in self.annoncer if a.noegle == noegle)

    def info(self):
        return {"datakilde": self.datakilde, "sigma": round(self.sigma, 3), **self.metrik}


# ---------- data ----------
def demo_annoncer(n=4000, seed=42):
    """Simulerede annoncer til at prøve appen. De bygger på katalogets nypriser
    og et typisk dansk værditab – de er IKKE rigtige markedsdata."""
    rnd = random.Random(seed)
    ud = []
    for _ in range(n):
        m = rnd.choice(MODELLER)
        alder = rnd.uniform(0.5, 12.0)
        km_aar = rnd.lognormvariate(math.log(22000 if m.drivmiddel == "diesel" else 14500), 0.35)
        km = int(alder * km_aar)
        tab = 0.075 * alder + 0.18 * km / 100000 + 0.05        # generelt værditab (log)
        if m.drivmiddel == "el":
            tab += 0.015 * alder + 0.04 * km / 100000
            if not m.batteri_aktiv_koeling:
                tab += 0.03 * alder
        elif m.drivmiddel == "plugin":
            tab += 0.02 * alder
        elif m.drivmiddel == "diesel":
            tab += 0.08 * km / 100000
        tab -= 0.012 * (m.palidelighed - 3) * alder
        tab += rnd.gauss(0, 0.09)
        ejere = 1 + int(alder / 4 + rnd.random() * 1.5)
        pris = int(round(m.nypris * math.exp(-tab), -3))
        ud.append(Annonce(m.noegle, alder, km, max(pris, 5000), ejere))
    return ud


def laes_csv(sti, idag):
    """Læs rigtige annoncer/handler fra CSV.

    Kolonner: model (nøgle fra kataloget), aargang, km, pris  [ejere]
    Linjer med ukendt model eller ugyldige tal springes over."""
    ud = []
    with open(sti, newline="", encoding="utf-8-sig") as f:
        for raekke in csv.DictReader(f):
            try:
                noegle = raekke["model"].strip()
                if noegle not in KATALOG:
                    continue
                ud.append(Annonce(
                    noegle,
                    alder_fra_aargang(int(raekke["aargang"]), idag),
                    int(float(raekke["km"])),
                    int(float(raekke["pris"])),
                    int(raekke.get("ejere") or 1),
                ))
            except (KeyError, ValueError):
                continue
    return ud
