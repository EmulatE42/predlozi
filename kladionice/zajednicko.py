"""
Zajedničke stvari za sve kladionice.

Svaka kladionica vraća listu "ponuda" (dict) istog oblika:
    {
      "kladionica": "merkur",
      "igrac": "Aaron Nesmith",      # ime onako kako ga piše kladionica
      "tim": "Indiana" | None,       # tim igrača ako ga kladionica navodi
      "domacin": "..." | None,       # timovi utakmice ako ih kladionica navodi
      "gost": "..." | None,
      "vreme": 1797552600000,        # početak utakmice (ms od epohe, UTC) ili None
      "stat": "PTS",                 # ključ iz podesavanja.STATISTIKE
      "linija": 13.5,
      "vise": 1.85 | None,           # kvota za "više"
      "manje": 1.95 | None,          # kvota za "manje"
    }
Stepenice tipa "15+" se pretvaraju u liniju 14.5 sa samo "više" kvotom.
"""
import re
import time
import unicodedata

import podesavanja as P

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def sesija(browser=False):
    """
    HTTP sesija. Sa browser=True koristi curl_cffi koji se predstavlja kao Chrome
    (potrebno za sajtove iza Cloudflare zaštite).
    """
    if browser:
        from curl_cffi import requests as creq
        s = creq.Session(impersonate="chrome")
    else:
        import requests
        s = requests.Session()
        s.headers.update({"User-Agent": UA})
    s.headers.update({"Accept-Language": "sr-RS,sr;q=0.9,en;q=0.8"})
    return s


def pauza():
    time.sleep(P.PAUZA_IZMEDJU_ZAHTEVA)


def paralelno(funkcija, stavke, radnika=None):
    """Pozove funkciju za svaku stavku u nekoliko niti odjednom (rezultati u istom redu kao stavke)."""
    from concurrent.futures import ThreadPoolExecutor
    stavke = list(stavke)
    if not stavke:
        return []
    with ThreadPoolExecutor(max_workers=min(radnika or P.ISTOVREMENIH_ZAHTEVA, len(stavke))) as ex:
        return list(ex.map(funkcija, stavke))


def bez_kvacica(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.replace("đ", "dj").replace("Đ", "Dj")


def stat_iz_teksta(tekst):
    """Prepoznaje statistiku iz naziva tržišta ('Poeni + skokovi igrača' -> 'PR')."""
    t = bez_kvacica(tekst).lower()
    ima = lambda *reci: any(r in t for r in reci)  # noqa: E731
    if ima("dabl", "tripl", "double", "triple", "najvise", "duel", "prvi ", "cetvrt", "poluvrem"):
        return None
    poeni = ima("poen", "point")
    skok = ima("skok", "rebound")
    asist = ima("asist", "assist")
    if ima("trojk", "za 3", "3 poena", "3pt", "3p ", "trice"):
        return "3PM"
    if poeni and skok and asist:
        return "PRA"
    if poeni and skok:
        return "PR"
    if poeni and asist:
        return "PA"
    if skok and asist:
        return "RA"
    if ima("indeks", "pir", "valorizac", "index"):
        return "PIR"
    if poeni:
        return "PTS"
    if skok:
        return "REB"
    if asist:
        return "AST"
    if ima("ukraden", "steal"):
        return "STL"
    if ima("blokad", "block"):
        return "BLK"
    if ima("izgubljen", "turnover"):
        return "TO"
    return None


def broj(x):
    try:
        return float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return None


def kvota(x):
    v = broj(x)
    return v if v and v > 1.0 else None


def stepenica(tekst):
    """'Joel Embiid 40+' -> ('Joel Embiid', 40); '8+' -> ('', 8); inače None."""
    m = re.match(r"^\s*(.*?)\s*(\d+)\s*\+\s*$", tekst or "")
    if not m:
        return None
    return m.group(1).strip(), int(m.group(2))


def ponuda(kladionica, igrac, stat, linija, vise=None, manje=None, tim=None, domacin=None, gost=None, vreme=None):
    if stat not in P.STATISTIKE or linija is None or (vise is None and manje is None):
        return None
    return {
        "kladionica": kladionica, "igrac": (igrac or "").strip(), "tim": tim,
        "domacin": domacin, "gost": gost, "vreme": vreme, "stat": stat,
        "linija": float(linija), "vise": vise, "manje": manje,
    }
