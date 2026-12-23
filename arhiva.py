"""
Arhiva svih glavnih granica (i svake granice koja je bar jednom bila predlog), sa ishodom.

Za razliku od praćenja (podaci/predlozi.json), ovde se pamti SVE što je kladionica ponudila
sa obe strane, i ono što model nije predložio. Iz toga se kasnije:
  - podešavaju TEZINA_MODELA i MIN_EV na stvarnim kvotama (python test_modela.py --kvote)
  - meri kalibracija modela na velikom uzorku
  - meri kretanje kvote (CLV): da li je kvota koju smo dobili bila bolja od one pred početak

Fajl: podaci/arhiva_{SEZONA}.json
  granice: {"utakmica|igrač|stat|granica": {..., "prvo": snimak, "zadnje": snimak,
            "predlog_prvi": {...} | None, "ostvareno": broj | None, "igrao": bool | None}}
  utakmice: {"utakmica": vreme poslednjeg pokretanja pre početka}
Snimak se osvežava (zadnje) sve do početka utakmice; posle toga je zaključan.
"""
import json
import os
from datetime import datetime, timezone

import model as M
import podesavanja as P

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FAJL = os.path.join(BASE_DIR, "podaci", f"arhiva_{P.SEZONA}.json")


def ucitaj(fajl=None):
    fajl = fajl or FAJL
    if os.path.exists(fajl):
        with open(fajl, encoding="utf-8") as f:
            return json.load(f)
    return {"granice": {}, "utakmice": {}}


def sacuvaj(a, fajl=None):
    fajl = fajl or FAJL
    os.makedirs(os.path.dirname(fajl), exist_ok=True)
    with open(fajl, "w", encoding="utf-8") as f:
        json.dump(a, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _dt(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _snimak(r, sada_iso):
    nv, nm = r["najbolja_vise"], r["najbolja_manje"]
    return {
        "t": sada_iso,
        "kv": nv["kvota"] if nv else None, "kv_k": nv["kladionica"] if nv else None,
        "km": nm["kvota"] if nm else None, "km_k": nm["kladionica"] if nm else None,
        "fer": r.get("fer_vise"),
        "mod": [r["model"]["vise"], r["model"]["manje"], r["model"]["tacno"]],
        "mu": r["model"]["mu"],
        "trz": [r["trziste_p"]["vise"], r["trziste_p"]["manje"], r["trziste_p"]["tacno"]] if r.get("trziste_p") else None,
        "trz_mu": r["trziste_mu"],
        "kon": [r["konacno"]["vise"], r["konacno"]["manje"]],
        "cen": r.get("centar"),   # pomak modela ka tržištu (logit), od 23.12.2026
        "ev": [r["ev_vise"], r["ev_manje"]],
        "pred": r["preporuka"],
    }


def azuriraj(a, redovi, utakmice, logovi, sada=None):
    sada = sada or datetime.now(timezone.utc)
    sada_iso = sada.strftime("%Y-%m-%dT%H:%M:%SZ")
    gr = a.setdefault("granice", {})
    ut = a.setdefault("utakmice", {})
    for r in redovi:
        if _dt(r["utc"]) <= sada:
            continue
        k = f"{r['game']}|{r['pid']}|{r['stat']}|{r['linija']}"
        if not (r["glavna"] or r["preporuka"] or k in gr):
            continue
        ut[str(r["game"])] = sada_iso
        sn = _snimak(r, sada_iso)
        e = gr.get(k)
        if e is None:
            e = gr[k] = {"game": r["game"], "pid": r["pid"], "igrac": r["igrac"], "tim": r["tim"], "opp": r["opp"],
                         "kuca": r["kuca"], "utc": r["utc"], "stat": r["stat"], "linija": r["linija"],
                         "prvo": sn, "predlog_prvi": None, "ostvareno": None, "igrao": None}
        e["utc"] = r["utc"]
        e["glavna"] = bool(e.get("glavna") or r["glavna"])
        e["zadnje"] = sn
        if r["preporuka"] and not e["predlog_prvi"]:
            naj = r["najbolja_vise"] if r["preporuka"] == "VIŠE" else r["najbolja_manje"]
            e["predlog_prvi"] = {"strana": r["preporuka"], "kvota": naj["kvota"], "kladionica": naj["kladionica"],
                                 "ev": r["ev"], "t": sada_iso}
    # ishodi odigranih
    odigrane = {g["code"] for g in utakmice if g["played"]}
    for e in gr.values():
        if e["igrao"] is not None or e["game"] not in odigrane:
            continue
        red = next((x for x in logovi.get(e["pid"], []) if x["game"] == e["game"]), None)
        e["igrao"] = bool(red and red["min"] > 0)
        e["ostvareno"] = M.vrednost(red, e["stat"]) if e["igrao"] else None
    return a


def ishod(e):
    """'V' (prešao), 'M' (ispod), 'T' (tačno na granici) ili None."""
    v = e.get("ostvareno")
    if v is None:
        return None
    return "T" if v == e["linija"] else ("V" if v > e["linija"] else "M")


def zatvaranje(a, e):
    """Da li je 'zadnje' stvarno iz poslednjeg pokretanja pre početka (granica još bila u ponudi)."""
    return e.get("zadnje", {}).get("t") == a.get("utakmice", {}).get(str(e["game"]))


def _clv(a, sada):
    """
    Kretanje kvote za predloge (i one koji su kasnije nestali): kvota kad se predlog prvi put pojavio
    naspram kvote na istoj granici u poslednjem pokretanju pre početka.
    Ako granice više nije bilo u ponudi (pomerena), gleda se u koju stranu se pomerila glavna granica.
    """
    gr = a.get("granice", {})
    # glavna granica na zatvaranju za (utakmica, igrač, stat)
    zatv_gl = {}
    for e in gr.values():
        if e.get("glavna") and zatvaranje(a, e):
            zatv_gl[(e["game"], e["pid"], e["stat"])] = e["linija"]
    kvote, povoljno, nepovoljno, isto = [], 0, 0, 0
    for e in gr.values():
        pp = e.get("predlog_prvi")
        if not pp or _dt(e["utc"]) > sada:
            continue
        if zatvaranje(a, e):
            zad = e["zadnje"]["kv" if pp["strana"] == "VIŠE" else "km"]
            if zad:
                kvote.append(pp["kvota"] / zad - 1)
            continue
        lz = zatv_gl.get((e["game"], e["pid"], e["stat"]))
        if lz is None:
            continue
        if lz == e["linija"]:
            isto += 1
        elif (lz > e["linija"]) == (pp["strana"] == "VIŠE"):
            povoljno += 1        # npr. uzeli smo VIŠE 14.5, a pred početak je glavna 15.5
        else:
            nepovoljno += 1
    return {
        "n": len(kvote),
        "prosek": round(sum(kvote) / len(kvote), 4) if kvote else None,
        "pozitivnih": sum(1 for x in kvote if x > 0.0001),
        "negativnih": sum(1 for x in kvote if x < -0.0001),
        "granica_povoljno": povoljno, "granica_nepovoljno": nepovoljno,
    }


KORPE = [(0.5, 0.55), (0.55, 0.6), (0.6, 0.65), (0.65, 0.7), (0.7, 1.01)]


def sazetak(a, sada=None):
    sada = sada or datetime.now(timezone.utc)
    gr = a.get("granice", {})
    sa_ishodom = [e for e in gr.values() if ishod(e) and e.get("glavna")]
    # kalibracija na svim glavnim granicama: za verovatniju stranu po konačnoj proceni, koliko puta je prošla
    kal = []
    for lo, hi in KORPE:
        p_sum, n, w = 0.0, 0, 0
        for e in sa_ishodom:
            kv, km = e["zadnje"]["kon"]
            iz = ishod(e)
            if iz == "T":
                continue
            p, strana = (kv, "V") if kv >= km else (km, "M")
            p = p / max(kv + km, 1e-9)       # bez "tačno" (celobrojne granice)
            if lo <= p < hi:
                n += 1
                p_sum += p
                w += iz == strana
        kal.append({"od": lo, "do": min(hi, 1.0), "n": n, "procena": round(p_sum / n, 4) if n else None,
                    "stvarno": round(w / n, 4) if n else None})
    return {
        "ukupno": len(gr),
        "sa_ishodom": len(sa_ishodom),
        "utakmica": len(a.get("utakmice", {})),
        "kalibracija": kal,
        "clv": _clv(a, sada),
    }
