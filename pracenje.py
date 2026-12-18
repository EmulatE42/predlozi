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
        st = pr.get(k, {"prvi_put": sada_iso})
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


def sazetak(pr):
    zavrseni = [s for s in pr.values() if s.get("rezultat") in ("W", "L", "P")]
    w = sum(1 for s in zavrseni if s["rezultat"] == "W")
    l = sum(1 for s in zavrseni if s["rezultat"] == "L")
    profit = sum((s["kvota"] - 1) if s["rezultat"] == "W" else (-1 if s["rezultat"] == "L" else 0) for s in zavrseni)
    ulozeno = w + l
    po_stat = {}
    for s in zavrseni:
        d = po_stat.setdefault(s["stat"], {"w": 0, "l": 0, "profit": 0.0})
        if s["rezultat"] == "W":
            d["w"] += 1
            d["profit"] += s["kvota"] - 1
        elif s["rezultat"] == "L":
            d["l"] += 1
            d["profit"] -= 1
    return {
        "ukupno": len(zavrseni), "pogodaka": w, "promasaja": l,
        "profit": round(profit, 2), "roi": round(profit / ulozeno, 4) if ulozeno else None,
        "na_cekanju": sum(1 for s in pr.values() if not s.get("rezultat")),
        "po_statistici": po_stat,
        "poslednji": sorted(pr.values(), key=lambda s: s["utc"], reverse=True)[:200],
    }
