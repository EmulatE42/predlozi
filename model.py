"""
Model: procena raspodele statistike igrača na sledećoj utakmici.

  očekivanje = očekivani minuti × učinak po minutu × kontekst

MINUTI
  - prosek poslednjih 3, 5 i 10 utakmica i cele sezone (MINUTI_TEZINE)
  - uloga: minuti kao starter / sa klupe, po tome kako je počinjao poslednje utakmice (UDEO_ULOGE)
  - utakmice u kojima je izbačen sa 5 ličnih manje se računaju (FAUL_TEZINA)
  - očekivana razlika na utakmici: u ubedljivim mečevima starteri igraju kraće (UTICAJ_RAZLIKE)
  - dva meča u nedelji / putovanje (UTICAJ_ODMORA)
  - saigrači van sastava: njihovi minuti idu igračima iste pozicije (UTICAJ_ODSUTNIH_MIN)
  - novi igrač na istoj poziciji: veća težina utakmica od njegovog dolaska (UTICAJ_NOVOG_IGRACA)
  - rasipanje minuta ulazi u širinu raspodele

UČINAK PO MINUTU
  - poslednjih 5 i 10 utakmica, cela sezona, a prošla sezona kao početna procena (UCINAK_TEZINE)
  - poeni i trojke iz šuteva po minutu × procenat šuta vraćen ka proseku pozicije (UDEO_SUTA)
  - usage: kad saigrač fali, njegovi šutevi/asistencije/skokovi se dele ostalima (UTICAJ_ODSUTNIH)

PROTIVNIK
  - tempo obe ekipe (broj poseda) (UTICAJ_TEMPA)
  - koliko protivnik dozvoljava u odnosu na očekivanje (odbrambeni rejting za poene), po poziciji
    igrača (DvP), cela sezona + poslednjih 5 utakmica (UTICAJ_PROTIVNIKA)
  - skokovi: koliko protivnik promašuje i koliko skuplja u napadu / odbrani (SKOKOVI_STRUKTURNO)
  - igrač koji fali protivniku (UTICAJ_ODSUTNIH_PROTIVNIKA)

KONTEKST
  - domaći teren, odmor (dva meča u nedelji) i putovanje od prethodne utakmice

RASPODELA
  - negativna binomna (poeni, skokovi, ...), normalna za PIR (može biti negativan)
  - mešavina po minutima (MESAVINA_MINUTA): minuti su neizvesni (normalno oko očekivanih), a za svaki
    ishod minuta učinak je negativna binomna. Ista varijansa kao ranije, ali manje "nagnuta" udesno, pa
    P(više) na granicama oko proseka nije sistematski preniska (test 23.12.2026: log-skor 2.4525 -> 2.4405)
  - bez mešavine: varijansa = rasipanje pri datim minutima × očekivanje + (učinak po minutu)² × varijansa minuta

Sve konstante su u podesavanja.py.
"""
import math
from bisect import bisect_left
from datetime import datetime

import podesavanja as P

OSNOVNE = ["PTS", "REB", "AST", "3PM", "STL", "BLK", "TO", "PIR"]
KOMBINACIJE = {"PRA": ["PTS", "REB", "AST"], "PR": ["PTS", "REB"], "PA": ["PTS", "AST"], "RA": ["REB", "AST"]}
# statistika -> delovi koje model projektuje posebno (skokovi = napad + odbrana)
ATOMI = {"PTS": ["PTS"], "REB": ["OREB", "DREB"], "AST": ["AST"], "3PM": ["3PM"], "STL": ["STL"],
         "BLK": ["BLK"], "TO": ["TO"], "PIR": ["PIR"]}
# veličine koje se mere po minutu
KOMP = ["PTS", "3PM", "OREB", "DREB", "AST", "STL", "BLK", "TO", "PIR", "FGA2", "FGA3", "FTA"]
SUME = KOMP + ["FGM2", "FGM3", "FTM", "REB"]
# po kojoj veličini se deli učinak saigrača koji fali
GRUPA = {"PTS": "USG", "3PM": "USG", "FGA2": "USG", "FGA3": "USG", "FTA": "USG", "TO": "USG", "PIR": "USG",
         "AST": "AST", "OREB": "OREB", "DREB": "DREB", "STL": "STL", "BLK": "BLK"}
# faktor domaćeg terena: koja osnovna statistika predstavlja deo
DOM_KLJUC = {"OREB": "REB", "DREB": "REB", "FGA2": "PTS", "FGA3": "3PM", "FTA": "PTS"}

# dvorane (naziv iz EuroLeague rasporeda) -> (geografska širina, dužina)
DVORANE = {
    "ASTROBALLE": (45.77, 4.88), "LDLC ARENA": (45.77, 4.98),
    "PALAU BLAUGRANA": (41.38, 2.12), "BUESA ARENA": (42.85, -2.66),
    "TURKCELL BASKETBALL DEVELOPMENT CENTER": (40.99, 28.90), "COCA-COLA ARENA": (25.20, 55.26),
    "ARENA 8888 SOFIA": (42.68, 23.34), "ARENA BOTEVGRAD": (42.90, 23.79),
    "MOVISTAR ARENA": (40.42, -3.67), "WIZINK CENTER": (40.42, -3.67), "UNIPOL FORUM": (45.41, 9.15),
    "SAP GARDEN": (48.18, 11.55), "BMW PARK": (48.11, 11.51), "AUDI DOME": (48.11, 11.51),
    "PEACE AND FRIENDSHIP STADIUM": (37.94, 23.67), "SUNEL ARENA": (38.08, 23.70),
    "ROIG ARENA": (39.46, -0.36), "PABELLON FUENTE DE SAN LUIS": (39.46, -0.36),
    "TELEKOM CENTER ATHENS": (38.04, 23.79), "OAKA": (38.04, 23.79),
    "ALEKSANDAR NIKOLIC HALL": (44.81, 20.47), "BELGRADE ARENA": (44.81, 20.42),
    "ACCOR ARENA": (48.84, 2.38), "ADIDAS ARENA": (48.90, 2.36),
    "SPYROS KYPRIANOU ATHLETIC CENTER": (34.70, 33.03), "ULKER SPORTS AND EVENT HALL": (40.99, 29.11),
    "SINAN ERDEM DOME": (40.99, 28.83), "PALADOZZA": (44.49, 11.33), "UNIPOL HALL": (44.52, 11.37),
    "VIRTUS ARENA": (44.52, 11.37), "ZALGIRIO ARENA": (54.89, 23.92),
}
# rezerva ako dvorana nije poznata: grad kluba
KLUBOVI = {
    "ASV": (45.77, 4.98), "BAR": (41.38, 2.12), "BAS": (42.85, -2.66), "BES": (40.99, 28.90),
    "DUB": (25.20, 55.26), "HTA": (42.68, 23.34), "IST": (40.99, 28.90), "MAD": (40.42, -3.67),
    "MIL": (45.41, 9.15), "MUN": (48.18, 11.55), "OLY": (37.94, 23.67), "PAM": (39.46, -0.36),
    "PAN": (38.04, 23.79), "PAR": (44.81, 20.42), "PRS": (48.90, 2.36), "RED": (44.81, 20.42),
    "TEL": (34.70, 33.03), "ULK": (40.99, 29.11), "VIR": (44.52, 11.37), "ZAL": (54.89, 23.92),
    "MCO": (43.73, 7.42), "ALB": (52.52, 13.40),
}


def delovi(stat):
    return KOMBINACIJE.get(stat, [stat])


def vrednost(red, stat):
    return sum(red[s] for s in delovi(stat))


def atomi(stat):
    return [a for s in delovi(stat) for a in ATOMI[s]]


def _q(r, s):
    if s == "USG":
        return r["FGA2"] + r["FGA3"] + 0.44 * r["FTA"] + r["TO"]
    return r.get(s, 0)


def _dt(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _km(a, b):
    if not a or not b:
        return 0.0
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(min(1.0, h)))


def _norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _medijana(v, rezerva):
    v = sorted(v)
    return v[len(v) // 2] if v else rezerva


def _skupi(n, vrednost, k, ka=1.0):
    """Vrednost izmerena na n utakmica, skupljena ka 'ka' kao da ima još k utakmica."""
    return (n * vrednost + k * ka) / (n + k) if n + k > 0 else ka


def _ocekivana_aps_razlika(m, s):
    """E|X| za X ~ N(m, s²)."""
    return s * math.sqrt(2 / math.pi) * math.exp(-m * m / (2 * s * s)) + m * (1 - 2 * _norm_cdf(-m / s))


_PROSLA_KES = {}


# ------------------------------------------------------------------
# Kontekst lige
# ------------------------------------------------------------------
class Liga:
    def __init__(self, logovi, utakmice=None, pozicije=None, prosla=None):
        self.logovi = logovi
        self.poz_izvor = pozicije or {}
        self.prosla = prosla or {}
        self._kes = {}
        mm = P.MIN_MINUTA_ZA_UTAKMICU

        # --- zbir po (utakmica, tim)
        tg = {}
        for pid, redovi in logovi.items():
            for r in redovi:
                k = (r["game"], r["team"])
                t = tg.get(k)
                if t is None:
                    t = tg[k] = {"game": r["game"], "team": r["team"], "opp": r["opp"], "home": r["home"],
                                 "utc": r["utc"], "round": r["round"], "igraci": {}, **{s: 0 for s in SUME}}
                for s in SUME:
                    t[s] += r.get(s, 0)
                if r["min"] > 0:
                    t["igraci"][pid] = r["min"]
        for t in tg.values():
            t["poss"] = t["FGA2"] + t["FGA3"] + 0.44 * t["FTA"] - t["OREB"] + t["TO"]
        for t in tg.values():
            o = tg.get((t["game"], t["opp"]))
            t["o"] = o
            t["gp"] = (t["poss"] + o["poss"]) / 2 if o else t["poss"]
            t["margin"] = t["PTS"] - o["PTS"] if o else 0
        self.tg = tg
        timske = [t for t in tg.values() if t["o"]]
        n = max(len(timske), 1)
        self.prosek = {s: sum(t[s] for t in timske) / n for s in OSNOVNE}
        self.lg_poss = sum(t["gp"] for t in timske) / n if timske else 72.0

        self.po_timu = {}
        for t in timske:
            self.po_timu.setdefault(t["team"], []).append(t)
        for l in self.po_timu.values():
            l.sort(key=lambda t: t["utc"])
        self.prvi = {}
        for tim, l in self.po_timu.items():
            for t in l:
                for pid in t["igraci"]:
                    self.prvi.setdefault((tim, pid), t["utc"])

        # --- tempo i jačina timova (prosečna razlika)
        self.tempo = {tim: (sum(t["gp"] for t in l) + 4 * self.lg_poss) / (len(l) + 4)
                      for tim, l in self.po_timu.items()}
        self.rejting = {tim: sum(t["margin"] for t in l) / (len(l) + 3) for tim, l in self.po_timu.items()}
        dom = [t for t in timske if t["home"]]
        self.hca = sum(t["margin"] for t in dom) / len(dom) if dom else 3.0
        ost = [t["margin"] - self._ocekivana_razlika(t["team"], t["opp"], True) for t in dom]
        self.sigma_razlike = max(9.0, math.sqrt(sum(x * x for x in ost) / len(ost))) if len(ost) >= 10 else 12.0
        ea = [_ocekivana_aps_razlika(self._ocekivana_razlika(t["team"], t["opp"], True), self.sigma_razlike)
              for t in dom]
        self.ref_aps_razlika = sum(ea) / len(ea) if ea else 10.0
        self.prosek_aps_razlike = sum(abs(t["margin"]) for t in dom) / len(dom) if dom else 10.0

        # --- domaći teren (zbir statistike kod kuće / u gostima u odnosu na prosek)
        gos = [t for t in timske if not t["home"]]
        self.faktor_doma = {True: {}, False: {}}
        for s in OSNOVNE:
            avg = self.prosek[s] or 1
            for kuca, lista in ((True, dom), (False, gos)):
                raw = (sum(t[s] for t in lista) / len(lista)) / avg if lista else 1.0
                self.faktor_doma[kuca][s] = 1 + P.UTICAJ_DOMACINA * (raw - 1)

        # --- skokovi: promašaji protivnika i skok u napadu/odbrani
        def _miss(t):
            return t["FGA2"] + t["FGA3"] - t["FGM2"] - t["FGM3"]
        sp = sum(t["poss"] for t in timske) or 1
        lg_miss = sum(_miss(t) for t in timske) / sp
        sor = sum(t["OREB"] for t in timske)
        lg_oreb = sor / max(sor + sum(t["o"]["DREB"] for t in timske), 1)
        K = P.K_PROTIVNIK_UTAKMICA
        self.skok_dreb, self.skok_oreb = {}, {}
        for tim, l in self.po_timu.items():
            miss = sum(_miss(t) for t in l) / max(sum(t["poss"] for t in l), 1)
            oreb = sum(t["OREB"] for t in l) / max(sum(t["OREB"] + t["o"]["DREB"] for t in l), 1)
            dreb = sum(t["DREB"] for t in l) / max(sum(t["DREB"] + t["o"]["OREB"] for t in l), 1)
            # igrač PROTIV ovog tima: više njihovih promašaja i manje njihovih skokova u napadu = više skokova u odbrani
            raw_d = (miss / lg_miss if lg_miss else 1) * ((1 - oreb) / (1 - lg_oreb) if lg_oreb < 1 else 1)
            # njihov slabiji skok u odbrani = više skokova u napadu za igrača
            raw_o = (1 - dreb) / lg_oreb if lg_oreb else 1
            self.skok_dreb[tim] = _skupi(len(l), raw_d, K)
            self.skok_oreb[tim] = _skupi(len(l), raw_o, K)

        # --- učinak igrača (norma) i odstupanja: protivnik, pozicija, odmor/putovanje, razlika
        self.raspored_tima = {}
        for g in (utakmice or []):
            mesto = DVORANE.get(g.get("dvorana") or "") or KLUBOVI.get(g["home"])
            for tim in (g["home"], g["away"]):
                self.raspored_tima.setdefault(tim, []).append((g["utc"], mesto))
        if not utakmice:
            for t in timske:
                self.raspored_tima.setdefault(t["team"], []).append(
                    (t["utc"], KLUBOVI.get(t["team"] if t["home"] else t["opp"])))
        for l in self.raspored_tima.values():
            l.sort(key=lambda x: x[0])
        self._utc_tima = {tim: [x[0] for x in l] for tim, l in self.raspored_tima.items()}

        self.norm = {}
        for pid, redovi in logovi.items():
            igr = [r for r in redovi if r["min"] >= mm and (r["game"], r["team"]) in tg]
            tot = sum(r["min"] for r in igr)
            if len(igr) < 3 or tot < 60:
                continue
            adj = sum(r["min"] * tg[(r["game"], r["team"])]["gp"] / self.lg_poss for r in igr)
            self.norm[pid] = {"min": tot / len(igr), "start": sum(r["starter"] for r in igr) / len(igr),
                              "rate": {s: sum(r[s] for r in igr) / adj for s in KOMP}}

        self.opp_s, self.opp_poz, self.opp_game, self.umor = {}, {}, {}, {}
        umor_tg, umor_min = {}, {}
        nagib = {"S": [0.0, 0.0], "B": [0.0, 0.0]}
        for pid, nm in self.norm.items():
            poz = self.pozicija(pid)
            uloga = "S" if nm["start"] >= 0.5 else "B"
            for r in logovi[pid]:
                t = tg.get((r["game"], r["team"]))
                if r["min"] < mm or not t or not t["o"]:
                    continue
                f = r["min"] * t["gp"] / self.lg_poss
                kat = self.kategorija_umora(r["team"], r["utc"])
                ga = self.opp_game.setdefault((r["opp"], r["game"]), {})
                for s in KOMP:
                    e, a = nm["rate"][s] * f, r[s]
                    for d, k in ((self.opp_s, (r["opp"], s)), (self.opp_poz, (r["opp"], poz, s)), (ga, s),
                                 (self.umor, (kat, s)), (self.umor, ("sve", s))):
                        x = d.get(k)
                        if x is None:
                            d[k] = [a, e]
                        else:
                            x[0] += a
                            x[1] += e
                umor_tg.setdefault(kat, set()).add((r["game"], r["team"]))
                dev = r["min"] - nm["min"]
                for kk in ((kat, uloga), ("sve", uloga)):
                    x = umor_min.setdefault(kk, [0.0, 0])
                    x[0] += dev
                    x[1] += 1
                x = abs(t["margin"]) - self.prosek_aps_razlike
                nagib[uloga][0] += x * dev
                nagib[uloga][1] += x * x
        self.nagib_razlike = {u: (v[0] / v[1] if v[1] else 0.0) for u, v in nagib.items()}
        self.umor_n = {k: len(v) for k, v in umor_tg.items()}
        self.umor_min = {}
        for (kat, uloga), (sd, cnt) in umor_min.items():
            if kat == "sve" or not cnt:
                continue
            sve = umor_min.get(("sve", uloga), [0, 1])
            n_tg = self.umor_n.get(kat, 0)
            self.umor_min[(kat, uloga)] = (sd / cnt - sve[0] / max(sve[1], 1)) * n_tg / (n_tg + P.K_UMOR_UTAKMICA)

        # --- početne procene po poziciji (za igrače bez istorije) i procenti šuta
        self.poz_rate, self.poz_proc = {}, {}
        zb = {}
        for pid, redovi in logovi.items():
            d = zb.setdefault(self.pozicija(pid), {s: 0.0 for s in SUME + ["min"]})
            for r in redovi:
                if r["min"] >= mm:
                    d["min"] += r["min"]
                    for s in SUME:
                        d[s] += r[s]
        uk = {s: sum(d[s] for d in zb.values()) for s in SUME + ["min"]}
        for poz in ("G", "F", "C"):
            d = zb.get(poz) if zb.get(poz, {}).get("min", 0) > 200 else uk
            m = d["min"] or 1
            self.poz_rate[poz] = {s: d[s] / m for s in KOMP}
            self.poz_proc[poz] = {"2": d["FGM2"] / max(d["FGA2"], 1) or 0.53, "3": d["FGM3"] / max(d["FGA3"], 1) or 0.36,
                                  "FT": d["FTM"] / max(d["FTA"], 1) or 0.77}

        # --- tipično rasipanje pri datim minutima (po statistici) i rasipanje minuta
        self.rasipanje, var_min = {}, []
        for stat in list(OSNOVNE) + list(KOMBINACIJE):
            odnosi = []
            for redovi in logovi.values():
                igr = [r for r in redovi if r["min"] >= mm]
                if len(igr) < 6:
                    continue
                v = [vrednost(r, stat) for r in igr]
                m = [r["min"] for r in igr]
                rho = sum(v) / sum(m)
                ssq = sum((x - rho * mi) ** 2 for x, mi in zip(v, m))
                if stat == "PIR":
                    odnosi.append(ssq / sum(m))
                elif rho * sum(m) / len(m) > 0.5:
                    odnosi.append(ssq / (rho * sum(m)))
            self.rasipanje[stat] = _medijana(odnosi, 1.3 if stat != "PIR" else 1.5)
        for redovi in logovi.values():
            m = [r["min"] for r in redovi if r["min"] >= mm]
            if len(m) >= 6:
                a = sum(m) / len(m)
                var_min.append(sum((x - a) ** 2 for x in m) / (len(m) - 1))
        self.var_min = _medijana(var_min, 25.0)

    # ---------------- pomoćne ----------------
    def _ocekivana_razlika(self, tim, opp, kuca):
        return self.rejting.get(tim, 0.0) - self.rejting.get(opp, 0.0) + (self.hca if kuca else -self.hca)

    def pozicija(self, pid):
        if pid in self.poz_izvor:
            return self.poz_izvor[pid]
        k = ("poz", pid)
        if k not in self._kes:
            red = [r for r in self.logovi.get(pid, []) if r["min"] > 0]
            m = sum(r["min"] for r in red)
            poz = "F"
            if m > 30:
                if sum(r["AST"] for r in red) / m >= 0.13:
                    poz = "G"
                elif sum(r["REB"] for r in red) / m >= 0.25:
                    poz = "C"
            self._kes[k] = poz
        return self._kes[k]

    def odmor_i_put(self, tim, utc):
        """(dani od prethodne utakmice tima, km od prethodne dvorane) ili (None, 0)."""
        l = self.raspored_tima.get(tim)
        if not l:
            return None, 0.0
        i = bisect_left(self._utc_tima[tim], utc)
        if i == 0:
            return None, 0.0
        prev = l[i - 1]
        sad = l[i][1] if i < len(l) and l[i][0] == utc else None
        dani = (_dt(utc).date() - _dt(prev[0]).date()).days
        return dani, _km(prev[1], sad)

    def kategorija_umora(self, tim, utc):
        k = ("umor", tim, utc)
        if k not in self._kes:
            dani, km = self.odmor_i_put(tim, utc)
            dupla = dani is not None and dani <= P.DUPLA_DANA
            daleko = dani is not None and dani <= 4 and km >= P.PUT_DALEKO_KM
            self._kes[k] = ("dupla" if dupla else "odmoran") + ("+daleko" if daleko else "")
        return self._kes[k]

    def f_umor(self, kat, s):
        a, b = self.umor.get((kat, s)), self.umor.get(("sve", s))
        if not a or not b or not a[1] or not b[1] or not b[0]:
            return 1.0
        n = self.umor_n.get(kat, 0)
        return _skupi(n, (a[0] / a[1]) / (b[0] / b[1]), P.K_UMOR_UTAKMICA)

    def _tg_pre(self, tim, utc):
        l = self.po_timu.get(tim, [])
        return [t for t in l if t["utc"] < utc]

    def f_protivnika(self, opp, poz, s):
        """Koliko igrači (te pozicije) postižu protiv ovog tima u odnosu na svoj uobičajen učinak."""
        k = ("opp", opp, poz, s)
        if k in self._kes:
            return self._kes[k]
        K = P.K_PROTIVNIK_UTAKMICA
        a = self.opp_s.get((opp, s))
        l = self.po_timu.get(opp, [])
        n = len(l)
        if not a or a[1] <= 0 or not n:
            self._kes[k] = 1.0
            return 1.0
        r_sez = _skupi(n, a[0] / a[1], K)
        # poslednjih 5 utakmica protivnika
        act = exp = 0.0
        n5 = 0
        for t in l[-5:]:
            x = self.opp_game.get((opp, t["game"]), {}).get(s)
            if x:
                act, exp, n5 = act + x[0], exp + x[1], n5 + 1
        r5 = _skupi(n5, act / exp, K, r_sez) if exp > 0 else r_sez
        w = P.UDEO_SKORE_FORME_PROTIVNIKA
        tim_nivo = (1 - w) * r_sez + w * r5
        if P.SKOKOVI_STRUKTURNO and s in ("OREB", "DREB"):
            tim_nivo = (self.skok_oreb if s == "OREB" else self.skok_dreb).get(opp, 1.0)
        # DvP: dorada po poziciji
        b = self.opp_poz.get((opp, poz, s))
        dvp = 1.0
        if b and b[1] > 0 and r_sez > 0:
            dvp = _skupi(n, (b[0] / b[1]) / (a[0] / a[1]), P.K_DVP_UTAKMICA) if a[0] else 1.0
        f = tim_nivo * dvp
        f = 1 + P.UTICAJ_PROTIVNIKA * (f - 1)
        f = min(max(f, 0.7), 1.35)
        self._kes[k] = f
        return f

    def rotacija(self, tim, utc):
        """Igrači koji redovno igraju za tim: {pid: prosek minuta}."""
        k = ("rot", tim, utc)
        if k in self._kes:
            return self._kes[k]
        tgs = self._tg_pre(tim, utc)
        skoro = {t["game"] for t in tgs[-10:]}
        zb = {}
        for t in tgs:
            for pid, m in t["igraci"].items():
                z = zb.setdefault(pid, [0.0, 0, False])
                z[0] += m
                z[1] += 1
                z[2] = z[2] or t["game"] in skoro
        out = {pid: z[0] / z[1] for pid, z in zb.items()
               if z[1] >= 2 and z[2] and z[0] / z[1] >= P.ROTACIJA_MIN_MINUTA}
        self._kes[k] = out
        return out

    def udeo(self, pid, tim, grupa):
        """Udeo igrača u timskoj statistici (u utakmicama u kojima je igrao za taj tim)."""
        k = ("udeo", pid, tim, grupa)
        if k not in self._kes:
            num = den = 0.0
            for r in self.logovi.get(pid, []):
                t = self.tg.get((r["game"], tim))
                if r["team"] == tim and r["min"] > 0 and t:
                    num += _q(r, grupa)
                    den += _q(t, grupa)
            self._kes[k] = num / den if den > 0 else 0.0
        return self._kes[k]

    def izlozenost_tima(self, tim, pid, utc):
        """Deo utakmica tima (sezona / poslednjih 5) u kojima je igrač igrao."""
        tgs = self._tg_pre(tim, utc)
        if not tgs:
            return 0.0
        a = sum(pid in t["igraci"] for t in tgs) / len(tgs)
        b = sum(pid in t["igraci"] for t in tgs[-5:]) / len(tgs[-5:])
        return 0.5 * (a + b)

    def novi_saigrac(self, tim, utc, poz, pid):
        """utc dolaska najskorijeg novog saigrača iste pozicije (u poslednjih N utakmica tima), ili None."""
        tgs = self._tg_pre(tim, utc)
        if len(tgs) < 6:
            return None
        od = tgs[-P.NOVI_IGRAC_UTAKMICA]["utc"]
        najnoviji = None
        for t in tgs[-P.NOVI_IGRAC_UTAKMICA:]:
            for x, m in t["igraci"].items():
                if x == pid or self.prvi.get((tim, x), "") < od or self.pozicija(x) != poz:
                    continue
                mins = [tt["igraci"][x] for tt in tgs if x in tt["igraci"]]
                if sum(mins) / len(mins) >= 10:
                    dol = self.prvi[(tim, x)]
                    najnoviji = max(najnoviji or dol, dol)
        return najnoviji

    def prosla_sume(self, pid):
        kes = _PROSLA_KES.setdefault((id(self.prosla), P.MIN_MINUTA_ZA_UTAKMICU), {})
        if pid not in kes:
            red = [r for r in self.prosla.get(pid, []) if r["min"] >= P.MIN_MINUTA_ZA_UTAKMICU]
            kes[pid] = {s: sum(r.get(s, 0) for r in red) for s in SUME} if red else None
            if red:
                kes[pid]["min"] = sum(r["min"] for r in red)
        return kes[pid]


# ------------------------------------------------------------------
# Profil igrača (ne zavisi od protivnika)
# ------------------------------------------------------------------
def _profil(liga, pid, redovi):
    k = ("prof", pid, len(redovi), redovi[-1]["game"] if redovi else None)
    if k in liga._kes:
        return liga._kes[k]
    mm = P.MIN_MINUTA_ZA_UTAKMICU
    igrao = [r for r in redovi if r["min"] >= mm]
    if not igrao:
        liga._kes[k] = None
        return None
    n = len(igrao)
    poz = liga.pozicija(pid)

    # --- minuti
    w = [P.FAUL_TEZINA if r["PF"] >= 5 else 1.0 for r in igrao]

    def wavg(kk):
        sub, ws = igrao[-kk:], w[-kk:]
        return sum(wi * r["min"] for wi, r in zip(ws, sub)) / sum(ws)

    mt = P.MINUTI_TEZINE
    min_base = sum(v * wavg(n if kk == "sezona" else int(kk)) for kk, v in mt.items()) / sum(mt.values())
    tez = (0.6, 0.25, 0.15)
    posl = igrao[::-1][:3]
    p_start = sum(t * r["starter"] for t, r in zip(tez, posl)) / sum(tez[:len(posl)])

    def uloga_min(start):
        ws = [(wi, r["min"]) for wi, r in zip(w, igrao) if r["starter"] == start]
        return (sum(a * b for a, b in ws) + 3 * min_base) / (sum(a for a, _ in ws) + 3)

    min_uloga = p_start * uloga_min(True) + (1 - p_start) * uloga_min(False)
    minuti = (1 - P.UDEO_ULOGE) * min_base + P.UDEO_ULOGE * min_uloga
    m_avg = sum(r["min"] for r in igrao) / n
    v_igr = sum((r["min"] - m_avg) ** 2 for r in igrao) / (n - 1) if n > 1 else liga.var_min
    var_min = _skupi(n, v_igr, 5, liga.var_min)

    tot_min = sum(r["min"] for r in igrao)
    gp_avg = sum(r["min"] * liga.tg.get((r["game"], r["team"]), {}).get("gp", liga.lg_poss) for r in igrao) / tot_min

    # --- učinak po minutu
    prev = liga.prosla_sume(pid) if P.PROSLA_SEZONA else None
    imamo_proslu = prev is not None and prev["min"] >= 50
    pr = liga.poz_rate[poz]
    ut = P.UCINAK_TEZINE
    rate = {}
    for s in KOMP:
        q = sum(r[s] for r in igrao)
        if imamo_proslu:
            prior, K = prev[s] / prev["min"], min(prev["min"] * 0.5, P.PRIOR_PROSLA_MINUTA)
        else:
            prior, K = pr[s], P.PRIOR_LIGA_MINUTA
        base = (q + K * prior) / (tot_min + K)

        def prozor(kk):
            sub = igrao[-kk:]
            return (sum(r[s] for r in sub) + P.K_FORMA_MINUTA * base) / (sum(r["min"] for r in sub) + P.K_FORMA_MINUTA)

        rate[s] = (ut["5"] * prozor(5) + ut["10"] * prozor(10) + ut["sezona"] * base) / sum(ut.values())

    # procenti šuta: sezona + pola prošle, skupljeno ka proseku pozicije
    pp = liga.poz_proc[poz]
    proc = {}
    for kljuc, made, att in (("2", "FGM2", "FGA2"), ("3", "FGM3", "FGA3"), ("FT", "FTM", "FTA")):
        mde = sum(r[made] for r in igrao) + (0.5 * prev[made] if prev else 0)
        atp = sum(r[att] for r in igrao) + (0.5 * prev[att] if prev else 0)
        proc[kljuc] = (mde + P.K_PROCENAT[kljuc] * pp[kljuc]) / (atp + P.K_PROCENAT[kljuc])
    a = P.UDEO_SUTA
    pts_sut = 2 * rate["FGA2"] * proc["2"] + 3 * rate["FGA3"] * proc["3"] + rate["FTA"] * proc["FT"]
    rate["PTS"] = a * pts_sut + (1 - a) * rate["PTS"]
    rate["3PM"] = a * rate["FGA3"] * proc["3"] + (1 - a) * rate["3PM"]

    out = {"igrao": igrao, "n": n, "poz": poz, "minuti": minuti, "min_base": min_base, "p_start": p_start,
           "var_min": var_min, "gp_avg": gp_avg, "rate": rate, "proc": proc, "phi": {}, "key": k}
    liga._kes[k] = out
    return out


def _rasipanje(liga, pr, stat):
    """Rasipanje igrača pri datim minutima, skupljeno ka ligi."""
    if stat in pr["phi"]:
        return pr["phi"][stat]
    igr = pr["igrao"]
    v = [vrednost(r, stat) for r in igr]
    m = [r["min"] for r in igr]
    rho = sum(v) / sum(m)
    ssq = sum((x - rho * mi) ** 2 for x, mi in zip(v, m))
    lg = liga.rasipanje.get(stat, 1.3)
    if stat == "PIR":
        odnos = ssq / sum(m)
    else:
        odnos = ssq / (rho * sum(m)) if rho > 0 else lg
    n = len(igr)
    phi = _skupi(n - 1 if n > 1 else 0, odnos, P.SKUPLJANJE_DISPERZIJE, lg)
    pr["phi"][stat] = phi
    return phi


def _izlozenost(prisutan):
    """Deo utakmica (lista True/False, hronološki) sa istim težinama prozora kao minuti."""
    n = len(prisutan)
    mt = P.MINUTI_TEZINE
    uk = 0.0
    for kk, v in mt.items():
        sub = prisutan if kk == "sezona" else prisutan[-int(kk):]
        uk += v * sum(sub) / len(sub)
    return uk / sum(mt.values()) if n else 0.0


def _rez_protivnika(liga, opp, tgs, s):
    a = e = 0.0
    for t in tgs:
        x = liga.opp_game.get((opp, t["game"]), {}).get(s)
        if x:
            a, e = a + x[0], e + x[1]
    return a / e if e > 0 else None


# ------------------------------------------------------------------
# Kontekst utakmice (zajednički za sve statistike igrača)
# ------------------------------------------------------------------
def _kontekst(liga, pid, pr, ktx):
    k = ("ktx", pr["key"], ktx.get("game"), ktx["opp"], tuple(sorted(ktx.get("odsutni", ()))),
         tuple(sorted(ktx.get("odsutni_opp", ()))))
    if k in liga._kes:
        return liga._kes[k]
    tim, opp, kuca, utc = ktx["tim"], ktx["opp"], bool(ktx["kuca"]), ktx["utc"]
    poz, igrao = pr["poz"], pr["igrao"]
    p_start = pr["p_start"]
    minuti = pr["minuti"]
    info = {"poz": poz, "uloga": round(p_start, 2)}

    # novi saigrač na istoj poziciji: veća težina utakmica od njegovog dolaska
    dol = liga.novi_saigrac(tim, utc, poz, pid) if P.UTICAJ_NOVOG_IGRACA else None
    if dol:
        od = [r["min"] for r in igrao if r["utc"] >= dol and r["team"] == tim]
        if od:
            a = P.UTICAJ_NOVOG_IGRACA * len(od) / (len(od) + P.NOVI_IGRAC_K)
            novo = (1 - a) * minuti + a * sum(od) / len(od)
            info["novi_saigrac_min"] = round(novo - minuti, 2)
            minuti = novo

    # očekivana razlika: u ubedljivim mečevima starteri igraju manje
    m = liga._ocekivana_razlika(tim, opp, kuca)
    ea = _ocekivana_aps_razlika(m, liga.sigma_razlike)
    nag = p_start * liga.nagib_razlike["S"] + (1 - p_start) * liga.nagib_razlike["B"]
    d_raz = P.UTICAJ_RAZLIKE * nag * (ea - liga.ref_aps_razlika)
    minuti += d_raz
    info["ocekivana_razlika"] = round(m, 1)
    info["razlika_min"] = round(d_raz, 2)

    # odmor i putovanje
    kat = liga.kategorija_umora(tim, utc)
    d_um = P.UTICAJ_ODMORA * (p_start * liga.umor_min.get((kat, "S"), 0.0)
                              + (1 - p_start) * liga.umor_min.get((kat, "B"), 0.0))
    minuti += d_um
    dani, km = liga.odmor_i_put(tim, utc)
    info.update({"odmor_dana": dani, "put_km": round(km), "umor": kat, "umor_min": round(d_um, 2)})

    # saigrači: korekcija u oba smera. Osnovni učinak je mešavina utakmica sa i bez saigrača T
    # (izloženost e = deo tih utakmica u kojima je T igrao). Ako T sada fali: + e·efekat,
    # ako T igra: - (1-e)·efekat. Efekat = procena iz udela T u timu, dorađena stvarnim "sa/bez".
    rot = liga.rotacija(tim, utc)
    ods_set = {x for x in ktx.get("odsutni", ()) if x in rot and x != pid}
    mult = {s: 1.0 for s in KOMP}
    d_ods = 0.0
    moji = [r for r in igrao if r["team"] == tim and (r["game"], tim) in liga.tg]
    prisutni = [x for x in rot if x not in ods_set]
    K = P.K_SA_BEZ
    for T in rot:
        if T == pid:
            continue
        if moji:
            prisut = [T in liga.tg[(r["game"], tim)]["igraci"] for r in moji]
            e = _izlozenost(prisut)
            sa = [r for r, p in zip(moji, prisut) if p]
            bez = [r for r, p in zip(moji, prisut) if not p]
        else:
            sa, bez = [], []
            e = liga.izlozenost_tima(tim, T, utc)
        fali = T in ods_set
        tez = e if fali else -(1 - e)
        if abs(tez) < 0.02:
            continue
        # minuti
        if liga.pozicija(T) == poz:
            ista = [x for x in prisutni if x != pid and x != T and liga.pozicija(x) == poz]
            udeo_min = pr["min_base"] / (sum(rot[x] for x in ista) + pr["min_base"])
        else:
            ost = [x for x in prisutni if x != pid and x != T]
            udeo_min = 0.15 * pr["min_base"] / (sum(rot[x] for x in ost) + pr["min_base"])
        prior_dm = P.UTICAJ_ODSUTNIH_MIN * rot[T] * udeo_min
        nb = len(bez)
        if nb and len(sa) >= 2:
            emp = sum(r["min"] for r in bez) / nb - sum(r["min"] for r in sa) / len(sa)
            dm = _skupi(nb, emp, K, prior_dm)
        else:
            dm = prior_dm
        d_ods += tez * dm
        # učinak po minutu
        msa, mbez = sum(r["min"] for r in sa), sum(r["min"] for r in bez)
        for s in KOMP:
            sh = min(liga.udeo(T, tim, GRUPA[s]), 0.45)
            prior = 1 + P.UTICAJ_ODSUTNIH * sh / (1 - sh)
            emp = None
            if mbez >= 30 and msa >= 60:
                rs = sum(r[s] for r in sa) / msa
                if rs > 0:
                    emp = min(max((sum(r[s] for r in bez) / mbez) / rs, 0.5), 2.0)
            m_ = _skupi(nb, emp, K, prior) if emp is not None else prior
            mult[s] *= 1 + tez * (m_ - 1)
    for s in mult:
        mult[s] = min(max(mult[s], 0.7), 1.6)
    minuti += d_ods
    if ods_set:
        info["odsutni_saigraci"] = sorted(ods_set)
    info["saigraci_min"] = round(d_ods, 2)

    # protivnik: isto, za igrače protivnika (npr. fali im centar -> više skokova)
    rot_o = liga.rotacija(opp, utc)
    ods_o = {x for x in ktx.get("odsutni_opp", ()) if x in rot_o}
    mult_o = {s: 1.0 for s in KOMP}
    tgs_o = liga._tg_pre(opp, utc)
    for T in rot_o:
        prisut = [T in t["igraci"] for t in tgs_o]
        if not prisut:
            continue
        e = _izlozenost(prisut)
        tez = e if T in ods_o else -(1 - e)
        if abs(tez) < 0.02:
            continue
        sa = [t for t, p in zip(tgs_o, prisut) if p]
        bez = [t for t, p in zip(tgs_o, prisut) if not p]
        for s in KOMP:
            prior = 1.0
            if s == "OREB":
                prior = 1 + P.UTICAJ_ODSUTNIH_PROTIVNIKA * liga.udeo(T, opp, "DREB")
            elif s == "DREB":
                prior = 1 + P.UTICAJ_ODSUTNIH_PROTIVNIKA * liga.udeo(T, opp, "OREB")
            emp = None
            if bez and len(sa) >= 2:
                rb, rs = _rez_protivnika(liga, opp, bez, s), _rez_protivnika(liga, opp, sa, s)
                if rb and rs:
                    emp = min(max(rb / rs, 0.6), 1.6)
            m_ = _skupi(len(bez), emp, P.K_SA_BEZ_PROTIVNIK, prior) if emp is not None else prior
            mult_o[s] *= 1 + tez * (m_ - 1)
    for s in mult_o:
        mult_o[s] = min(max(mult_o[s], 0.75), 1.4)
    if ods_o:
        info["odsutni_protivnici"] = sorted(ods_o)

    # tempo
    exp_gp = liga.lg_poss * (liga.tempo.get(tim, liga.lg_poss) / liga.lg_poss) * (liga.tempo.get(opp, liga.lg_poss) / liga.lg_poss)
    f_tempo = 1 + P.UTICAJ_TEMPA * (exp_gp / pr["gp_avg"] - 1)
    info["poseda"] = round(exp_gp, 1)

    f = {}
    for s in KOMP:
        f[s] = {
            "tempo": f_tempo,
            "protivnik": liga.f_protivnika(opp, poz, s),
            "dom": liga.faktor_doma[kuca].get(DOM_KLJUC.get(s, s), 1.0),
            "umor": 1 + P.UTICAJ_ODMORA * (liga.f_umor(kat, s) - 1),
            "saigraci": mult[s],
            "protivnik_bez": mult_o[s],
        }
    minuti = min(max(minuti, 0.5 * pr["minuti"], 1.0), P.MAX_MINUTA)
    out = {"minuti": minuti, "f": f, "info": info}
    liga._kes[k] = out
    return out


# ------------------------------------------------------------------
# Projekcija za jednog igrača
# ------------------------------------------------------------------
def projekcija(liga, pid, redovi, stat, ktx):
    """
    ktx: {"tim", "opp", "kuca", "utc", "game", "odsutni": [pid saigrača], "odsutni_opp": [pid protivnika]}
    Vraća dict sa očekivanjem, parametrima raspodele i razlaganjem faktora, ili None ako nema podataka.
    """
    pr = _profil(liga, pid, redovi)
    if pr is None:
        return None
    kt = _kontekst(liga, pid, pr, ktx)
    minuti = kt["minuti"]
    mu = 0.0
    baza = 0.0
    faktori = {}
    for a in atomi(stat):
        osn = minuti * pr["rate"][a]
        fa = kt["f"][a]
        uk = 1.0
        for ime, v in fa.items():
            uk *= v
            faktori[ime] = faktori.get(ime, 0.0) + osn * v
        mu += osn * uk
        baza += osn
    faktori = {ime: round(v / baza, 3) if baza else 1.0 for ime, v in faktori.items()}

    rho = mu / minuti if minuti else 0.0
    phi = _rasipanje(liga, pr, stat)
    var_min = pr["var_min"] * P.UTICAJ_RASIPANJA_MINUTA
    if stat == "PIR":
        var = (phi * minuti + rho * rho * var_min) * P.SIRINA_RASPODELE
        return {"mu": mu, "var": max(var, 4.0), "raspodela": "normalna", "minuti": minuti, "n": pr["n"],
                "faktori": faktori, "info": kt["info"]}
    mu = max(mu, 0.05)
    var = (phi * mu + rho * rho * var_min) * P.SIRINA_RASPODELE
    out = {"mu": mu, "var": max(var, mu * 1.0), "raspodela": "nb", "minuti": minuti, "n": pr["n"],
           "faktori": faktori, "info": kt["info"]}
    if P.MESAVINA_MINUTA and minuti > 0:
        out["komp"] = _komponente(minuti, math.sqrt(var_min), phi * P.SIRINA_RASPODELE)
        # ukupna varijansa mešavine (za prikaz i za tržišno očekivanje)
        odnos = out["komp"][2]
        out["var"] = max(sum(w * (mu * r * odnos + (mu * r) ** 2) for w, r in zip(*out["komp"][:2])) - mu * mu,
                         mu * 1.0)
    return out


# Gauss-Hermite čvorovi (za N(0,1)): minuti = očekivani + sd × z
_GH = [(-3.750439717725742, 0.000548268855972), (-2.366759410734541, 0.030757123967586),
       (-1.154405394739968, 0.240123178605013), (0.0, 0.457142857142857),
       (1.154405394739968, 0.240123178605013), (2.366759410734541, 0.030757123967586),
       (3.750439717725742, 0.000548268855972)]


def _komponente(minuti, sd_min, odnos):
    """
    Mešavina po minutima: (težine, relativna očekivanja, odnos varijansa/očekivanje).
    Relativna očekivanja su normalizovana (prosek 1), pa se mešavina skalira samo preko proj["mu"]
    (i tržišna projekcija dict(proj, mu=...) dobija isti oblik).
    """
    tez, rel = [], []
    for z, w in _GH:
        m = min(max(minuti + sd_min * z, 0.5), P.MAX_MINUTA + 2)
        tez.append(w)
        rel.append(m)
    uk = sum(tez)
    tez = [w / uk for w in tez]
    sr = sum(w * m for w, m in zip(tez, rel))
    rel = [m / sr for m in rel]
    return tez, rel, max(odnos, 1.0)


# ------------------------------------------------------------------
# Verovatnoće
# ------------------------------------------------------------------
def _nb_pmf_lista(mu, var, do):
    """P(X=0..do) za negativnu binomnu (ili Poasonovu ako var≈mu)."""
    out = []
    if var <= mu * 1.0001:
        lp = -mu
        for x in range(do + 1):
            out.append(math.exp(lp))
            lp += math.log(mu) - math.log(x + 1)
        return out
    r = mu * mu / (var - mu)
    p = r / (r + mu)
    # P(0) = p^r, P(x+1) = P(x) * (x + r) / (x + 1) * (1 - p)
    v = math.exp(r * math.log(p))
    q = 1 - p
    for x in range(do + 1):
        out.append(v)
        v *= (x + r) / (x + 1) * q
    return out


def _delovi_raspodele(proj):
    """Komponente kao lista (težina, mu, var): jedna za običnu NB, više za mešavinu po minutima."""
    k = proj.get("komp")
    if not k:
        return [(1.0, proj["mu"], proj["var"])]
    tez, rel, odnos = k
    return [(w, proj["mu"] * r, proj["mu"] * r * odnos) for w, r in zip(tez, rel)]


def verovatnoce(proj, linija):
    """
    Vraća (P(više), P(manje), P(tačno na liniji)) za liniju (npr. 14.5 ili 15).
    Za celobrojnu liniju "tačno" = povraćaj uloga.
    """
    ceo = abs(linija - round(linija)) < 1e-9
    if proj["raspodela"] == "normalna":
        sd = math.sqrt(proj["var"])
        if ceo:
            p_manje = _norm_cdf((linija - 0.5 - proj["mu"]) / sd)
            p_vise = 1 - _norm_cdf((linija + 0.5 - proj["mu"]) / sd)
            return p_vise, p_manje, 1 - p_vise - p_manje
        p_manje = _norm_cdf((linija - proj["mu"]) / sd)
        return 1 - p_manje, p_manje, 0.0
    do = int(math.floor(linija))
    if do < 0:
        return 1.0, 0.0, 0.0
    pmf = [0.0] * (do + 1)
    for w, mu, var in _delovi_raspodele(proj):
        for i, x in enumerate(_nb_pmf_lista(mu, var, do)):
            pmf[i] += w * x
    if ceo:
        p_manje = sum(pmf[:do])
        p_tacno = pmf[do]
        return max(0.0, 1 - p_manje - p_tacno), p_manje, p_tacno
    p_manje = sum(pmf)
    return max(0.0, 1 - p_manje), p_manje, 0.0


def log_verovatnoca(proj, x):
    """log P(X = x) - za ocenu modela."""
    if proj["raspodela"] == "normalna":
        sd = math.sqrt(proj["var"])
        p = _norm_cdf((x + 0.5 - proj["mu"]) / sd) - _norm_cdf((x - 0.5 - proj["mu"]) / sd)
    else:
        p = sum(w * _nb_pmf_lista(mu, var, int(x))[int(x)] for w, mu, var in _delovi_raspodele(proj)) \
            if x >= 0 else 0.0
    return math.log(max(p, 1e-12))


def fer_linija(proj):
    """Linija (x.5) najbliža 50/50 po modelu."""
    if proj["raspodela"] == "normalna":
        return round(proj["mu"] - 0.5) + 0.5
    najbolja, razlika = 0.5, 2.0
    for k in range(0, int(proj["mu"] * 3 + 10)):
        pv, _, _ = verovatnoce(proj, k + 0.5)
        if abs(pv - 0.5) < razlika:
            najbolja, razlika = k + 0.5, abs(pv - 0.5)
    return najbolja
