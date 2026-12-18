"""
Meridian (meridianbet.rs).
1) Stranica Evrolige se renderuje na serveru i u sebi ima anonimni token + listu utakmica.
2) Sa tim tokenom API vraća sva tržišta utakmice; tržišta igrača imaju marketType = PLAYER_MARKET.
API je iza Cloudflare-a, pa se koristi curl_cffi (predstavlja se kao Chrome).
"""
import json
import re

from . import zajednicko as Z

SAJT = "https://meridianbet.rs"
API = "https://online.meridianbet.rs/betshop/api/v2"
LIGA_URL = SAJT + "/sr/kladjenje/kosarka/evropa/evroliga"
EVROLIGA_ID = 208


def _ng_state(html):
    m = re.search(r'<script id="ng-state" type="application/json">(.*?)</script>', html, re.S)
    return json.loads(m.group(1)) if m else {}


def _dogadjaji(st):
    out = []

    def obidji(o):
        if isinstance(o, dict):
            h = o.get("header")
            if isinstance(h, dict) and "eventId" in h:
                if (h.get("league") or {}).get("leagueId") == EVROLIGA_ID and h.get("offerType") != "LIVE_BET":
                    out.append(h)
            for v in o.values():
                obidji(v)
        elif isinstance(o, list):
            for v in o:
                obidji(v)

    for k, v in st.items():
        if k.startswith("multileagues") or k.startswith("matches"):
            obidji(json.loads(v) if isinstance(v, str) else v)
    return {h["eventId"]: h for h in out}.values()


def meridian(log=print):
    s = Z.sesija(browser=True)
    r = s.get(LIGA_URL, timeout=30)
    r.raise_for_status()
    st = _ng_state(r.text)
    token = json.loads(st["NEW_TOKEN"])["access_token"]
    hdr = {"Authorization": "Bearer " + token, "Accept-Language": "sr"}
    out = []
    for h in _dogadjaji(st):
        Z.pauza()
        rr = s.get(f"{API}/events/{h['eventId']}/markets?gameGroupId=all", headers=hdr, timeout=30)
        if rr.status_code != 200:
            log(f"   meridian: {h['eventId']} -> HTTP {rr.status_code}")
            continue
        dom, gost = (h.get("rivals") or [None, None])[:2]
        for g in rr.json().get("payload") or []:
            if g.get("marketType") != "PLAYER_MARKET":
                continue
            stat = Z.stat_iz_teksta(g.get("marketName") or "")
            if not stat:
                continue
            for mk in g.get("markets") or []:
                if mk.get("state") not in (None, "ACTIVE"):
                    continue
                igrac = mk.get("name")
                lin = mk.get("overUnder")
                k = {}
                for sel in mk.get("selections") or []:
                    if sel.get("state") not in (None, "ACTIVE"):
                        continue
                    n = Z.bez_kvacica(sel.get("name") or "").strip().lower()
                    st_ = Z.stepenica(sel.get("name"))
                    if st_ and not st_[0]:                  # stepenice "8+"
                        p = Z.ponuda("meridian", igrac, stat, st_[1] - 0.5, vise=Z.kvota(sel.get("price")),
                                     domacin=dom, gost=gost, vreme=h.get("startTime"))
                        if p:
                            out.append(p)
                    elif n in ("vise", "manje"):
                        k[n] = Z.kvota(sel.get("price"))
                if k and lin is not None:
                    p = Z.ponuda("meridian", igrac, stat, lin, vise=k.get("vise"), manje=k.get("manje"),
                                 domacin=dom, gost=gost, vreme=h.get("startTime"))
                    if p:
                        out.append(p)
    return out
