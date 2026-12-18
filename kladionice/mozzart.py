"""
Mozzart (mozzartbet.com).
Specijali za igrače: special offer "Igrači" -> takmičenja (npr. "Evroliga") -> utakmice sa grupama
kvota ("Broj poena igrača", "Poeni + skokovi igrača", "Igrač poena na meču - Alternative" ...).
Mozzart brzo vraća 429 (previše zahteva), zato se pravi samo nekoliko zahteva.
"""
from . import zajednicko as Z

BASE = "https://www.mozzartbet.com"
HDR = {"medium": "PREMATCH_WEB", "X-Requested-With": "XMLHttpRequest",
       "Origin": BASE, "Referer": BASE + "/sr/kladjenje"}

# reči koje stoje ispred imena igrača u nazivu igre ("Broj poena A.Simons")
PREFIKS = {"broj", "poena", "poeni", "skokova", "skokovi", "asistencija", "asistencije", "trojki",
           "+", "ukradenih", "lopti", "blokada", "izgubljenih", "igraca", "igrac", "pogodjenih"}


def _je_evroliga(naziv):
    n = Z.bez_kvacica(naziv or "").lower()
    return "evrolig" in n or "eurolig" in n or "euroleague" in n


def _ime_iz_igre(naziv):
    reci = (naziv or "").split()
    i = 0
    while i < len(reci) and Z.bez_kvacica(reci[i]).lower() in PREFIKS:
        i += 1
    return " ".join(reci[i:])


def _post(s, putanja, telo):
    Z.pauza()
    r = s.post(BASE + putanja, json=telo, headers=HDR, timeout=30)
    if r.status_code == 429:
        raise RuntimeError("Mozzart: 429 previše zahteva - probaj ponovo za par minuta")
    r.raise_for_status()
    return r.json()


def mozzart(log=print):
    s = Z.sesija(browser=True)
    s.get(BASE + "/sr/kladjenje", timeout=30)
    spec = _post(s, "/betting/get-special-offer", {})
    stavke = [x for x in spec.get("specialOffer") or [] if Z.bez_kvacica(x.get("name") or "").lower() == "igraci"]
    if not stavke:
        log("   mozzart: nema specijala 'Igrači'")
        return []
    it = stavke[0]
    tak = _post(s, "/betting/next-step-offer", {"nextStepPath": it["nextStepPath"], "filter": it["filter"]})
    el = [c for c in tak.get("items") or [] if _je_evroliga(c.get("name"))]
    if not el:
        log("   mozzart: u 'Igrači' trenutno nema Evrolige (ima: "
            + ", ".join(c.get("name", "?") for c in tak.get("items") or []) + ")")
        return []

    out = []
    for c in el:
        f = dict(c["filter"])
        f.update({"medium": "PREMATCH_WEB", "loadAllTemplateGames": True, "loadPriorityTemplateGamesOnly": False,
                  "packAllGroups": True, "loadExtendedOffer": True})
        d = _post(s, "/betting/next-step-offer", {"nextStepPath": tak.get("nextStepPath") or "/matches", "filter": f})
        for m in d.get("items") or []:
            dom, gost = (m.get("home") or {}).get("name"), (m.get("visitor") or {}).get("name")
            linije = {}   # (igrac, stat, linija) -> {"vise":..,"manje":..}
            for g in m.get("oddsGroup") or []:
                stat = Z.stat_iz_teksta(g.get("groupName") or "")
                if not stat:
                    continue
                for o in g.get("odds") or []:
                    if o.get("oddStatus") not in (None, "ACTIVE"):
                        continue
                    sub = (o.get("subgame") or {}).get("name") or ""
                    k = Z.kvota(o.get("value"))
                    st = Z.stepenica(sub)
                    if st and st[0]:                       # "Joel Embiid 40+"
                        linije.setdefault((st[0], stat, st[1] - 0.5), {})["vise"] = k
                        continue
                    lin = Z.broj(o.get("specialOddValue"))
                    igrac = _ime_iz_igre((o.get("game") or {}).get("name"))
                    strana = Z.bez_kvacica(sub).strip().lower()
                    if lin is None or not igrac or strana not in ("vise", "manje"):
                        continue
                    linije.setdefault((igrac, stat, lin), {})[strana] = k
            for (igrac, stat, lin), k in linije.items():
                p = Z.ponuda("mozzart", igrac, stat, lin, vise=k.get("vise"), manje=k.get("manje"),
                             domacin=dom, gost=gost, vreme=m.get("startTime"))
                if p:
                    out.append(p)
    return out
