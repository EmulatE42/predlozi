"""
Balkan Bet (balkanbet.rs) - NSoft platforma.
Igrači su u sportu "Košarka Igrači", turnir "Igrači Evroliga".
Svaki igrač je jedan događaj: "T.Maxey (Philadelphia)", tržišta: POENI IGRAČA, SKOKOVI IGRAČA, ...
"""
import json
import re
from datetime import datetime, timezone
from urllib.parse import quote

from . import zajednicko as Z

API = "https://sports-sm-distribution-api.de-2.nsoftcdn.com/api/v1"
KOMPANIJA = "4f54c6aa-82a9-475d-bf0e-dc02ded89225"


def _q(extra=""):
    jezik = quote(json.dumps({"default": "sr-Latn"}))
    fmt = quote(json.dumps({"default": "array", "markets": "array", "events": "array"}))
    return (f"deliveryPlatformId=3&dataFormat={fmt}&language={jezik}&timezone=Europe%2FBelgrade"
            f"&company=%7B%7D&companyUuid={KOMPANIJA}{extra}")


def _je_evroliga_igraci(naziv):
    n = Z.bez_kvacica(naziv or "").lower()
    return ("evrolig" in n or "eurolig" in n) and "igrac" in n and "final four" not in n and "super kup" not in n


def balkanbet(log=print):
    s = Z.sesija()
    sportovi = s.get(f"{API}/sports?{_q()}", timeout=30).json()["data"]["sports"]
    sportovi = sportovi.values() if isinstance(sportovi, dict) else sportovi
    igraci_sport = [x["id"] for x in sportovi if "igra" in Z.bez_kvacica(x["name"]).lower()
                    and "kosark" in Z.bez_kvacica(x["name"]).lower()]
    turniri = s.get(f"{API}/tournaments?{_q()}", timeout=30).json()["data"]["tournaments"]
    el_turniri = {t["id"] for t in turniri if _je_evroliga_igraci(t.get("name"))}
    if not igraci_sport or not el_turniri:
        log("   balkanbet: nema kategorije 'Igrači Evroliga'")
        return []

    out = []
    od = quote(datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"))
    for sid in igraci_sport:
        Z.pauza()
        d = s.get(f"{API}/events?{_q(f'&filter%5BsportId%5D={sid}&filter%5Bfrom%5D={od}&offerTemplate=WEB_OVERVIEW')}",
                  timeout=30).json()
        if "data" not in d:
            raise RuntimeError(f"neočekivan odgovor: {str(d)[:200]}")
        dogadjaji = [e for e in d["data"]["events"] if e.get("tournamentId") in el_turniri]

        def detalj(e):
            Z.pauza()
            try:
                return s.get(f"{API}/events/{e['id']}?{_q()}", timeout=30).json()["data"]
            except Exception:  # noqa
                return e

        for e in Z.paralelno(detalj, dogadjaji):
            m = re.match(r"^(.*?)\s*\((.*?)\)\s*$", e.get("name") or "")
            igrac, tim = (m.group(1), m.group(2)) if m else (e.get("name"), None)
            for mk in e.get("markets") or []:
                stat = Z.stat_iz_teksta(mk.get("name") or "")
                vals = mk.get("specialValues") or []
                lin = Z.broj(vals[0]) if vals else None
                if not stat or lin is None:
                    continue
                k = {}
                for o in mk.get("outcomes") or []:
                    n = Z.bez_kvacica(o.get("name") or "").lower()
                    if n.startswith("vise"):
                        k["vise"] = Z.kvota(o.get("odd"))
                    elif n.startswith("manje"):
                        k["manje"] = Z.kvota(o.get("odd"))
                p = Z.ponuda("balkanbet", igrac, stat, lin, vise=k.get("vise"), manje=k.get("manje"),
                             tim=tim, vreme=e.get("startsAt"))
                if p:
                    out.append(p)
    return out
