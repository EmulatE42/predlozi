"""
Merkur (merkurxtip.rs) i Soccer (soccerbet.rs) koriste istu platformu ("restapi/offer").

Specijali za igrače su u sportu "SK" (Specijal košarka): svaki igrač je jedan "meč" gde je
home = ime igrača, away = tim. Kvote su u odds/betMap, a linije u params.
Šifre kvota (npr. 51679) se prevode preko rečnika ttg_lang -> tipTypeName (npr. PL_POINTS_OVER).
"""
import re

from . import zajednicko as Z

PARAMS = "annex=0&desktopVersion=2.36.3.6&locale=sr"

# PL_<STAT>_<OVER|UNDER>[_n] -> naš ključ statistike
TIP_STAT = {
    "POINTS": "PTS", "REBOUNDS": "REB", "ASSISTS": "AST", "3PTS": "3PM",
    "PRA": "PRA", "PR": "PR", "PA": "PA", "RA": "RA",
    "STEALS": "STL", "BLOCKS": "BLK", "TO": "TO", "INDPTS": "PIR",
}

SPORTOVI_IGRACI = ("SK",)


def _je_evroliga(naziv):
    n = Z.bez_kvacica(naziv or "").lower()
    return "evrolig" in n or "eurolig" in n or "euroleague" in n


def _recnik(s, base):
    """tip kod -> (stat, strana, ključ parametra linije) za sportove sa igračima."""
    d = s.get(f"{base}/restapi/offer/sr/ttg_lang", timeout=30).json()
    param_za_tip = {}
    for g in (d.get("betPickGroupMap") or {}).values():
        hp = g.get("handicapParam")
        if hp:
            for t in g.get("tipTypes") or []:
                param_za_tip[(g.get("sport"), t)] = hp
    tipovi = {}
    for kljuc, v in (d.get("betPickMap") or {}).items():
        if "_" not in kljuc:
            continue
        kod, sport = kljuc.split("_", 1)
        m = re.match(r"^PL_([A-Z0-9]+)_(OVER|UNDER)(?:_(\d+))?$", v.get("tipTypeName") or "")
        if not m or m.group(1) not in TIP_STAT:
            continue
        tipovi[(sport, int(kod))] = (TIP_STAT[m.group(1)], "vise" if m.group(2) == "OVER" else "manje",
                                     param_za_tip.get((sport, int(kod))))
    return tipovi


def _parsiraj_mec(ime, m, tipovi, sport):
    """Vraća listu ponuda iz jednog 'meča' (jedan igrač)."""
    linije = {}   # (stat, linija) -> {"vise": .., "manje": ..}
    params = m.get("params") or {}
    # Merkur format: odds = {kod: kvota}, params = {kljuc: "13.5"}
    for kod, k in (m.get("odds") or {}).items():
        info = tipovi.get((sport, int(kod)))
        if not info:
            continue
        stat, strana, pkey = info
        lin = Z.broj(params.get(pkey)) if pkey else None
        if lin is None:
            continue
        linije.setdefault((stat, lin), {})[strana] = Z.kvota(k)
    # Soccer format: betMap = {kod: {"total=13.5": {"ov": kvota, "sv": "total=13.5"}}}
    for kod, vrednosti in (m.get("betMap") or {}).items():
        info = tipovi.get((sport, int(kod)))
        if not info:
            continue
        stat, strana, _ = info
        for sv, o in (vrednosti or {}).items():
            mm = re.search(r"(-?\d+(?:\.\d+)?)", o.get("sv") or sv or "")
            if not mm:
                continue
            linije.setdefault((stat, float(mm.group(1))), {})[strana] = Z.kvota(o.get("ov"))
    out = []
    for (stat, lin), k in linije.items():
        p = Z.ponuda(ime, m.get("home"), stat, lin, vise=k.get("vise"), manje=k.get("manje"),
                     tim=m.get("away"), vreme=m.get("kickOffTime"))
        if p:
            out.append(p)
    return out


def prikupi(ime, base, log=print):
    s = Z.sesija()
    tipovi = _recnik(s, base)
    out = []
    for sport in SPORTOVI_IGRACI:
        Z.pauza()
        lista = s.get(f"{base}/restapi/offer/sr/sport/{sport}/mob?{PARAMS}", timeout=30).json()
        mecevi = [m for m in lista.get("esMatches") or [] if _je_evroliga(m.get("leagueName"))]

        def detalj(m):
            Z.pauza()
            try:
                return s.get(f"{base}/restapi/offer/sr/match/{m['id']}?{PARAMS}", timeout=30).json()
            except Exception:  # noqa
                return m       # lista ima deo kvota, bolje išta nego ništa

        for d in Z.paralelno(detalj, mecevi):
            out.extend(_parsiraj_mec(ime, d, tipovi, sport))
    return out


def merkur(log=print):
    return prikupi("merkur", "https://www.merkurxtip.rs", log)


def soccer(log=print):
    return prikupi("soccer", "https://www.soccerbet.rs", log)
