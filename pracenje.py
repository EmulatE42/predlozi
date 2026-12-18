"""
Praćenje preporuka: pamti se ono što je predlog u poslednjem pokretanju pre početka utakmice
(sa poslednjom kvotom), a posle utakmice se iz box score-a proveri da li je prošao.
Fajl: podaci/predlozi.json  (ključ: utakmica|igrač|stat|linija|strana)
Ulog je uvek 1 jedinica, pa je profit = kvota-1 za pogodak, -1 za promašaj.
"""
import json
import os
from datetime import datetime, timezone

import model as M

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FAJL = os.path.join(BASE_DIR, "podaci", "predlozi.json")


def ucitaj():
    if os.path.exists(FAJL):
        with open(FAJL, encoding="utf-8") as f:
            return json.load(f)
    return {}


def sacuvaj(pr):
    os.makedirs(os.path.dirname(FAJL), exist_ok=True)
    with open(FAJL, "w", encoding="utf-8") as f:
        json.dump(pr, f, ensure_ascii=False, indent=1, sort_keys=True)


def _pocela(utc, sada):
    return datetime.fromisoformat(utc.replace("Z", "+00:00")) <= sada


def azuriraj(pr, redovi, utakmice, logovi, sada=None):
    """
    Prati se ono što je predlog u POSLEDNJEM pokretanju pre početka utakmice:
      - novi predlozi se upisuju, postojeći osvežavaju (kvota, EV...)
      - predlog koji je nestao pre početka utakmice (promenjena kvota, vest o povredi...) se briše.
        Briše se samo ako u ovom pokretanju za tu utakmicu ima kvota, da pad neke kladionice
        ne bi obrisao sve predloge.
    Posle početka utakmice predlog je "zaključan" i čeka rezultat.
    """
    sada = sada or datetime.now(timezone.utc)
    sada_iso = sada.strftime("%Y-%m-%dT%H:%M:%SZ")
    trenutni = set()
    sa_kvotama = {r["game"] for r in redovi}
    # 1) upiši/osveži trenutne preporuke za utakmice koje još nisu počele
    for r in redovi:
        if not r["preporuka"]:
            continue
        if _pocela(r["utc"], sada):
            continue
        strana = r["preporuka"]
        naj = r["najbolja_vise"] if strana == "VIŠE" else r["najbolja_manje"]
        k = f"{r['game']}|{r['pid']}|{r['stat']}|{r['linija']}|{strana}"
        trenutni.add(k)
        st = pr.get(k, {"prvi_put": sada_iso, "kvota_prva": naj["kvota"]})
        st.setdefault("kvota_prva", naj["kvota"])
        st.update({
            "game": r["game"], "pid": r["pid"], "igrac": r["igrac"], "tim": r["tim"], "opp": r["opp"],
            "utc": r["utc"], "stat": r["stat"], "linija": r["linija"], "strana": strana,
            "kvota": naj["kvota"], "kladionica": naj["kladionica"], "ev": r["ev"],
            "verovatnoca": r["konacno"]["vise" if strana == "VIŠE" else "manje"],
            "poslednji_put": sada_iso, "rezultat": None, "ostvareno": None,
        })
        pr[k] = st
    # 2) izbaci predloge koji to više nisu, za utakmice koje još nisu počele
    for k in [k for k, st in pr.items()
              if k not in trenutni and not st.get("rezultat") and st["game"] in sa_kvotama
              and not _pocela(st["utc"], sada)]:
        del pr[k]
    # 3) proveri odigrane
    odigrane = {g["code"] for g in utakmice if g["played"]}
    for k, st in pr.items():
        if st.get("rezultat") or st["game"] not in odigrane:
            continue
        red = next((r for r in logovi.get(st["pid"], []) if r["game"] == st["game"]), None)
        if not red or red["min"] <= 0:
            st["rezultat"] = "X"          # nije igrao - opklada se poništava
            continue
        v = M.vrednost(red, st["stat"])
        st["ostvareno"] = v
        if v == st["linija"]:
            st["rezultat"] = "P"          # povraćaj (celobrojna linija)
        elif (v > st["linija"]) == (st["strana"] == "VIŠE"):
            st["rezultat"] = "W"
        else:
            st["rezultat"] = "L"
    return pr


def _profit(s):
    return (s["kvota"] - 1) if s["rezultat"] == "W" else (-1.0 if s["rezultat"] == "L" else 0.0)


def _grupa(lista):
    w = sum(1 for s in lista if s["rezultat"] == "W")
    l = sum(1 for s in lista if s["rezultat"] == "L")
    p = sum(1 for s in lista if s["rezultat"] == "P")
    profit = sum(_profit(s) for s in lista)
    return {"n": len(lista), "w": w, "l": l, "p": p, "profit": round(profit, 2),
            "roi": round(profit / (w + l), 4) if w + l else None}


KORPE = [(0.0, 0.55), (0.55, 0.6), (0.6, 0.65), (0.65, 0.7), (0.7, 1.01)]


def sazetak(pr):
    zavrseni = [s for s in pr.values() if s.get("rezultat") in ("W", "L", "P")]
    uk = _grupa(zavrseni)
    po_stat = {}
    for s in zavrseni:
        po_stat.setdefault(s["stat"], []).append(s)
    po_strani = {}
    for s in zavrseni:
        po_strani.setdefault(s["strana"], []).append(s)
    # kalibracija: procena modela za odigranu stranu naspram stvarnog procenta pogodaka (bez povraćaja)
    kal = []
    for lo, hi in KORPE:
        g = [s for s in zavrseni if s["rezultat"] in ("W", "L") and lo <= (s.get("verovatnoca") or 0) < hi]
        kal.append({"od": lo, "do": min(hi, 1.0), "n": len(g),
                    "procena": round(sum(s["verovatnoca"] for s in g) / len(g), 4) if g else None,
                    "stvarno": round(sum(s["rezultat"] == "W" for s in g) / len(g), 4) if g else None})
    # profit po danu utakmice (zbirno)
    po_danu, zbir = [], 0.0
    for dan in sorted({s["utc"][:10] for s in zavrseni}):
        d = _grupa([s for s in zavrseni if s["utc"][:10] == dan])
        zbir += d["profit"]
        po_danu.append({"dan": dan, "w": d["w"], "l": d["l"], "p": d["p"], "profit": d["profit"],
                        "ukupno": round(zbir, 2)})
    return {
        "ukupno": len(zavrseni), "pogodaka": uk["w"], "promasaja": uk["l"],
        "profit": uk["profit"], "roi": uk["roi"],
        "na_cekanju": sum(1 for s in pr.values() if not s.get("rezultat")),
        "po_statistici": {k: _grupa(v) for k, v in sorted(po_stat.items())},
        "po_strani": {k: _grupa(v) for k, v in sorted(po_strani.items())},
        "kalibracija": kal,
        "po_danu": po_danu,
        "poslednji": sorted(pr.values(), key=lambda s: s["utc"], reverse=True)[:200],
    }
