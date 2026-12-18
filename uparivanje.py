"""
Uparivanje: ime igrača/tima kod kladionice -> EuroLeague šifra igrača i utakmica.

Kladionice pišu imena različito:
  Merkur:    "Aaron Nesmith" (tim posebno)       Balkan Bet: "T.Maxey (Philadelphia)"
  Mozzart:   "A.Simons", "Aar.Wiggins"           Meridian:   "Tanaskovic, Nikola" / "Kevarrius Hayes"
EuroLeague:  "TANASKOVIC, NIKOLA"

Prvo se nađe utakmica (po timovima i vremenu), pa se igrač traži SAMO među igračima ta dva tima,
čime se izbegava mešanje igrača istog prezimena.
Ručne ispravke: podaci/rucna_imena.json  {"normalizovano ime kod kladionice": "EL šifra igrača"}
"""
import difflib
import json
import os
import re
from datetime import datetime, timezone

from kladionice.zajednicko import bez_kvacica

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RUCNA = os.path.join(BASE_DIR, "podaci", "rucna_imena.json")

# reči u imenima klubova koje ne pomažu razlikovanju
STOP = {"bc", "kk", "fc", "sk", "jk", "bk", "pbc", "club", "basket", "basketball", "the", "de", "of",
        "tel", "aviv", "istanbul", "belgrade", "beograd", "athens", "bk", "cf", "ldlc", "s", "a"}

# ključne reči -> EL šifra kluba (dopuni ako se pojavi novi naziv)
ALIASI = {
    "olympiakos": "OLY", "olympiacos": "OLY", "olimpijakos": "OLY",
    "zvezda": "RED", "crvena": "RED", "partizan": "PAR",
    "efes": "IST", "anadolu": "IST", "fenerbahce": "ULK", "fener": "ULK", "besiktas": "BES",
    "milano": "MIL", "milan": "MIL", "olimpia": "MIL", "armani": "MIL",
    "bayern": "MUN", "munich": "MUN", "minhen": "MUN", "panathinaikos": "PAN", "panatinaikos": "PAN",
    "baskonia": "BAS", "vitoria": "BAS", "paris": "PRS", "pariz": "PRS",
    "virtus": "VIR", "bologna": "VIR", "bolonja": "VIR",
    "barcelona": "BAR", "barca": "BAR", "barselona": "BAR", "real": "MAD", "madrid": "MAD",
    "maccabi": "TEL", "makabi": "TEL", "hapoel": "HTA", "zalgiris": "ZAL", "monaco": "MCO",
    "valencia": "PAM", "dubai": "DUB", "asvel": "ASV", "villeurbanne": "ASV",
}

SUFIKSI = {"jr", "sr", "ii", "iii", "iv"}


def tokeni(s):
    s = bez_kvacica(s).lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return [t for t in s.split() if t and t not in SUFIKSI]


def _ms(vreme):
    """Vreme kladionice (ms ili ISO string) -> ms."""
    if vreme is None:
        return None
    if isinstance(vreme, (int, float)):
        return int(vreme)
    try:
        return int(datetime.fromisoformat(str(vreme).replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None


def _utc_ms(iso):
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).replace(tzinfo=timezone.utc).timestamp() * 1000)


class Uparivac:
    def __init__(self, utakmice, klubovi, igraci, logovi):
        self.buduce = [g for g in utakmice if not g["played"]]
        for g in self.buduce:
            g["_ms"] = _utc_ms(g["utc"])
        self.klubovi = klubovi
        self.igraci = igraci
        # igrači po timu (tim iz poslednje odigrane utakmice)
        self.po_timu = {}
        for pid, info in igraci.items():
            self.po_timu.setdefault(info["tim"], []).append(pid)
        self.rucna = {}
        if os.path.exists(RUCNA):
            with open(RUCNA, encoding="utf-8") as f:
                self.rucna = json.load(f)
        self._kes_tim = {}
        self.neupareni = {}

    # ---------------- timovi ----------------
    def klub(self, naziv):
        """Naziv tima kod kladionice -> EL šifra kluba (ili None)."""
        if not naziv:
            return None
        if naziv in self._kes_tim:
            return self._kes_tim[naziv]
        tk = tokeni(naziv)
        kod = None
        for t in tk:
            if t in ALIASI:
                kod = ALIASI[t]
                break
        if kod is None:
            najbolji, skor = None, 0.0
            znacajni = [t for t in tk if t not in STOP and len(t) > 2]
            for c, imena in self.klubovi.items():
                for ime in imena:
                    ti = [t for t in tokeni(ime) if t not in STOP and len(t) > 2]
                    for a in znacajni:
                        for b in ti:
                            r = difflib.SequenceMatcher(None, a, b).ratio()
                            if r > skor:
                                najbolji, skor = c, r
            kod = najbolji if skor >= 0.8 else None
        self._kes_tim[naziv] = kod
        return kod

    def utakmica(self, p):
        """Nađe buduću EL utakmicu za ponudu (po timovima i vremenu)."""
        t = _ms(p.get("vreme"))
        kandidati = self.buduce
        if t is not None:
            kandidati = [g for g in kandidati if abs(g["_ms"] - t) <= 6 * 3600 * 1000]
        timovi = {self.klub(p.get("domacin")), self.klub(p.get("gost")), self.klub(p.get("tim"))} - {None}
        if not timovi:
            return None
        nadjene = [g for g in kandidati if timovi & {g["home"], g["away"]}]
        if not nadjene:
            return None
        nadjene.sort(key=lambda g: (-len(timovi & {g["home"], g["away"]}), abs(g["_ms"] - (t or g["_ms"]))))
        return nadjene[0]

    # ---------------- igrači ----------------
    @staticmethod
    def _skor(knjiga, el_ime):
        """Koliko ime kod kladionice liči na EL ime 'PREZIME, IME'."""
        if "," in el_ime:
            prez, ime = el_ime.split(",", 1)
        else:
            prez, ime = el_ime, ""
        L, F = tokeni(prez), tokeni(ime)
        if not L:
            return 0.0
        # razbij ime kod kladionice: "A.Simons" -> inicijal "a" + "simons"; "Tanaskovic, Nikola"
        raw = bez_kvacica(knjiga)
        if "," in raw:
            b_prez, b_ime = raw.split(",", 1)
            B_L, B_F = tokeni(b_prez), tokeni(b_ime)
            B = B_L + B_F
        else:
            m = re.match(r"^\s*([A-Za-z]{1,4})\.\s*(.+)$", raw)
            if m:
                B_F, B_L = [m.group(1).lower()], tokeni(m.group(2))
            else:
                B = tokeni(raw)
                B_F, B_L = B[:1], B[1:] if len(B) > 1 else B
            B = B_F + B_L
        Bset = set(B)
        # prezime
        if all(t in Bset for t in L):
            s_prez = 2.0
        else:
            spoj_L, spoj_B = "".join(L), "".join(B_L)
            r = max(difflib.SequenceMatcher(None, spoj_L, spoj_B).ratio(),
                    max((difflib.SequenceMatcher(None, " ".join(L), t).ratio() for t in B_L), default=0))
            s_prez = 2.0 * r if r >= 0.8 else (1.0 if any(t in Bset for t in L if len(t) > 3) else 0.0)
        if s_prez == 0:
            return 0.0
        # ime
        if not F or not B_F:
            s_ime = 0.3
        elif any(t in Bset for t in F):
            s_ime = 1.0
        elif len(B_F[0]) <= 4 and F[0].startswith(B_F[0]):     # inicijal / skraćenica ("Aar.")
            s_ime = 0.8
        elif difflib.SequenceMatcher(None, F[0], B_F[0]).ratio() >= 0.75:
            s_ime = 0.7
        else:
            s_ime = -1.0
        return s_prez + s_ime

    def igrac(self, p, g):
        """Ponuda + utakmica -> EL šifra igrača ili None."""
        kljuc_r = " ".join(tokeni(p["igrac"]))
        if kljuc_r in self.rucna:
            return self.rucna[kljuc_r]
        tim = self.klub(p.get("tim"))
        timovi = [tim] if tim in (g["home"], g["away"]) else [g["home"], g["away"]]
        kandidati = [pid for t in timovi for pid in self.po_timu.get(t, [])]
        ocene = sorted(((self._skor(p["igrac"], self.igraci[pid]["ime"]), pid) for pid in kandidati), reverse=True)
        if not ocene:
            return None
        if ocene[0][0] < 2.3:
            # nadimci (PJ/Perry, Olek/Aleksander): prihvati ako je prezime jedinstveno u ove dve ekipe
            knj = set(tokeni(p["igrac"]))
            isto_prez = [pid for pid in kandidati
                         if tokeni(self.igraci[pid]["ime"].split(",")[0])
                         and all(t in knj for t in tokeni(self.igraci[pid]["ime"].split(",")[0]))]
            return isto_prez[0] if len(isto_prez) == 1 else None
        if len(ocene) > 1 and ocene[1][0] >= ocene[0][0] - 0.15:   # dvosmisleno
            return None
        return ocene[0][1]

    def upari(self, ponude):
        """Vraća listu ponuda sa dodatim 'pid' i 'game' (samo uparene)."""
        out = []
        for p in ponude:
            g = self.utakmica(p)
            if not g:
                kl = f"{p['kladionica']}: {p.get('domacin') or ''} {p.get('gost') or ''} {p.get('tim') or ''}".strip()
                self.neupareni.setdefault("utakmice", {}).setdefault(kl, 0)
                self.neupareni["utakmice"][kl] += 1
                continue
            pid = self.igrac(p, g)
            if not pid:
                kl = f"{p['kladionica']}: {p['igrac']} ({g['home']}-{g['away']})"
                self.neupareni.setdefault("igraci", {}).setdefault(kl, 0)
                self.neupareni["igraci"][kl] += 1
                continue
            q = dict(p)
            q["pid"] = pid
            q["game"] = g["code"]
            out.append(q)
        return out
